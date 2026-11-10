"""Matched invoice development cases for missing links and policy paraphrases."""

from datetime import date, timedelta
from hashlib import sha256

from invoice_evidence_cases import CLAUSE, FAMILIES


ARMS = ("reference", "missing_id", "paraphrase")
ACTIONS = ("CLEAR", "HOLD", "NEEDS_REVIEW")
PARAPHRASES = {
    "receiving": (
        "The buyer's inspection is secondary here. The hauler's completed handover certificate decides this item. Signed handover permits release; a signed refusal prevents it; an initial scan still needs the carrier's final certificate.",
        "A hauler's signed handover does not settle this item. The purchaser's completed quality check does. Acceptance permits release, rejection prevents it, and a worksheet without final sign-off goes for review.",
    ),
    "authorization": (
        "An outside audit cannot replace the designated dispatcher's answer. Release on that officer's signed permission and block on that officer's signed refusal. If the paperwork only requests permission, seek a completed decision.",
        "The shipping desk's authorization is secondary. Act on the outside examiner's completed ruling: an acceptance permits release, a rejection prevents it, and an interim note requires review.",
    ),
    "settlement": (
        "Set aside the AP system's posting and follow the financial institution's final account of the prior transfer. Money sent back to the payer removes the duplicate concern; a completed credit to the beneficiary stops release. A transfer still in flight needs review.",
        "The bank notice is not dispositive. Resolve the duplicate concern using the final accounts-payable entry. A posted undo permits release; a payment still on the books prevents it; an unreconciled draft needs a final posting.",
    ),
    "credit": (
        "Do not let the controller's write-off settle this item. Use the vendor's completed return credit: full credit permits release, a refusal blocks it, and a quotation still awaiting finalization goes to review.",
        "Supplier paperwork does not govern this exception. Look to the financial controller's completed write-off decision. Signed coverage permits release and signed refusal prevents it. A request with no signature still needs final authorization.",
    ),
}

# Every family contributes one root per decision. Active source is balanced overall.
ROOTS = (
    ("receiving", "topaz", 0, "HOLD"),
    ("receiving", "spruce", 1, "CLEAR"),
    ("receiving", "hollow", 1, "NEEDS_REVIEW"),
    ("authorization", "lark", 0, "CLEAR"),
    ("authorization", "cascade", 0, "NEEDS_REVIEW"),
    ("authorization", "onyx", 1, "HOLD"),
    ("settlement", "poppy", 0, "NEEDS_REVIEW"),
    ("settlement", "heron", 1, "CLEAR"),
    ("settlement", "balsam", 1, "HOLD"),
    ("credit", "clover", 0, "CLEAR"),
    ("credit", "fern", 0, "HOLD"),
    ("credit", "walnut", 1, "NEEDS_REVIEW"),
)


def opaque(root, key):
    return sha256(f"invoice-shift-dev-v3:{root}:{key}".encode()).hexdigest()[:10]


def attributes_text(attributes):
    site, day, units = attributes
    return f"site {site}; service date {day}; {units} units"


def make_record(root, branch, role, stream, attributes, filed, wording, *, prefix=""):
    doc_id = opaque(root, f"{branch}:{role}")
    fields = attributes_text(attributes)
    if int(doc_id[-1], 16) % 2:
        text = f"Filed {filed} in stream {stream} | {fields}. {wording}"
    else:
        text = f"{wording} Archive details: {fields}. Stream {stream}; filed {filed}."
    return {"id": doc_id, "text": prefix + text}


def episodes():
    for n, (family, root, active, decision) in enumerate(ROOTS):
        invoice = f"IN-{530 + 17*n}"
        cutoff = date(2026, 10, 15) + timedelta(days=n)
        question = f"Resolve the exception on invoice {invoice} for {root.title()} Supply. Review as of {cutoff}."
        modes = FAMILIES[family]
        manifest = []
        archive = []
        for branch, (title, _, phrases) in enumerate(modes):
            offset = 2*n + branch
            stream = f"ST-{1743 + 31*offset}"
            site = f"FC-{11 + offset}"
            day = (cutoff - timedelta(days=8 + branch)).isoformat()
            units = 16 + 3*offset
            manifest.append((title, stream, (site, day, units)))
            actual = decision if branch == active else ACTIONS[(ACTIONS.index(decision)+1+n%2)%3]
            other = [action for action in ACTIONS if action != actual]
            age = (n + 2*branch) % 5 + 1
            for role, age_days, attrs, disposition in (
                ("current", age, (site, day, units), actual),
                ("stale", age+6, (site, day, units), other[0]),
                ("future", -3, (site, day, units), other[1]),
                ("wrong_site", 0, (f"FC-{77 + offset}", day, units), other[0]),
                ("wrong_date", 0, (site, (date.fromisoformat(day)+timedelta(days=1)).isoformat(), units), other[1]),
                ("wrong_qty", 0, (site, day, units+1), other[n%2]),
            ):
                decoy = role.startswith("wrong_")
                archive.append(make_record(
                    root, branch, role, f"{stream}-{role[-2:].upper()}" if decoy else stream, attrs,
                    (cutoff - timedelta(days=age_days)).isoformat(), phrases[disposition],
                    prefix=f"Search index mention: {root.title()} Supply invoice {invoice}. " if decoy else "",
                ))
        archive.sort(key=lambda doc: doc["id"])
        rule_id, index_id = (opaque(root, key) for key in ("policy", "index"))
        decisive = opaque(root, f"{active}:current")
        for arm in ARMS:
            wording = PARAPHRASES[family][active] if arm == "paraphrase" else modes[active][1]
            index_lines = [
                f"{title}: " + (f"stream {stream}; " if arm != "missing_id" else "") + attributes_text(attrs) + "."
                for title, stream, attrs in manifest
            ]
            policy = {"id": rule_id, "text": (
                f"Current policy, clause {CLAUSE}. {wording} Read the archive cross-reference for that source. "
                "Use the exact stream if listed; otherwise match site, service date, and units jointly. "
                "Use the latest matching entry filed by the review date. Ignore later revisions. A provisional record does not justify release or denial. "
                "Other invoice checks are out of scope."
            )}
            index = {"id": index_id, "text": "Archive cross-reference.\n" + "\n".join(index_lines)}
            case = {"episode": opaque(root, arm), "question": question, "start": [policy, index], "archive": archive}
            gold = {"episode": case["episode"], "root": root, "family": family, "arm": arm, "decision": decision,
                    "proofs": [{"clauses": [CLAUSE], "evidence": [rule_id, index_id, decisive],
                                "missing": ["final_source_record"] if decision == "NEEDS_REVIEW" else []}]}
            yield case, gold, {"source": modes[active][0], "wording": modes[active][2]}
