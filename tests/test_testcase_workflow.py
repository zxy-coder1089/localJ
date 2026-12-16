"""Input generation cannot publish guesses, malformed responses, stale or failed evidence."""
from copy import deepcopy
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from local.gen_testcases.extract_examples import extract_from_prompt
from local.lab import input_contracts as contracts, testcase_workflow as flow
from local.lab.behavior import partition_cases, sha
from local.lab.storage import LabError


def proposals(start=2, stop=10):
    return [{'args': {'s': '(' * n + ')' * n}} if side == 0 else {'args': {'s': '(' * n + ']'}}
            for n in range(start, stop) for side in (0, 1)]


def response(cases, finish='stop'):
    return {'code': json.dumps({'cases': cases}), 'finish_reason': finish}


def accepted(path, task, maximum, backend, **kwargs):
    n = len(kwargs['cases_override'])
    return {'state': 'SUCCESS', 'ac_status': 'Accepted', 'total_testcases': n, 'total_correct': n, '_meta': {}}


class ContractTests(unittest.TestCase):
    def test_independent_answers_reproduce_all_public_examples(self):
        for qid in contracts.QIDS:
            contracts.require(qid)
            for case in extract_from_prompt(contracts.description(qid)):
                with self.subTest(qid=qid, args=case['args']):
                    self.assertEqual(sha(contracts.answer(qid, case['args'])), sha(case['expected']))

    def test_reviewed_types_semantics_and_real_int32_bounds(self):
        self.assertFalse(contracts.valid(7, {'x': True}))
        self.assertTrue(contracts.valid(7, {'x': -2147483648}))
        self.assertFalse(contracts.valid(7, {'x': 2147483648}))
        self.assertEqual(contracts.answer(7, {'x': -2147483648}), 0)
        self.assertTrue(contracts.valid(3, {'s': ' a! '}))
        self.assertEqual(contracts.answer(3, {'s': ' a! '}), 3)
        self.assertFalse(contracts.valid(20, {'s': '()a'}))
        self.assertTrue(contracts.valid(33, {'nums': [3, 5, 1], 'target': 1}))
        self.assertFalse(contracts.valid(33, {'nums': [2, 1, 3], 'target': 1}))
        with self.assertRaises(ValueError):
            contracts.require(999)

    def test_manual_contract_prevents_false_constraint_rejection(self):
        cases = [{'args': {'x': x}, 'expected': contracts.answer(7, {'x': x})}
                 for x in (-2147483648, 2147483647, 1534236469, 0)]
        probes, validation, meta = partition_cases(7, cases, 2, return_metadata=True)
        self.assertEqual(meta['rejected_input_count'], 0)
        self.assertEqual(len(probes)+len(validation), 4)


class ProposalTests(unittest.TestCase):
    def test_model_expected_and_public_duplicates_are_rejected(self):
        raw = json.dumps({'cases': [{'args': {'s': '(())'}, 'expected': True}, {'args': {'s': '()'}},
                                   {'args': {'s': 'abc'}}, {'args': {'s': '((]'}}]})
        kept, rejected = flow.parse_proposals(raw, 20, [sha({'s': '()'})])
        self.assertEqual(kept[0]['expected'], False)
        self.assertEqual(len(kept), 1)
        self.assertEqual(len(rejected), 3)

    def test_duplicate_keys_nonfinite_and_executable_recipes_rejected(self):
        for text in ('{"cases":[],"cases":[]}', '{"cases":NaN}'):
            with self.assertRaises(ValueError):
                flow.parse_proposals(text, 20)
        for value in ({'$exec': 'print(1)'}, {'$text': ['x', 10**12]}, {'$range': [0, 10**12]}, {'$repeat': [1, -1]}):
            with self.assertRaises(ValueError):
                flow.expand(value)

    def test_compact_scale_inputs_are_checked_and_labelled_without_model_answers(self):
        raw = json.dumps({'cases': [{'args': {'s': {'$text': ['()', 5000]}}}]})
        cases, rejected = flow.parse_proposals(raw, 20)
        self.assertFalse(rejected)
        self.assertEqual(len(cases[0]['args']['s']), 10000)
        self.assertIs(cases[0]['expected'], True)


class AdmissionTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.directory = Path(self.tmp.name)
        self.profile = {'id': 'fixture', 'name': 'fixture', 'model_name': 'fixture', 'api_url': 'http://localhost:1/v1'}

    def tearDown(self):
        self.tmp.cleanup()

    def build(self):
        return flow.build(20, self.profile, 12, ['python3', 'cpp'], 'sha256:fixture', data_dir=self.directory)

    def test_admission_requires_both_full_reference_gates_and_fresh_bindings(self):
        with patch.object(flow, 'generate', return_value=response(proposals())) as generator, patch.object(flow, 'judge_one', side_effect=accepted):
            row = self.build()
            self.assertEqual(generator.call_count, 1)
            self.assertTrue((self.directory/'20.json').exists())
            self.assertFalse(row['llm_provided_expected'])
            self.assertEqual(row['leetcode_alignment'], 'not_measured')
            self.assertEqual(self.build()['cases_sha256'], row['cases_sha256'])
            self.assertEqual(generator.call_count, 1)
        self.assertTrue(flow.read_bundle(20, data_dir=self.directory, image='sha256:fixture'))
        self.assertIsNone(flow.read_bundle(20, data_dir=self.directory, image='sha256:changed'))
        with patch.object(contracts, 'fingerprint', return_value='changed'):
            self.assertIsNone(flow.read_bundle(20, data_dir=self.directory))

    def test_wrong_or_incomplete_reference_never_publishes(self):
        for mode in ('wrong', 'incomplete'):
            def gate(*args, **kwargs):
                result = accepted(*args, **kwargs)
                if 'C++' in str(args[0]):
                    if mode == 'wrong':
                        result['ac_status'] = 'Wrong Answer'
                    else:
                        result['total_testcases'] -= 1
                return result
            with patch.object(flow, 'generate', return_value=response(proposals())), patch.object(flow, 'judge_one', side_effect=gate):
                with self.assertRaises(ValueError):
                    self.build()
                self.assertFalse((self.directory/'20.json').exists())

    def test_truncation_and_cancel_leave_no_published_corpus(self):
        with patch.object(flow, 'generate', return_value=response(proposals(), 'length')):
            with self.assertRaises(ValueError):
                self.build()
        self.assertFalse((self.directory/'20.json').exists())
        with self.assertRaisesRegex(RuntimeError, 'cancelled'):
            flow.build(20, self.profile, 12, ['python3', 'cpp'], 'sha256:fixture', data_dir=self.directory,
                       check_cancel=lambda: (_ for _ in ()).throw(RuntimeError('cancelled')))
        self.assertFalse((self.directory/'20.lock').exists())

    def test_partial_validated_proposals_resume_but_are_not_used_for_judging(self):
        with patch.object(flow, 'generate', side_effect=[response(proposals(2, 6)), {'code': '{}', 'finish_reason': 'stop'}]):
            with self.assertRaises(ValueError):
                self.build()
        self.assertTrue((self.directory/'pending/20.json').exists())
        self.assertIsNone(flow.read_bundle(20, data_dir=self.directory))
        with patch.object(flow, 'generate', return_value=response(proposals(6, 8))) as generator, patch.object(flow, 'judge_one', side_effect=accepted):
            self.assertEqual(len(self.build()['generated_cases']), 12)
            self.assertEqual(generator.call_count, 1)

    def test_growth_resumes_pending_inputs_without_discarding_the_previous_valid_corpus(self):
        with patch.object(flow, 'generate', return_value=response(proposals())), patch.object(flow, 'judge_one', side_effect=accepted):
            self.build()
        def grow():
            return flow.build(20,self.profile,20,['python3','cpp'],'sha256:fixture',data_dir=self.directory)
        with patch.object(flow,'generate',side_effect=[response(proposals(8,10)), {'code':'{}','finish_reason':'stop'}]):
            with self.assertRaises(ValueError):
                grow()
        self.assertEqual(len(flow.read_bundle(20,data_dir=self.directory)['generated_cases']),12)
        with patch.object(flow,'generate',return_value=response(proposals(10,12))) as generator, patch.object(flow,'judge_one',side_effect=accepted):
            self.assertEqual(len(grow()['generated_cases']),20)
            self.assertEqual(generator.call_count,1)


if __name__ == '__main__':
    unittest.main()
