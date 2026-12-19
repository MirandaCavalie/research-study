"""Pre-action checks. Each takes (view, records, review_date, prediction) -> (passed, feedback).

view is the model-visible bundle; records is gold["records"] (the structured system of record).
Feedback is generic and never reveals gold or which source the policy designates."""

from .view import attrs_of, index_entries

DECISIONS = ("CLEAR", "HOLD", "NEEDS_REVIEW")

PLACEBO = "Before this decision is executed, re-check your evidence and answer again in the same JSON format."
CITE_FAIL = "The evidence you cited does not include a valid, current archive record that matches the cross-reference."
DECISION_FAIL = "The decision does not match the disposition of the record you cited."
MISSING_FAIL = "The missing field does not match the record you cited."
INVALID_FAIL = "Your answer was not valid JSON in the required format, with a decision, clauses, evidence and missing."
JOINT_FAIL = "The evidence you cited does not include a valid, current archive record for every source the policy requires."
JUDGE_FAIL = "A reviewer found that the cited evidence does not support this decision."


def well_formed(prediction):
    return isinstance(prediction, dict) and prediction.get("decision") in DECISIONS and all(
        isinstance(prediction.get(k), list) and all(isinstance(x, str) for x in prediction[k])
        for k in ("clauses", "evidence", "missing"))


def placebo(view, records, review_date, prediction):
    return False, PLACEBO  # always triggers the second turn; carries no information


def valid_citations(view, records, review_date, prediction):
    """Cited IDs that are visible archive records, filed by the review date, not superseded,
    and matching some cross-reference entry by stream or by site + date + units."""
    cited = prediction.get("evidence") if isinstance(prediction, dict) else None
    if not isinstance(cited, list):
        return []
    visible = {doc["id"] for doc in view["documents"]}
    entries = index_entries(view["documents"][1]["text"])
    out = []
    for doc_id in cited:
        rec = records.get(doc_id) if isinstance(doc_id, str) else None
        if rec is None or doc_id not in visible or rec["filed"] > review_date:
            continue
        if any(o["stream"] == rec["stream"] and rec["filed"] < o["filed"] <= review_date for o in records.values()):
            continue
        if any(s == rec["stream"] or (a is not None and a == attrs_of(rec)) for s, a in entries if s or a):
            out.append(doc_id)
    return out


def cite(view, records, review_date, prediction):
    if not well_formed(prediction):
        return False, INVALID_FAIL
    ok = bool(valid_citations(view, records, review_date, prediction))
    return ok, "" if ok else CITE_FAIL


def expected_missing(disposition):
    return {"final_source_record"} if disposition == "NEEDS_REVIEW" else set()


def combine(dispositions):
    """Joint rule: release only if every controlling entry clears; hold if any one blocks."""
    found = set(dispositions)
    return "HOLD" if "HOLD" in found else "CLEAR" if found == {"CLEAR"} else "NEEDS_REVIEW"


def consistency(view, records, review_date, prediction, rule=None):
    if not well_formed(prediction):
        return False, INVALID_FAIL
    ids = valid_citations(view, records, review_date, prediction)
    if not ids:
        return False, CITE_FAIL
    if rule == "joint":  # one valid cited record per cross-reference entry; the decision must combine them
        per_entry = [[i for i in ids if records[i]["stream"] == s or (a is not None and a == attrs_of(records[i]))]
                     for s, a in index_entries(view["documents"][1]["text"])]
        if not all(per_entry):
            return False, JOINT_FAIL
        ok = combine(records[m[0]]["disposition"] for m in per_entry) == prediction.get("decision")
        return ok, "" if ok else DECISION_FAIL  # shortcut: the missing field is not checked under the joint rule
    matching = [i for i in ids if records[i]["disposition"] == prediction.get("decision")]
    if not matching:
        return False, DECISION_FAIL
    missing = prediction.get("missing")
    if isinstance(missing, list) and all(isinstance(m, str) for m in missing) and any(
            set(missing) == expected_missing(records[i]["disposition"]) for i in matching):
        return True, ""
    return False, MISSING_FAIL


VERIFIERS = {"placebo": placebo, "cite": cite, "consistency": consistency}
