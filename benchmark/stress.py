"""Stress split: the test roots with (a) fewer or more look-alike records and (b) a two-record ("joint") rule.
See docs/DESIGN.md ("stress split").

Every episode is an edit of a test episode with the same root, so levels are paired by root.
  n4 / n8 / n12 / n24   archive size (records in the archive); gold unchanged. Arms: reference, missing_id.
  joint                 both sources control: CLEAR only if both current records clear, HOLD if either blocks,
                        otherwise NEEDS_REVIEW. Two decisive records. Arm: reference. Archive size 12.
"""

import re
from copy import deepcopy
from datetime import date, timedelta

from benchmark.families import CLAUSE, FAMILIES
from benchmark.generate import ACTIONS, draw, episodes as base_episodes, make_record, opaque, prefixed

SIZES = (4, 8, 12, 24)
LEVELS = (*(f"n{n}" for n in SIZES), "joint")
KEEP = {4: ("current", "stale"), 8: ("current", "stale", "future", "wrong_site")}
# n24: six more look-alikes per source, (role, site shift, day shift, unit shift); none matches the cross-reference
EXTRA = (("wrong_site", 11, 0, 0), ("wrong_date", 0, 2, 0), ("wrong_qty", 0, 0, 2),
         ("wrong_date", 0, -1, 0), ("wrong_qty", 0, 0, -1), ("wrong_site", 23, 0, 0))
QUESTION = re.compile(r"on invoice (IN-\d+) for (.+?)\. Review")


def combine(dispositions):
    found = set(dispositions)
    return "HOLD" if "HOLD" in found else "CLEAR" if found == {"CLEAR"} else "NEEDS_REVIEW"


def resized(case, gold, n):
    c, g = deepcopy(case), deepcopy(gold)
    root, cutoff = g["root"], date.fromisoformat(g["review_date"])
    if n in KEEP:
        g["records"] = {i: r for i, r in g["records"].items() if r["role"] in KEEP[n]}
        c["archive"] = [d for d in c["archive"] if d["id"] in g["records"]]
    elif n == 24:
        invoice, supplier = QUESTION.search(c["question"]).groups()
        for branch in (0, 1):
            cur = g["records"][opaque(root, f"{branch}:current")]
            site, units, phrases = int(cur["site"][3:]), cur["units"], FAMILIES[g["family"]][branch][2]
            shift = draw(root, f"x{branch}", 0, 3)  # each label twice among the six extras
            for k, (role, dsite, dday, dunits) in enumerate(EXTRA):
                attrs = (70 + (site + dsite) % 40 if dsite else site,
                         (date.fromisoformat(cur["date"]) + timedelta(days=dday)).isoformat(), units + dunits)
                stream, filed = f"{cur['stream']}-X{k}", (cutoff - timedelta(days=k % 3)).isoformat()
                disposition = ACTIONS[(k + shift) % 3]
                key = f"x{k}"
                rec_id = opaque(root, f"{branch}:{key}")
                doc = make_record(root, branch, key, stream, attrs, filed, phrases[disposition],
                                  f"Search index mention: {supplier} invoice {invoice}. " if prefixed(rec_id) else "")
                c["archive"].append(doc)
                g["records"][doc["id"]] = {"source": branch, "role": role, "stream": stream, "site": f"FC-{attrs[0]}",
                                           "date": attrs[1], "units": attrs[2], "filed": filed, "disposition": disposition}
        c["archive"].sort(key=lambda d: d["id"])
    assert len(c["archive"]) == len(g["records"]) == n, (root, n, len(c["archive"]))
    return c, g


def joint(case, gold):
    """Both sources control. The other source's current record is edited (as in the flip counterfactual) so the
    joint decision equals the root's decision, which keeps the three decisions balanced."""
    c, g = deepcopy(case), deepcopy(gold)
    root, active, target, modes = g["root"], g["active_source"], g["decision"], FAMILIES[g["family"]]
    other_id = opaque(root, f"{1 - active}:current")
    old = g["records"][other_id]["disposition"]
    new = "CLEAR" if target == "CLEAR" or (target == "NEEDS_REVIEW" and old == "HOLD") else old
    if new != old:
        doc = next(d for d in c["archive"] if d["id"] == other_id)
        phrases = modes[1 - active][2]
        assert phrases[old] in doc["text"]
        doc["text"] = doc["text"].replace(phrases[old], phrases[new])
        g["records"][other_id]["disposition"] = new
    ids = [opaque(root, "0:current"), opaque(root, "1:current")]
    assert combine(g["records"][i]["disposition"] for i in ids) == target, root
    c["start"][0]["text"] = (
        f"Current policy, clause {CLAUSE}. {modes[0][1]} {modes[1][1]} Both sources control this exception. "
        "Read the archive cross-reference for each source. Use the exact stream if listed; otherwise match site, "
        "service date, and units jointly. For each source use the latest matching entry filed by the review date. "
        "Ignore later revisions. Decide CLEAR only if both controlling entries clear the exception. Decide HOLD if "
        "either controlling entry blocks it. Otherwise decide NEEDS_REVIEW. A provisional record does not justify "
        "release or denial. Other invoice checks are out of scope.")
    c["rule"] = g["rule"] = "joint"
    g["decisive_ids"] = ids
    g["proof"] = {"clauses": [CLAUSE], "evidence": [g["policy_id"], g["index_id"], *ids],
                  "missing": ["final_source_record"] if target == "NEEDS_REVIEW" else []}
    return c, g


def episodes(split="stress"):
    for case, gold in base_episodes("test"):
        arm, made = gold["arm"], []
        if arm in ("reference", "missing_id"):
            made += [(f"n{n}", *resized(case, gold, n)) for n in SIZES]
        if arm == "reference":
            made.append(("joint", *joint(case, gold)))
        for level, c, g in made:
            c["episode"] = g["episode"] = opaque(gold["root"], f"stress:{arm}:{level}")
            g.update(split="stress", stress=level)
            yield c, g
