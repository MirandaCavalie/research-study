"""What the model sees: the full or filtered record view, the prompt, the cross-reference parse."""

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


def view(case, gold, retrieval):
    """full: policy, index and all archive records in case order. filtered: the records whose
    site/date/units match a cross-reference entry (latest two per entry filed by the review date),
    kept in archive order (same rule as the pilot's 'attributes' view)."""
    documents = [*case["start"], *case["archive"]]
    if retrieval == "filtered":
        records, review = gold["records"], gold["review_date"]
        keep = set()
        for _, attrs in index_entries(case["start"][1]["text"]):
            eligible = sorted(((r["filed"], i) for i, r in records.items()
                               if attrs_of(r) == attrs and r["filed"] <= review), reverse=True)
            keep.update(i for _, i in eligible[:2])
        documents = [*case["start"], *(d for d in case["archive"] if d["id"] in keep)]
    return {"episode": case["episode"], "documents": documents}


def formatted_prompt(case, bundle):
    archive = "\n\n".join(f"[{doc['id']}] {doc['text']}" for doc in bundle["documents"])
    return (
        "Resolve the invoice exception from the records below. Return JSON with decision, clauses, evidence and missing. "
        "Decisions are CLEAR, HOLD or NEEDS_REVIEW. Cite the active clause and exactly three records: the policy, the archive cross-reference and the controlling entry. "
        "Use the bare values inside brackets as evidence strings, with no brackets or prefix. "
        'Use missing=["final_source_record"] when the controlling entry lacks the required final evidence. Otherwise use missing=[].\n\n'
        f"Request: {case['question']}\n\n{archive}"
    )
