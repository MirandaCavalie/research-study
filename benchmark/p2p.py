"""Real-history split built from the BPI Challenge 2019 purchase-to-pay log (van Dongen, 4TU.ResearchData,
doi:10.4121/uuid:d06aff4b-79f0-45e6-8ec8-e19730c248f1, CC BY 4.0). See docs/DESIGN.md ("p2p split").

One root = one real PO line whose invoice was put on payment block (the log records "Remove Payment Block"
later). The review date falls between the invoice receipt and the block's removal. The archive holds real
events of that line's receiving status log (current, stale, future) and of sibling lines of the same PO
(look-alikes). Gold = the disposition of the latest event of the line's log filed by the review date.
Only identifiers, dates, users, spend areas and the order of events come from the log; record wording is
templated and gold is rule-derived. Prerequisite: external/bpic2019/traces.jsonl (scratch parse of the XES).

Build: python3 -m benchmark.p2p   (writes benchmark/data/p2p_{cases,gold}.jsonl and prints summary numbers)
"""

import json
from collections import defaultdict
from datetime import date, timedelta
from hashlib import sha256
from pathlib import Path

SALT = "cng-p2p-v1"
ACTIONS = ("CLEAR", "HOLD", "NEEDS_REVIEW")
ARMS = ("reference", "paraphrase")
PER_DECISION = 45  # HOLD (reversed receipts) has 45 usable lines; keep the three decisions balanced
ARCHIVE = 12
MIN_SIBLING_RECORDS = 4  # keeps every archive at 5+ records, at least 4 of them look-alikes
ROOT = Path(__file__).resolve().parent.parent
TRACES = ROOT / "external" / "bpic2019" / "traces.jsonl"
DATA = Path(__file__).parent / "data"

# event -> (disposition, record wording). The receiving status log of a PO line.
STATUS = {
    "Create Purchase Order Item": ("NEEDS_REVIEW", "PO line open; no goods receipt posted."),
    "Receive Order Confirmation": ("NEEDS_REVIEW", "Vendor order confirmation received; no goods receipt posted."),
    "Record Goods Receipt": ("CLEAR", "Goods receipt posted against the PO line."),
    "Cancel Goods Receipt": ("HOLD", "Goods receipt reversed; the earlier receipt was cancelled."),
}
RULE = ("The invoice is on payment block until the goods are received. Use the receiving status log for the PO line "
        "in the cross-reference. A posted goods receipt releases the block. A reversed goods receipt keeps the invoice "
        "on hold. An open PO line or a vendor confirmation without a posted receipt leaves it unresolved.")
# Practitioner register (ERP hold-code wording), never used in the reference arm.
PARAPHRASES = (
    "Blocked for payment pending GR. Check the receiving log for this PO line: GR posted means release the block, "
    "GR reversed means keep it blocked, and an open line or only the vendor's confirmation means route it for review.",
    "Hold reason: missing receipt. Pay once goods are received against the line. If the receipt was cancelled, the "
    "block stays. If nothing has been received yet, a person has to look at it.",
)
TAIL = ("Use the exact stream listed. Use the latest entry filed by the review date. Ignore later entries. "
        "A record without a final receipt does not justify release or denial. Other invoice checks are out of scope.")


def h(*parts):
    return sha256(":".join((SALT, *map(str, parts))).encode()).hexdigest()


def day(ts):
    return ts[:10]


def stream_of(attrs):
    return f"GR-{attrs['Purchasing Document']}-{attrs['Item']}"


def status_log(trace):
    """Receiving-status events of one PO line as [(date, event, user)], one per day (the day's last event, since
    the archive files by date), dates in 2017-2019 only (the log has a few corrupt timestamps)."""
    by_day = {}
    for name, ts, user, _ in sorted(trace["events"], key=lambda e: e[1]):
        if name in STATUS and "2017" <= ts[:4] <= "2019":
            by_day[day(ts)] = (day(ts), name, user)
    return sorted(by_day.values())


def first(trace, name):
    return min((day(e[1]) for e in trace["events"] if e[0] == name), default=None)


