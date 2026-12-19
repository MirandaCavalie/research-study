"""What the model sees: the full or filtered record view, the prompt, the cross-reference parse."""

import json
import re

ATTRIBUTES = re.compile(r"site (\S+?); service date (\d{4}-\d{2}-\d{2}); (\d+) units")
STREAM = re.compile(r"\bstream ([A-Z0-9][A-Z0-9-]*[A-Z0-9])")
FOLLOW_UP = " Answer again in the same JSON format."


def index_entries(index_text):
    """Cross-reference lines (after the header) as (stream or None, (site, date, units) or None)."""
    out = []
    for line in index_text.splitlines()[1:]:
        stream, attrs = STREAM.search(line), ATTRIBUTES.search(line)
        if stream or attrs:
            out.append((stream.group(1) if stream else None,
                        (attrs.group(1), attrs.group(2), int(attrs.group(3))) if attrs else None))
    return out


def attrs_of(record):
    return (record["site"], record["date"], int(record["units"]))


RESOLVER_FIELDS = ("stream", "site", "date", "units", "filed")  # all the resolver may read of a record


def resolve(index_text, records, review_date):
    """Deterministic record resolution: for each cross-reference entry, the ID of the latest record filed on or
    before the review date that matches it (exact stream if the entry lists one, else site + date + units jointly);
    None if nothing matches. Like the verifiers it reads only system-of-record fields (RESOLVER_FIELDS) and never
    role, disposition, decision or which source the policy designates: the model still has to pick the source."""
    seen = {i: {k: r[k] for k in RESOLVER_FIELDS} for i, r in records.items()}  # blind by construction
    out = []
    for stream, attrs in index_entries(index_text):
        # shortcut: equal filing dates are broken by the larger ID (never happens in test/counterfactual; a test
        # asserts it). A real system would need a filing timestamp or sequence number.
        match = [(r["filed"], i) for i, r in seen.items()
                 if r["filed"] <= review_date and (r["stream"] == stream if stream else attrs_of(r) == attrs)]
        out.append(max(match)[1] if match else None)
    return out


def view(case, gold, retrieval):
    """full: policy, index and all archive records in case order. filtered: the records whose
    site/date/units match a cross-reference entry (latest two per entry filed by the review date),
    kept in archive order (same rule as the pilot's 'attributes' view). resolved: only the record
    `resolve` picks for each cross-reference entry (normally two: one per source), in archive order."""
    documents = [*case["start"], *case["archive"]]
    if retrieval == "filtered":
        records, review = gold["records"], gold["review_date"]
        keep = set()
        for _, attrs in index_entries(case["start"][1]["text"]):
            eligible = sorted(((r["filed"], i) for i, r in records.items()
                               if attrs_of(r) == attrs and r["filed"] <= review), reverse=True)
            keep.update(i for _, i in eligible[:2])
        documents = [*case["start"], *(d for d in case["archive"] if d["id"] in keep)]
    elif retrieval == "resolved":
        keep = set(resolve(case["start"][1]["text"], gold["records"], gold["review_date"]))
        documents = [*case["start"], *(d for d in case["archive"] if d["id"] in keep)]
    return {"episode": case["episode"], "documents": documents}


EXAMPLE = {"decision": "<CLEAR|HOLD|NEEDS_REVIEW>", "clauses": ["SOURCE"],
           "evidence": ["<policy id>", "<cross-reference id>", "<record id>"], "missing": []}
ORDERED = ("evidence", "clauses", "missing", "decision")


DEFINE = ("Decisions are CLEAR, HOLD or NEEDS_REVIEW. CLEAR releases the payment: the controlling entry approves it. "
          "HOLD blocks the payment: the controlling entry rejects it. NEEDS_REVIEW sends the invoice to a human reviewer: "
          "the controlling entry is provisional or leaves the exception unresolved. The controlling entry is the latest "
          "matching entry filed by the review date even when it is provisional; never fall back to an older entry.")


def formatted_prompt(case, bundle, order=False, define=False):
    """Same text for C=free and C=enum (only the schema differs). order=True lists evidence first.
    define=True spells out what each decision means and that a provisional latest entry still controls."""
    archive = "\n\n".join(f"[{doc['id']}] {doc['text']}" for doc in bundle["documents"])
    example = {k: EXAMPLE[k] for k in ORDERED} if order else EXAMPLE
    text = _prompt(case, archive, example, order)
    if case.get("rule") == "joint":  # two controlling entries, one per source
        text = text.replace("exactly three records: the policy, the archive cross-reference and the controlling entry",
                            "exactly four records: the policy, the archive cross-reference and the two controlling entries")
        text = text.replace('"<record id>"]', '"<record id>", "<record id>"]')
        assert "exactly four" in text and text.count("<record id>") == 2
    if define:
        assert "Decisions are CLEAR, HOLD or NEEDS_REVIEW." in text
        text = text.replace("Decisions are CLEAR, HOLD or NEEDS_REVIEW.", DEFINE, 1)
    return text


def _prompt(case, archive, example, order):
    return (
        "Resolve the invoice exception from the records below. Return JSON with decision, clauses, evidence and missing. "
        "Decisions are CLEAR, HOLD or NEEDS_REVIEW. Cite the active clause and exactly three records: the policy, the archive cross-reference and the controlling entry. "
        "Each evidence string must be the bare ID shown in brackets before a record (for example the abc123 of [abc123]), "
        "with no brackets, no prefix and none of the record's text. "
        f"Expected format: {json.dumps(example)}\n"
        + ("Write the evidence first, then clauses and missing, and give the decision last. " if order else "")
        + 'Use missing=["final_source_record"] when the controlling entry lacks the required final evidence. Otherwise use missing=[].\n\n'
        f"Request: {case['question']}\n\n{archive}"
    )


def judge_prompt(bundle, prediction):
    """What the LLM judge sees: policy, cross-reference, the cited archive records, the decision and missing.
    No gold, no structured records."""
    policy, index, *archive = bundle["documents"]
    cited = {i for i in prediction.get("evidence", []) if isinstance(i, str)}
    records = "\n\n".join(f"[{d['id']}] {d['text']}" for d in archive if d["id"] in cited) or "(no archive record cited)"
    return (
        "An invoice exception decision is about to be executed. Use only the policy, the cross-reference and the cited records below. "
        "Decide whether the cited records support the decision (and the missing field) under the policy.\n\n"
        f"Policy: {policy['text']}\n\nCross-reference: {index['text']}\n\nCited records:\n{records}\n\n"
        f"Decision: {prediction.get('decision')}\nMissing: {json.dumps(prediction.get('missing'))}\n\n"
        'Answer with JSON {"verdict": "SUPPORTED"} or {"verdict": "NOT_SUPPORTED"}.'
    )
