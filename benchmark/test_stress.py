"""Checks on the stress split (archive size and the joint rule) and on the two-source real split (p2p2).
Run: python3 -m unittest benchmark.test_stress"""

import unittest
from collections import Counter

from benchmark.p2p import episodes as p2p_episodes
from benchmark.stress import LEVELS, SIZES, combine, episodes
from harness.verifiers import JOINT_FAIL, consistency, valid_citations
from harness.view import formatted_prompt, resolve, view

PAIRS = list(episodes())


def answer(gold, decision=None, records=None):
    ids = gold.get("decisive_ids") or [gold["decisive_id"]]
    decision = decision or gold["decision"]
    return {"decision": decision, "clauses": ["SOURCE"], "evidence": [gold["policy_id"], gold["index_id"], *(records or ids)],
            "missing": ["final_source_record"] if decision == "NEEDS_REVIEW" else []}


def check(case, gold, prediction):
    extra = {"rule": gold["rule"]} if gold.get("rule") else {}
    return consistency(view(case, gold, "full"), gold["records"], gold["review_date"], prediction, **extra)


class Stress(unittest.TestCase):
    def test_levels_are_balanced_and_paired_by_root(self):
        refs = [g for _, g in PAIRS if g["arm"] == "reference"]
        self.assertEqual(Counter((g["stress"], g["decision"]) for g in refs), {(lv, d): 32 for lv in LEVELS for d in ("CLEAR", "HOLD", "NEEDS_REVIEW")})
        roots = {lv: {g["root"] for g in refs if g["stress"] == lv} for lv in LEVELS}
        self.assertTrue(all(r == roots["n12"] and len(r) == 96 for r in roots.values()))
        self.assertEqual(len({g["episode"] for _, g in PAIRS}), len(PAIRS))

    def test_size_changes_only_the_distractors(self):
        for case, gold in PAIRS:
            if gold["stress"] == "joint":
                continue
            n = int(gold["stress"][1:])
            self.assertIn(n, SIZES)
            self.assertEqual(len(case["archive"]), n)
            self.assertEqual({d["id"] for d in case["archive"]}, set(gold["records"]))
            self.assertEqual(gold["records"][gold["decisive_id"]]["disposition"], gold["decision"])
            every = valid_citations(view(case, gold, "full"), gold["records"], gold["review_date"], {"evidence": list(gold["records"])})
            self.assertEqual(len(every), 2)  # one current record per source, whatever the archive size
            self.assertTrue(check(case, gold, answer(gold))[0])

    def test_joint_rule_needs_both_records(self):
        self.assertEqual([combine(x) for x in (["CLEAR", "CLEAR"], ["CLEAR", "HOLD"], ["NEEDS_REVIEW", "CLEAR"], ["NEEDS_REVIEW", "HOLD"])],
                         ["CLEAR", "HOLD", "NEEDS_REVIEW", "HOLD"])
        joint = [(c, g) for c, g in PAIRS if g["stress"] == "joint"]
        self.assertEqual(len(joint), 96)
        for case, gold in joint:
            ids = gold["decisive_ids"]
            self.assertEqual(combine(gold["records"][i]["disposition"] for i in ids), gold["decision"])
            self.assertEqual(set(resolve(case["start"][1]["text"], gold["records"], gold["review_date"])), set(ids))
            self.assertTrue(check(case, gold, answer(gold))[0])
            self.assertEqual(check(case, gold, answer(gold, records=ids[:1])), (False, JOINT_FAIL))  # one source is not enough
            wrong = next(d for d in ("CLEAR", "HOLD", "NEEDS_REVIEW") if d != gold["decision"])
            self.assertFalse(check(case, gold, answer(gold, decision=wrong))[0])
            self.assertIn("exactly four records", formatted_prompt(case, view(case, gold, "full")))
        # reading a single source is right at most two times in three
        for b in (0, 1):
            self.assertLessEqual(sum(g["records"][g["decisive_ids"][b]]["disposition"] == g["decision"] for _, g in joint) / 96, 0.67)


class TwoSourceRealSplit(unittest.TestCase):
    def test_same_roots_and_gold_as_p2p_with_a_second_valid_record(self):
        one, two = p2p_episodes("p2p"), p2p_episodes("p2p2")
        self.assertEqual([(g["root"], g["arm"], g["decision"], g["decisive_id"]) for _, g in one],
                         [(g["root"], g["arm"], g["decision"], g["decisive_id"]) for _, g in two])
        self.assertFalse({g["episode"] for _, g in one} & {g["episode"] for _, g in two})
        follow_invoice = 0
        for case, gold in two:
            recs = gold["records"]
            picked = resolve(case["start"][1]["text"], recs, gold["review_date"])
            self.assertEqual(picked[0], gold["decisive_id"])
            self.assertEqual((recs[picked[1]]["source"], recs[picked[1]]["role"]), (1, "current"))
            every = valid_citations(view(case, gold, "full"), recs, gold["review_date"], {"evidence": list(recs)})
            self.assertEqual(set(every), set(picked))  # the check accepts both logs: it is not an oracle
            self.assertTrue(check(case, gold, answer(gold))[0])
            follow_invoice += recs[picked[1]]["disposition"] == gold["decision"]
        self.assertLess(follow_invoice / len(two), 0.4)


if __name__ == "__main__":
    unittest.main()
