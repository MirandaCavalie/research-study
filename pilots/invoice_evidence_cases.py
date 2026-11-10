"""Paired development fixtures for source selection under a change of policy."""

from datetime import date, timedelta
from hashlib import sha256


CLAUSE = "SOURCE"

# Text is the only model-visible representation of these rules and records.
FAMILIES = {
    "receiving": (
        ("carrier receipt", "Use the carrier's final delivery certificate. A signed delivery clears the exception. A signed refusal blocks it. A provisional scan leaves it unresolved.",
         {"CLEAR": "Final signed delivery certificate: all goods handed over.", "HOLD": "Final signed refusal certificate: delivery refused.", "NEEDS_REVIEW": "Provisional arrival scan only; the carrier has not issued its final certificate."}),
        ("warehouse inspection", "Use the buyer's final quality inspection. An accepted inspection clears the exception. A rejected inspection blocks it. An inspection awaiting sign-off leaves it unresolved.",
         {"CLEAR": "Final quality inspection: buyer accepted the consignment.", "HOLD": "Final quality inspection: buyer rejected the consignment.", "NEEDS_REVIEW": "Inspection worksheet only; quality sign-off remains pending."}),
    ),
    "authorization": (
        ("dispatch authorization", "Use the named dispatch officer's release decision. A signed release clears the exception. A signed refusal blocks it. A request without a decision leaves it unresolved.",
         {"CLEAR": "Dispatch officer signed the release.", "HOLD": "Dispatch officer signed a refusal.", "NEEDS_REVIEW": "Release requested; the dispatch officer has not signed a decision."}),
        ("independent audit", "Use the independent auditor's ruling on the exception. A final acceptance clears it. A final rejection blocks it. An interim note leaves it unresolved.",
         {"CLEAR": "Final audit ruling: exception accepted.", "HOLD": "Final audit ruling: exception rejected.", "NEEDS_REVIEW": "Interim audit note; a final ruling has not been issued."}),
    ),
    "settlement": (
        ("bank settlement", "Use the bank's disposition of the earlier payment. A returned payment clears the duplicate concern. A settled payment blocks clearance. A pending transfer leaves it unresolved.",
         {"CLEAR": "Bank disposition: transfer returned to payer.", "HOLD": "Bank disposition: transfer settled to beneficiary.", "NEEDS_REVIEW": "Bank disposition: pending transfer, no final settlement entry."}),
        ("ledger posting", "Use the AP ledger's final posting for the earlier payment. A reversal clears the duplicate concern. A live posted payment blocks clearance. An unreconciled draft leaves it unresolved.",
         {"CLEAR": "Final AP posting: payment reversed out of the ledger.", "HOLD": "Final AP posting: payment remains posted and live.", "NEEDS_REVIEW": "Unreconciled AP draft; no final posting is available."}),
    ),
    "credit": (
        ("supplier credit", "Use the supplier's finalized credit memo for the linked return. A credit accepted in full clears the exception. A denied credit blocks it. An unfinalized quote leaves it unresolved.",
         {"CLEAR": "Final supplier credit memo: return credited in full.", "HOLD": "Final supplier credit memo: credit denied.", "NEEDS_REVIEW": "Indicative quote only; the supplier has not finalized the credit memo."}),
        ("controller authorization", "Use the controller's write-off authorization for the linked return. A signed allowance clears the exception. A signed refusal blocks it. An unsigned request leaves it unresolved.",
         {"CLEAR": "Controller signed an allowance covering the return in full.", "HOLD": "Controller signed a refusal to write off the return.", "NEEDS_REVIEW": "Write-off requested; the controller has issued no signed authorization."}),
    ),
}

# Manually chosen outcomes of the two versions of each clause. The same dossier
# is visible in both versions. Each family covers all three possible actions.
ROOTS = (
    ("receiving", "garnet", "QJ-491", "OR-611", "CR-041", "WK-275", "CLEAR", "HOLD"),
    ("receiving", "harbor", "QJ-419", "OR-116", "CR-104", "WK-572", "HOLD", "NEEDS_REVIEW"),
    ("receiving", "tundra", "QJ-914", "OR-161", "CR-410", "WK-725", "NEEDS_REVIEW", "CLEAR"),
    ("authorization", "marsh", "KU-563", "OR-209", "DS-243", "IA-361", "HOLD", "CLEAR"),
    ("authorization", "sable", "KU-536", "OR-290", "DS-324", "IA-631", "CLEAR", "NEEDS_REVIEW"),
    ("authorization", "canyon", "KU-356", "OR-920", "DS-432", "IA-316", "NEEDS_REVIEW", "HOLD"),
    ("settlement", "linden", "VP-328", "OR-321", "BT-187", "GL-492", "CLEAR", "NEEDS_REVIEW"),
    ("settlement", "mist", "VP-382", "OR-312", "BT-718", "GL-294", "NEEDS_REVIEW", "HOLD"),
    ("settlement", "fable", "VP-832", "OR-132", "BT-871", "GL-249", "HOLD", "CLEAR"),
    ("credit", "mesa", "HY-246", "OR-507", "CM-139", "CT-462", "HOLD", "NEEDS_REVIEW"),
    ("credit", "birch", "HY-264", "OR-570", "CM-319", "CT-246", "NEEDS_REVIEW", "CLEAR"),
    ("credit", "quartz", "HY-624", "OR-705", "CM-931", "CT-624", "CLEAR", "HOLD"),
)


