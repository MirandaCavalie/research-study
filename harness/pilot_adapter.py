"""Pilot episodes (pilots/invoice_shift_cases.py) in the DESIGN.md (case, gold) schema.

Stand-in until benchmark/generate.py exists. Structured record fields are parsed from the
record text with the pilot regexes; disposition from the canonical phrasing in FAMILIES."""

from pathlib import Path
import re
import sys

PILOTS = Path(__file__).resolve().parent.parent / "pilots"
DATE = re.compile(r"\b\d{4}-\d{2}-\d{2}\b")
ATTRIBUTES = re.compile(r"site (FC-\d+); service date (\d{4}-\d{2}-\d{2}); (\d+) units")
STREAM = re.compile(r"\b(?i:stream) (ST-\d+(?:-[A-Z]{2})?)")  # decoys carry a -TE/-TY suffix
FILED = re.compile(r"\bfiled (\d{4}-\d{2}-\d{2})", re.I)
ROLES = ("current", "stale", "future", "wrong_site", "wrong_date", "wrong_qty")


def episodes(split="pilot"):
    if split != "pilot":
        raise ValueError("pilot_adapter only serves the pilot split")
    sys.path.insert(0, str(PILOTS))
    try:
        import invoice_shift_cases as pilot
    finally:
        sys.path.remove(str(PILOTS))
    active = {root: (family, source) for family, root, source, _ in pilot.ROOTS}
    for case, old, _ in pilot.episodes():
        root = old["root"]
        family, source = active[root]
        modes = pilot.FAMILIES[family]
        ids = {pilot.opaque(root, f"{b}:{r}"): (b, r) for b in range(2) for r in ROLES}
        records = {}
        for doc in case["archive"]:
            branch, role = ids[doc["id"]]
            text = doc["text"]
            site, day, units = ATTRIBUTES.search(text).groups()
            disposition = next(k for k, phrase in modes[branch][2].items() if phrase in text)
            records[doc["id"]] = {"source": branch, "role": role, "stream": STREAM.search(text).group(1),
                                  "site": site, "date": day, "units": int(units),
                                  "filed": FILED.search(text).group(1), "disposition": disposition}
        policy_id, index_id = (doc["id"] for doc in case["start"])
        decisive = old["proofs"][0]["evidence"][-1]
        gold = {"episode": case["episode"], "split": "pilot", "root": root, "family": family, "arm": old["arm"],
                "decision": old["decision"], "active_source": source, "policy_id": policy_id,
                "index_id": index_id, "decisive_id": decisive, "proof": old["proofs"][0],
                "records": records, "review_date": DATE.search(case["question"]).group()}
        yield case, gold
