"""Regression checks for independent perturbations and fallback linkage."""

import unittest

from invoice_evidence_eval import evidence_available
from invoice_shift_cases import ARMS, episodes
from invoice_shift_eval import matches, offline, view


class InvoiceShiftTest(unittest.TestCase):
    def setUp(self):
        self.cases = list(episodes())

    def test_each_arm_changes_only_its_intended_input(self):
        self.assertEqual(len({case['episode'] for case, _, _ in self.cases}), 36)
        for reference, missing, paraphrase in zip(self.cases[::3], self.cases[1::3], self.cases[2::3], strict=True):
            self.assertEqual(tuple(item[1]['arm'] for item in (reference, missing, paraphrase)), ARMS)
            left, absent, revised = (item[0] for item in (reference, missing, paraphrase))
            for variant in (absent, revised):
                self.assertEqual(left['question'], variant['question'])
                self.assertEqual(left['archive'], variant['archive'])
            self.assertEqual(left['start'][0], absent['start'][0])
            self.assertEqual(left['start'][1], revised['start'][1])
            self.assertNotIn('stream ST-', absent['start'][1]['text'])
            self.assertNotEqual(left['start'][0]['text'], revised['start'][0]['text'])
            for variant in (missing, paraphrase):
                self.assertEqual(reference[1]['decision'], variant[1]['decision'])
                self.assertEqual(reference[1]['proofs'], variant[1]['proofs'])

    def test_fallback_finds_decisive_record_without_an_exact_link(self):
        for case, gold, _ in self.cases:
            if gold['arm'] != 'missing_id':
                continue
            self.assertFalse(evidence_available(view(case, 'exact'), gold))
            self.assertTrue(evidence_available(view(case, 'composite'), gold))
            index = case['start'][1]['text'].splitlines()[1:]
            self.assertTrue(all(len(matches(case, line, fallback=True)) == 2 for line in index))

    def test_literal_rule_abstains_on_paraphrase_while_reference_stays_constant(self):
        report = offline(self.cases)['rules']
        self.assertEqual(report['literal_policy']['by_arm']['paraphrase']['invalid_output'], 12)
        self.assertEqual(report['known_policy_reference']['all_three_grounded'], 12)


if __name__ == '__main__':
    unittest.main()
