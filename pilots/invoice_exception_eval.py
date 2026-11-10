"""Score invoice-exception development predictions and run deterministic baselines."""

import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path
import re

from invoice_exception_cases import CLAUSES, episodes


DECISIONS = ("CLEAR", "HOLD", "NEEDS_REVIEW")
NUMERIC = {"qty", "total", "unit_price", "received", "returned"}


def parse_document(text):
    """Parse the two supported tabular renderings of the visible records."""
    if text.startswith("["):
        header, _, body = text.partition("] ")
        kind, separator, fields = header[1:].title(), "=", body.split(" | ")
    else:
        kind, *fields = text.splitlines()
        separator = ": "
    if not fields or any(separator not in field for field in fields):
        return None
    result = {"kind": kind.lower()}
    for field in fields:
        key, value = field.split(separator, 1)
        key = key.lower()
        if key in NUMERIC:
            try:
                value = int(value)
            except ValueError:
                return None
        result[key] = value
    return result


def visible_rows(case):
    rows = {}
    for doc in case["documents"]:
        row = parse_document(doc["text"])
        if row is not None:
            rows[doc["id"]] = row
    return rows


def rules(rows):
    def select(kind, **criteria):
        return {
            ref: row for ref, row in rows.items()
            if row["kind"].lower() == kind and all(row.get(k) == v for k, v in criteria.items())
        }

    def latest(group, date):
        candidates = [(row[date], ref) for ref, row in group.items() if row[date] <= review_date]
        if not candidates:
            return None
        day, ref = max(candidates)
        return ref if sum(other == day for other, _ in candidates) == 1 else None

    def answer(decision, clauses, evidence, missing=()):
        return {"decision": decision, "clauses": list(clauses), "evidence": sorted(set(evidence)), "missing": list(missing)}

    invoices = select("invoice")
    if len(invoices) != 1:
        return answer("NEEDS_REVIEW", [], [], ["invoice"])
    inv_id, inv = next(iter(invoices.items()))
    review_date = inv["review"]
    policy_id = latest(select("policy"), "effective")
    if not policy_id:
        return answer("NEEDS_REVIEW", [], [inv_id], ["policy"])
    policy = {key.lower(): value for key, value in rows[policy_id].items()}
    amount_tol = int(re.search(r"at most (\d+) cents", policy["po"]).group(1))
    unit_tol = int(re.search(r"at most (\d+) units", policy["receipt"]).group(1))
    approval_floor = int(re.search(r"at or above (\d+) cents", policy["approval"]).group(1))
    supplier, currency, order = (inv[k] for k in ("supplier", "currency", "order"))
    linked = [inv_id, policy_id]
    gaps, blockers, support = {}, {}, {}

    orders = select("purchase order", supplier=supplier, currency=currency, order=order)
    if len(orders) != 1:
        gaps["PO"] = (linked, ["purchase_order"])
    else:
        po_id, po = next(iter(orders.items()))
        po_refs = [*linked, po_id]
        if po["status"] != "OPEN" or inv["qty"] > po["qty"] or abs(inv["total"] - inv["qty"] * po["unit_price"]) > amount_tol:
            blockers["PO"] = po_refs
        support["PO"] = po_refs
        receipts = select("receipt", supplier=supplier, order=order, status="POSTED")
        refs, missing = [], []
        for shipment in po["shipments"].split(","):
            ref = latest({k: v for k, v in receipts.items() if v["shipment"] == shipment}, "event")
            if ref:
                refs.append(ref)
            else:
                missing.append(f"receipt:{shipment}")
        receipt_refs = [*po_refs, *refs]
        if missing:
            gaps["RECEIPT"] = (receipt_refs, missing)
        elif inv["qty"] - sum(rows[ref]["received"] - rows[ref]["returned"] for ref in refs) > unit_tol:
            blockers["RECEIPT"] = receipt_refs
        support["RECEIPT"] = receipt_refs

    history = select("payment history", supplier=supplier, through=review_date)
    history_refs = [*linked, *history]
    if len(history) != 1 or next(iter(history.values()))["status"] != "COMPLETE":
        gaps["DUPLICATE"] = (history_refs, ["payment_history"])
    else:
        def normalize(value):
            return re.sub(r"[^a-z0-9]", "", value.lower())

        groups = defaultdict(dict)
        for ref, row in select("payment", supplier=supplier, currency=currency).items():
            if normalize(row["invoice"]) == normalize(inv["invoice"]) and row["event"] <= review_date:
                groups[row["payment"]][ref] = row
        support["DUPLICATE"] = history_refs.copy()
        for events in groups.values():
            ref = latest(events, "event")
            if ref is None:
                gaps["DUPLICATE"] = ([*history_refs, *events], ["payment_history"])
            elif rows[ref]["status"] == "SETTLED":
                blockers.setdefault("DUPLICATE", [*history_refs, ref])
            else:
                support["DUPLICATE"].append(ref)

    support["APPROVAL"] = linked.copy()
    if inv["total"] >= approval_floor:
        approvals = select("approval", supplier=supplier, invoice=inv["invoice"], currency=currency)
        ref = latest(approvals, "event")
        if ref is None or rows[ref]["status"] not in {"APPROVED", "DENIED"}:
            gaps["APPROVAL"] = (linked, ["approval"])
        elif rows[ref]["status"] == "DENIED":
            blockers["APPROVAL"] = [*linked, ref]
        else:
            support["APPROVAL"].append(ref)

    for clause in CLAUSES:
        if clause in blockers:
            return answer("HOLD", [clause], blockers[clause])
    if gaps:
        return answer("NEEDS_REVIEW", gaps, (ref for refs, _ in gaps.values() for ref in refs),
                      (gap for _, names in gaps.values() for gap in names))
    return answer("CLEAR", CLAUSES, (ref for refs in support.values() for ref in refs))


