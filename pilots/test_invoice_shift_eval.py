"""Regression checks for independent perturbations and fallback linkage."""

from http.client import RemoteDisconnected
import json
import unittest
from unittest.mock import patch

from invoice_evidence_eval import evidence_available, request_prediction
from invoice_shift_cases import ARMS, episodes
from invoice_shift_eval import MODELS, formatted_prompt, matches, offline, paired_contexts, view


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

    def test_attributes_context_removes_only_records_and_retains_the_same_four_per_root(self):
        retained = {}
        for case, gold, _ in self.cases:
            bundle = view(case, 'attributes')
            self.assertEqual(len(bundle['documents']), 6)
            self.assertTrue(evidence_available(bundle, gold))
            ids = {doc['id'] for doc in bundle['documents'][2:]}
            self.assertEqual(retained.setdefault(gold['root'], ids), ids)
            self.assertEqual(bundle['documents'][2:], [doc for doc in case['archive'] if doc['id'] in ids])
            instructions, question, policy, index, *records = formatted_prompt(case).split('\n\n')
            retained_records = [record for record in records if record[1:].split(']', 1)[0] in ids]
            self.assertEqual(formatted_prompt(case, 'attributes').split('\n\n'),
                             [instructions, question, policy, index, *retained_records])

    def test_paired_comparison_counts_corrections_and_excludes_unavailable_slots(self):
        case, gold, _ = self.cases[0]
        model = next(iter(MODELS))
        row = {'episode': case['episode'], 'model': model, 'status': 'scored'}
        correct = {'decision': gold['decision'], **gold['proofs'][0]}
        before = [{**row, 'prediction': {**correct, 'decision': 'CLEAR'}}]
        after = [{**row, 'prediction': correct}]
        counts = paired_contexts(self.cases, before, after)[model]['reference']
        self.assertEqual(counts['completed_pairs'], 1)
        self.assertEqual(counts['action_correct'], {'fixed': 1, 'lost': 0})
        self.assertEqual(counts['grounded_correct'], {'fixed': 1, 'lost': 0})
        self.assertEqual(counts['false_clear'], {'fixed': 1, 'lost': 0})

    def test_disconnected_response_is_a_retryable_status(self):
        with patch('invoice_evidence_eval.build_opener') as opener:
            opener.return_value.open.side_effect = RemoteDisconnected()
            result = request_prediction('test-key', 'test-model', ('test-route', 'test-provider'), {'episode': 'demo'}, 'prompt')
        self.assertEqual(result['status'], 'transport_error')
        self.assertNotIn('test-key', str(result))

    def test_request_constrains_only_evidence_items_and_leaves_default_schema_intact(self):
        case, _, _ = self.cases[0]
        ids = [doc['id'] for doc in view(case, 'attributes')['documents']]
        with patch('invoice_evidence_eval.build_opener') as opener:
            send = opener.return_value.open
            send.side_effect = RemoteDisconnected()
            request_prediction('test-key', 'model', ('route', 'provider'), {}, 'prompt', citation_ids=ids)
            constrained = json.loads(send.call_args.args[0].data)
            request_prediction('test-key', 'model', ('route', 'provider'), {}, 'prompt')
            unrestricted = json.loads(send.call_args.args[0].data)
        items = constrained['response_format']['json_schema']['schema']['properties']['evidence']['items']
        self.assertEqual(items.pop('enum'), ids)
        self.assertEqual(len(ids), 6)
        self.assertEqual(constrained, unrestricted)


if __name__ == '__main__':
    unittest.main()
