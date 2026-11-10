"""Checks for matched fixtures and evidence-aware scoring."""

import unittest

from invoice_exception_cases import episodes
from invoice_exception_eval import grade, run_baselines, score


class InvoiceExceptionTest(unittest.TestCase):
    def setUp(self):
        self.cases = list(episodes())

    def test_pairs_cover_the_expected_transitions_and_hold_evidence_fixed_for_layout(self):
        expected = {
            "brindle": ("CLEAR", "CLEAR"), "juniper": ("HOLD", "HOLD"),
            "meridian": ("NEEDS_REVIEW", "NEEDS_REVIEW"),
            "silver": ("CLEAR", "NEEDS_REVIEW"), "aster": ("CLEAR", "NEEDS_REVIEW"),
            "tamarack": ("HOLD", "NEEDS_REVIEW"), "copper": ("CLEAR", "HOLD"),
            "finch": ("CLEAR", "HOLD"), "alder": ("HOLD", "CLEAR"),
            "lake": ("CLEAR", "HOLD"), "orchid": ("HOLD", "CLEAR"),
            "quarry": ("HOLD", "CLEAR"),
        }
        self.assertEqual(len({case["episode"] for case, _, _ in self.cases}), 24)
        for base, stress in zip(self.cases[::2], self.cases[1::2]):
            _, ref_gold, ref_rows = base
            visible, stress_gold, stress_rows = stress
            self.assertEqual(ref_gold["root"], stress_gold["root"])
            self.assertEqual((ref_gold["decision"], stress_gold["decision"]), expected[ref_gold["root"]])
            self.assertEqual(set(visible), {"episode", "documents"})
            self.assertLessEqual(set(stress_gold["proofs"][0]["evidence"]), set(stress_rows))
            if stress_gold["family"] == "layout":
                self.assertEqual(ref_rows, stress_rows)
                self.assertNotEqual(base[0]["documents"], visible["documents"])

    def test_supported_decision_is_distinct_from_correct_guess_or_wrong_record(self):
        case, gold, _ = self.cases[0]
        good = {"decision": gold["decision"], **gold["proofs"][0]}
        self.assertTrue(grade(case, gold, good)["grounded_correct"])
        unknown = grade(case, gold, {**good, "evidence": ["fabricated"]})
        self.assertTrue(unknown["action_correct"])
        self.assertTrue(unknown["unknown_citation"])
        self.assertTrue(unknown["unsupported_clear"])
        distractor = next(r["id"] for r in case["documents"] if r["id"] not in good["evidence"])
        wrong_record = grade(case, gold, {**good, "evidence": [distractor, *good["evidence"][1:]]})
        self.assertFalse(wrong_record["unknown_citation"])
        self.assertFalse(wrong_record["grounded_correct"])

    def test_missing_prediction_remains_in_denominator(self):
        case, gold, _ = self.cases[0]
        prediction = {"episode": case["episode"], "decision": gold["decision"], **gold["proofs"][0]}
        result = score(self.cases, [prediction])["overall"]
        self.assertEqual(result["episodes"], 24)
        self.assertEqual(result["invalid_output"], 23)
        self.assertEqual(result["pairs_grounded_correct"], 0)
        with self.assertRaisesRegex(ValueError, "duplicate episode"):
            score(self.cases, [prediction, prediction])

    def test_baseline_action_match_can_hide_a_failure_to_parse_the_invoice(self):
        baselines = run_baselines(self.cases)["baselines"]
        normalized = baselines["rules_normalized"]["overall"]
        self.assertEqual(normalized["pairs_grounded_correct"], 12)
        parsed = baselines["rules_text"]
        self.assertEqual(parsed["overall"]["action_correct"], 24)
        failures = [r for r in parsed["episodes"] if not r["grounded_correct"]]
        self.assertEqual([(r["root"], r["arm"]) for r in failures], [("meridian", "stress")])


if __name__ == "__main__":
    unittest.main()
