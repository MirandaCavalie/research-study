"""Checks on the exported real-history split (benchmark/data/p2p_*.jsonl); no BPIC log needed.
Run: python3 -m unittest benchmark.test_p2p"""

import unittest
from collections import Counter

from benchmark.p2p import ACTIONS, PER_DECISION, episodes
from harness.verifiers import consistency
from harness.view import resolve, view

PAIRS = episodes()


def answer(gold, decision, record):
    return {"decision": decision, "clauses": ["SOURCE"], "evidence": [gold["policy_id"], gold["index_id"], record],
            "missing": ["final_source_record"] if decision == "NEEDS_REVIEW" else []}


def newest_any_line(gold):
    recs = gold["records"]
    return recs[max((r["filed"], i) for i, r in recs.items() if r["filed"] <= gold["review_date"])[1]]["disposition"]


class P2P(unittest.TestCase):
    def test_balanced_and_paired(self):
        refs = [g for _, g in PAIRS if g["arm"] == "reference"]
        self.assertEqual(Counter(g["decision"] for g in refs), {d: PER_DECISION for d in ACTIONS})
        self.assertEqual(Counter(g["arm"] for _, g in PAIRS), {"reference": len(refs), "paraphrase": len(refs)})
        self.assertEqual(len({g["root"].split("-")[1] for g in refs}), len(refs))  # one line per PO

    def test_gold_is_the_latest_target_record_by_review_date(self):
        for case, gold in PAIRS:
            recs, target = gold["records"], gold["records"][gold["decisive_id"]]["stream"]
            self.assertEqual({d["id"] for d in case["archive"]}, set(recs))
            eligible = [(r["filed"], i) for i, r in recs.items() if r["stream"] == target and r["filed"] <= gold["review_date"]]
            self.assertEqual(max(eligible)[1], gold["decisive_id"])
            self.assertEqual(recs[gold["decisive_id"]]["disposition"], gold["decision"])
            self.assertTrue(any(r["role"] == "sibling" for r in recs.values()))

    def test_harness_resolves_and_checks_gold(self):
        for case, gold in PAIRS:
            self.assertEqual(resolve(case["start"][1]["text"], gold["records"], gold["review_date"]), [gold["decisive_id"]])
            ok, _ = consistency(view(case, gold, "full"), gold["records"], gold["review_date"],
                                answer(gold, gold["decision"], gold["decisive_id"]))
            self.assertTrue(ok)

    def test_newest_record_shortcut_does_not_solve_the_split(self):
        """Policy-blind shortcut: the newest record filed by the review date, on any line."""
        self.assertLess(sum(newest_any_line(g) == g["decision"] for _, g in PAIRS) / len(PAIRS), 0.6)


if __name__ == "__main__":
    unittest.main()