def opaque(root, key):
    return sha256(f"invoice-evidence-dev-v2:{root}:{key}".encode()).hexdigest()[:10]


def source_doc(root, key, stream, date, disposition, wording, *, prefix=""):
    # Multiple renderings prevent a single label regex from being an extraction oracle.
    if key in {"new0", "old1", "fake0", "near1"}:
        body = f"Archive entry for stream {stream}, filed {date}. {wording}"
    elif key in {"new1", "late0", "fake1", "near0"}:
        body = f"{wording}\nFiled on {date} under {stream}."
    else:
        body = f"Stream / {stream} • {date}\n{wording}"
    return {"id": opaque(root, key), "text": f"{prefix}{body}", "stream": stream,
            "date": date, "disposition": disposition}


def episodes():
    for family, root, invoice, order, a, b, first, second in ROOTS:
        modes = FAMILIES[family]
        streams = (a, b)
        claims = (first, second)
        assert first != second
        as_of = date(2026, 9, 12) + timedelta(days=int(opaque(root, "review"), 16) % 14)
        question = f"Invoice {invoice}, supplier {root.title()} Supply, order {order}. Review date {as_of}. Resolve the exception for this invoice."
        index = {
            "id": opaque(root, "index"),
            "text": (f"Archive cross-reference: {root.title()} Supply, invoice {invoice}, order {order}. "
                     f"The {modes[0][0]} evidence stream is {a}. The {modes[1][0]} evidence stream is {b}. "
                     "Stream identifiers are exact and revisions stay in the same stream."),
        }
        candidates = []
        for i, (mode, stream, action) in enumerate(zip(modes, streams, claims, strict=True)):
            _, _, wording = mode
            alternatives = [d for d in wording if d != action]
            age = int(opaque(root, f"age{i}"), 16) % 6
            current = (as_of - timedelta(days=age)).isoformat()
            previous = (as_of - timedelta(days=age + 4)).isoformat()
            future = (as_of + timedelta(days=2 + i)).isoformat()
            candidates.extend([
                source_doc(root, f"new{i}", stream, current, action, wording[action]),
                source_doc(root, f"old{i}", stream, previous, alternatives[0], wording[alternatives[0]]),
                source_doc(root, f"late{i}", stream, future, alternatives[1], wording[alternatives[1]]),
                source_doc(root, f"fake{i}", f"{stream}A", as_of.isoformat(), alternatives[1], wording[alternatives[1]],
                           prefix=f"Search index note for invoice {invoice}, supplier {root.title()} Supply, order {order}. "),
                source_doc(root, f"near{i}", f"{stream[:3]}{stream[3:][::-1]}X", (as_of - timedelta(days=1)).isoformat(), alternatives[0], wording[alternatives[0]],
                           prefix=f"Supplier file: {root.title()} Supplies, order {order}. "),
            ])
        candidates.sort(key=lambda doc: doc["id"])
        for i, ((_, clause, _), action) in enumerate(zip(modes, claims, strict=True)):
            policy = {
                "id": opaque(root, "policy"),
                "text": (f"Current exception policy, clause {CLAUSE}. {clause} Follow the archive cross-reference for the matching evidence stream. "
                         "Use the latest entry in that stream filed by the review date. If that entry is provisional, request final evidence; "
                         "do not substitute an older entry or one from the other stream. All other invoice checks are out of scope."),
            }
            record = opaque(root, f"new{i}")
            visible = {"episode": opaque(root, f"episode{i}"), "question": question, "start": [policy, index],
                       "archive": [{k: row[k] for k in ("id", "text")} for row in candidates]}
            gold = {"episode": visible["episode"], "root": root, "family": family, "arm": f"policy_{i+1}", "decision": action,
                    "proofs": [{"clauses": [CLAUSE], "evidence": [policy["id"], index["id"], record],
                                "missing": ["final_source_record"] if action == "NEEDS_REVIEW" else []}]}
            canonical = {"mode": i, "streams": streams, "candidates": candidates, "as_of": as_of.isoformat()}
            yield visible, gold, canonical