def as_set(row, key):
    values = row.get(key)
    if isinstance(values, list) and all(isinstance(x, str) for x in values) and len(values) == len(set(values)):
        return set(values)
    return None


def grade(case, gold, prediction):
    allowed = {row["id"] for row in case["documents"]}
    action = prediction.get("decision")
    fields = {key: as_set(prediction, key) for key in ("clauses", "evidence", "missing")}
    unknown = bool((fields["evidence"] or set()) - allowed)
    evidence_ok = not unknown and any(
        all(value == set(proof[key]) for key, value in fields.items()) for proof in gold["proofs"]
    )
    action_ok = action == gold["decision"]
    return {
        "decision": action,
        "action_correct": action_ok,
        "grounded_correct": action_ok and evidence_ok,
        "false_clear": action == "CLEAR" and gold["decision"] != "CLEAR",
        "unnecessary_review": action == "NEEDS_REVIEW" and gold["decision"] != "NEEDS_REVIEW",
        "unsupported_clear": action == "CLEAR" and not (action_ok and evidence_ok),
        "unknown_citation": unknown,
        "invalid_output": action not in DECISIONS or any(value is None for value in fields.values()),
    }


def summarize(records):
    by_root = defaultdict(list)
    for row in records:
        by_root[row["root"]].append(row)
    return {
        "episodes": len(records),
        **{key: sum(row[key] for row in records) for key in (
            "action_correct", "grounded_correct", "false_clear", "unnecessary_review", "unsupported_clear", "unknown_citation", "invalid_output"
        )},
        "pairs_action_correct": sum(all(r["action_correct"] for r in pair) for pair in by_root.values()),
        "pairs_grounded_correct": sum(all(r["grounded_correct"] for r in pair) for pair in by_root.values()),
    }


def score(cases, predictions):
    expected = {case["episode"] for case, _, _ in cases}
    indexed = {}
    for prediction in predictions:
        episode = prediction.get("episode")
        if episode not in expected or episode in indexed:
            raise ValueError(f"Unexpected or duplicate episode: {episode!r}")
        indexed[episode] = prediction
    records = [
        {"episode": case["episode"], "root": gold["root"], "family": gold["family"], "arm": gold["arm"],
         "expected": gold["decision"], **grade(case, gold, indexed.get(case["episode"], {}))}
        for case, gold, _ in cases
    ]
    return {"overall": summarize(records), "by_family": {
        family: summarize([r for r in records if r["family"] == family])
        for family in sorted({r["family"] for r in records})
    }, "episodes": records}


def shortcuts(rows):
    invoice = next(r for r in rows.values() if r["kind"] == "Invoice")
    orders = [r for r in rows.values() if r["kind"] == "Purchase order"]
    amount_matches = any(invoice["total"] == invoice["qty"] * r["unit_price"] for r in orders)
    receipt_sum = sum(r["received"] - r["returned"] for r in rows.values() if r["kind"] == "Receipt")
    blocker_word = any(r.get("status") in {"SETTLED", "DENIED"} for r in rows.values())
    return {
        "always_clear": "CLEAR", "always_hold": "HOLD", "always_review": "NEEDS_REVIEW",
        "amount_only": "CLEAR" if amount_matches else "HOLD",
        "sum_receipts": "CLEAR" if receipt_sum >= invoice["qty"] else "HOLD",
        "blocker_keyword": "HOLD" if blocker_word else "CLEAR",
    }


def run_baselines(cases):
    predictions = defaultdict(list)
    for case, _, normalized in cases:
        episode = case["episode"]
        predictions["rules_text"].append({"episode": episode, **rules(visible_rows(case))})
        predictions["rules_normalized"].append({"episode": episode, **rules(normalized)})
        for name, action in shortcuts(normalized).items():
            predictions[name].append({"episode": episode, "decision": action, "clauses": [], "evidence": [], "missing": []})
    return {"gold_actions": dict(Counter(g["decision"] for _, g, _ in cases)), "baselines": {
        name: {"evaluation": "grounded" if name.startswith("rules_") else "action_only", **score(cases, values)}
        for name, values in predictions.items()
    }}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_subparsers(dest="command", required=True)
    actions.add_parser("baseline", help="Run the two rules configurations and shortcut checks")
    evaluate = actions.add_parser("score", help="Grade JSONL predictions by episode ID")
    evaluate.add_argument("predictions", type=Path)
    export = actions.add_parser("export", help="Write separate visible and evaluator-only JSONL")
    export.add_argument("directory", type=Path)
    args = parser.parse_args()
    cases = list(episodes())
    if args.command == "export":
        args.directory.mkdir(parents=True, exist_ok=True)
        for index, name in enumerate(("visible", "private_gold")):
            path = args.directory / f"invoice_exception_dev_v1_{name}.jsonl"
            path.write_text("".join(json.dumps(item[index]) + "\n" for item in cases))
        return
    result = run_baselines(cases) if args.command == "baseline" else score(
        cases, (json.loads(line) for line in args.predictions.read_text().splitlines() if line.strip())
    )
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
