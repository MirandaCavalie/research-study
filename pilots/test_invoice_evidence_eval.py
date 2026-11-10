"""Check that policy, retrieval, and proof changes can be distinguished."""

import unittest

from invoice_evidence_cases import episodes
from invoice_evidence_eval import docs_for, evidence_available, offline, summarize, view_cases


class InvoiceEvidenceTest(unittest.TestCase):
    def setUp(self):
        self.cases = list(episodes())

    def test_each_policy_pair_holds_documents_fixed_and_changes_decisive_source(self):
        self.assertEqual(len({case['episode'] for case, _, _ in self.cases}), 24)
        for (first, left, _), (second, right, _) in zip(self.cases[::2], self.cases[1::2], strict=True):
            self.assertEqual(left['root'], right['root'])
            self.assertEqual(first['archive'], second['archive'])
            self.assertEqual(first['question'], second['question'])
            self.assertEqual(first['start'][1], second['start'][1])
            self.assertNotEqual(first['start'][0]['text'], second['start'][0]['text'])
            self.assertNotEqual(left['decision'], right['decision'])
            self.assertNotEqual(left['proofs'][0]['evidence'][-1], right['proofs'][0]['evidence'][-1])
            self.assertEqual(docs_for(first, 'linked')[2:], docs_for(second, 'linked')[2:])

    def test_missing_source_cannot_get_grounded_credit_even_with_the_right_action(self):
        case, gold, _ = next(row for row in view_cases(self.cases, 'lexical') if not evidence_available(*row[:2]))
        prediction = {'episode': case['episode'], 'decision': gold['decision'], **gold['proofs'][0]}
        report = summarize([row for row in self.cases if row[0]['episode'] == case['episode']], 'lexical', [prediction])
        self.assertEqual(report['overall']['unavailable_but_action_correct'], 1)
        self.assertEqual(report['overall']['grounded_correct'], 0)
        self.assertEqual(report['overall']['unknown_citation'], 1)

    def test_ignoring_policy_can_never_get_a_whole_pair_right(self):
        baselines = offline(self.cases)
        self.assertEqual(baselines['policy_blind_archive']['overall']['pairs_action_correct'], 0)
        self.assertEqual(baselines['compiled_rules_linked']['overall']['pairs_grounded_correct'], 12)


if __name__ == '__main__':
    unittest.main()