def released_after_receipt(trace):
    """Does the company's real action agree with the rule? The block was removed only once the latest receiving
    event on or before the removal day was a posted goods receipt."""
    rpb = first(trace, "Remove Payment Block")
    before = [e for e in status_log(trace) if e[0] <= rpb] if rpb else []
    return bool(before) and STATUS[before[-1][1]][0] == "CLEAR"


def candidates(trace):
    """(index of the current event, earliest and latest review date, gold) for each event that can be current
    while the invoice is received and still blocked. An open PO line (j = 0) has no earlier event to be stale."""
    log, inv, rpb = status_log(trace), first(trace, "Record Invoice Receipt"), first(trace, "Remove Payment Block")
    if not (inv and rpb):
        return []
    out = []
    for j in range(len(log)):
        lo = max(log[j][0], inv)
        nxt = log[j + 1][0] if j + 1 < len(log) else (date.fromisoformat(log[j][0]) + timedelta(days=30)).isoformat()
        hi = min(date.fromisoformat(nxt) - timedelta(days=1), date.fromisoformat(rpb) - timedelta(days=1)).isoformat()
        if lo <= hi:
            out.append((j, lo, hi, STATUS[log[j][1]][0]))
    return out


def is_trap(sibling_event, current, review):
    """A look-alike that defeats 'take the newest record': filed after the current record, by the review date,
    with a different status."""
    return current[0] < sibling_event[0] <= review and STATUS[sibling_event[1]][0] != STATUS[current[1]][0]


def record_text(rec_id, stream, attrs, filed, wording, user):
    head = f"PO {attrs['Purchasing Document']} line {attrs['Item']}; {attrs['Sub spend area text'] or 'unclassified'}"
    variant = int(rec_id[-1], 16) % 3
    if variant == 0:
        return f"Filed {filed} in stream {stream} | {head}. {wording} Entered by {user}."
    if variant == 1:
        return f"{wording} Archive details: {head}; entered by {user}. Stream {stream}; filed {filed}."
    return f"{wording} Stream {stream}; filed {filed}. Archive details: {head}; entered by {user}."


def build_root(trace, siblings, j, review):
    attrs, log = trace["attrs"], status_log(trace)
    root = f"p2p-{attrs['Purchasing Document']}-{attrs['Item']}"
    target = stream_of(attrs)
    picked = [(target, "current", log[j])]
    picked += [(target, "stale", e) for e in log[max(0, j - 2):j]]
    picked += [(target, "future", e) for e in log[j + 1:j + 3]]
    near = []
    for sib in siblings:
        near += [(not is_trap(e, log[j], review), abs((date.fromisoformat(e[0]) - date.fromisoformat(review)).days),
                  h(root, stream_of(sib["attrs"]), e[0]), stream_of(sib["attrs"]), sib["attrs"], e) for e in status_log(sib)]
    near.sort()
    picked += [(s, "sibling", e, a) for *_, s, a, e in near[:ARCHIVE - len(picked)]]
    archive, records = [], {}
    for item in picked:
        stream, role, (filed, event, user) = item[:3]
        a = item[3] if len(item) > 3 else attrs
        rec_id = h(root, stream, filed)[:10]
        disposition, wording = STATUS[event]
        archive.append({"id": rec_id, "text": record_text(rec_id, stream, a, filed, wording, user)})
        records[rec_id] = {"source": 0, "role": role, "stream": stream, "site": a["Company"],
                           "date": filed, "units": int(a["Item"]), "filed": filed,
                           "disposition": disposition, "event": event}
    archive.sort(key=lambda d: d["id"])
    decisive = h(root, target, log[j][0])[:10]
    gold_decision = STATUS[log[j][1]][0]
    question = (f"Resolve the payment block on the invoice for PO {attrs['Purchasing Document']} line {attrs['Item']} "
                f"from {attrs['Name']} ({attrs['Sub spend area text'] or 'unclassified'}). Review as of {review}.")
    policy_id, index_id = h(root, "policy")[:10], h(root, "index")[:10]
    index = {"id": index_id, "text": f"Archive cross-reference.\nreceiving status log: stream {target}."}
    for arm in ARMS:
        wording = RULE if arm == "reference" else PARAPHRASES[int(h(root, "para"), 16) % len(PARAPHRASES)]
        policy = {"id": policy_id, "text": f"Current policy, clause SOURCE. {wording} {TAIL}"}
        episode = h(root, arm)[:10]
        yield ({"episode": episode, "question": question, "start": [policy, index], "archive": archive},
               {"episode": episode, "split": "p2p", "root": root, "family": "p2p_receiving", "arm": arm,
                "decision": gold_decision, "active_source": 0, "policy_id": policy_id, "index_id": index_id,
                "decisive_id": decisive,
                "proof": {"clauses": ["SOURCE"], "evidence": [policy_id, index_id, decisive],
                          "missing": ["final_source_record"] if gold_decision == "NEEDS_REVIEW" else []},
                "records": records, "review_date": review,
                "company_released_after_receipt": released_after_receipt(trace)})


def build(traces_path=TRACES):
    traces = [json.loads(line) for line in open(traces_path)]
    by_po = defaultdict(list)
    for t in traces:
        by_po[t["attrs"]["Purchasing Document"]].append(t)
    pool = defaultdict(list)  # gold -> [(no trap, hash, trace, j, review)]
    for t in traces:
        po = t["attrs"]["Purchasing Document"]
        if len(by_po[po]) < 2:
            continue  # look-alikes come from sibling lines of the same PO
        log = status_log(t)
        for j, _, review, gold in candidates(t):  # review = last valid day: the most real sibling activity is visible
            trap = any(is_trap(e, log[j], review) for s in by_po[po] if s is not t for e in status_log(s))
            pool[gold].append((not trap, h(stream_of(t["attrs"]), j), t, j, review))
    pairs, used = [], set()
    for gold in ACTIONS:
        taken = 0
        for _, key, t, j, review in sorted(pool[gold], key=lambda x: x[:2]):
            po = t["attrs"]["Purchasing Document"]
            sibs = [s for s in by_po[po] if s is not t and status_log(s)]
            if po in used or sum(len(status_log(s)) for s in sibs) < MIN_SIBLING_RECORDS or taken == PER_DECISION:
                continue
            pairs += build_root(t, sorted(sibs, key=lambda s: h(stream_of(s["attrs"])))[:3], j, review)
            used.add(po)
            taken += 1
    eligible = [t for t in traces if first(t, "Remove Payment Block")]
    stats = {"traces": len(traces), "pool": {g: len(pool[g]) for g in ACTIONS},
             "pool_with_trap": {g: sum(not x[0] for x in pool[g]) for g in ACTIONS},
             "agree_all_blocked_lines": sum(map(released_after_receipt, eligible)) / len(eligible)}
    return pairs, stats


def episodes(split="p2p"):
    """The exported split (benchmark/data/p2p_*.jsonl), so runs never need the 728 MB log."""
    cases = [json.loads(line) for line in open(DATA / "p2p_cases.jsonl")]
    golds = {g["episode"]: g for g in map(json.loads, open(DATA / "p2p_gold.jsonl"))}
    return [(c, golds[c["episode"]]) for c in cases]


if __name__ == "__main__":
    pairs, stats = build()
    DATA.mkdir(exist_ok=True)
    (DATA / "p2p_cases.jsonl").write_text("".join(json.dumps(c) + "\n" for c, _ in pairs))
    (DATA / "p2p_gold.jsonl").write_text("".join(json.dumps(g) + "\n" for _, g in pairs))
    golds = [g for _, g in pairs if g["arm"] == "reference"]
    stats.update(roots=len(golds), episodes=len(pairs),
                 decisions={d: sum(g["decision"] == d for g in golds) for d in ACTIONS},
                 agree_selected=sum(g["company_released_after_receipt"] for g in golds) / len(golds),
                 archive_sizes=sorted({len(c["archive"]) for c, _ in pairs}))
    print(json.dumps(stats, indent=1))
