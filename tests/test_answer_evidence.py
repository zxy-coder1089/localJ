"""Answer evidence: one shared answer, per-language reference gates."""
import unittest

from local.lab import answer_evidence as ae
from local.lab.behavior import sha


CASES = [{'args': {'x': i}, 'expected': i} for i in range(3)]


def verdict(status='Accepted', correct=3, total=3, dropped=0, error=''):
    return {'state': 'SUCCESS' if status == 'Accepted' else 'FAILED', 'ac_status': status,
            'total_correct': correct, 'total_testcases': total,
            '_meta': {'dropped_unrepresentable': dropped, 'error': error}}


def evidence():
    return ae.block(CASES, evidence_level='executed_oracle_agreement',
                    source='official_examples+independent_oracle', reference_languages=['python3'])


class BlockTest(unittest.TestCase):
    def test_binds_the_shared_answer(self):
        block = evidence()
        self.assertEqual(block['cases_sha256'], sha(CASES))
        self.assertEqual(block['case_count'], 3)
        self.assertEqual(block['reference_languages'], ['python3'])
        self.assertIn('oracle_agreement_can_share_errors', block['limitations'])

    def test_extra_limitations_are_kept_without_duplicates(self):
        block = ae.block(CASES, evidence_level='x', source='y',
                         limitations=['finite_tests_not_proof', 'model_proposed_constraints_not_manual_review'])
        self.assertEqual(block['limitations'].count('finite_tests_not_proof'), 1)
        self.assertIn('model_proposed_constraints_not_manual_review', block['limitations'])


class GateTest(unittest.TestCase):
    def test_passing_gate_joins_the_reference_languages(self):
        block = evidence()
        ae.record_language(block, 'java', verdict(), reference_sha256='r', interface='leetcode_method')
        self.assertTrue(ae.passes(block, 'java'))
        self.assertEqual(block['reference_languages'], ['java', 'python3'])

    def test_failing_gate_is_recorded_and_not_usable(self):
        block = evidence()
        ae.record_language(block, 'cpp', verdict('Compile Error', 0, 3), reference_sha256='r',
                           interface='leetcode_method')
        self.assertFalse(ae.passes(block, 'cpp'))
        self.assertIn('Compile Error', ae.problems(block, 'cpp')[0])

    def test_partial_pass_is_not_usable(self):
        block = evidence()
        ae.record_language(block, 'rust', verdict('Wrong Answer', 2, 3), reference_sha256='r',
                           interface='leetcode_method')
        self.assertFalse(ae.passes(block, 'rust'))
        self.assertIn('2/3', ae.problems(block, 'rust')[0])

    def test_unrepresentable_cases_block_acceptance(self):
        block = evidence()
        ae.record_language(block, 'csharp', verdict(dropped=1), reference_sha256='r',
                           interface='leetcode_method')
        self.assertFalse(ae.passes(block, 'csharp'))
        self.assertIn('无法表示', ae.problems(block, 'csharp')[0])

    def test_language_without_gate_is_not_usable(self):
        block = evidence()
        self.assertFalse(ae.passes(block, 'golang'))
        self.assertIn('没有参考执行记录', ae.problems(block, 'golang')[0])

    def test_cases_mismatch_is_detected(self):
        block = evidence()
        ae.record_language(block, 'java', verdict(), reference_sha256='r', interface='leetcode_method')
        self.assertTrue(ae.usable(block, 'java', CASES))
        self.assertFalse(ae.usable(block, 'java', CASES + [{'args': {}, 'expected': 0}]))
        self.assertIn('cases_sha256', ae.problems(block, 'java', CASES + [{'args': {}, 'expected': 0}])[0])


class SummaryTest(unittest.TestCase):
    def test_summary_separates_the_three_states(self):
        block = evidence()
        ae.record_language(block, 'java', verdict(), reference_sha256='r', interface='leetcode_method')
        ae.record_language(block, 'cpp', verdict('Compile Error', 0, 3), reference_sha256='r',
                           interface='leetcode_method')
        summary = ae.summary(block)
        # python3 was declared in the block but never gated here, so it is not
        # passing: a language without a reference run is not evidence.
        self.assertEqual(summary['passing_languages'], ['java'])
        self.assertEqual(summary['failing_languages'], ['cpp'])
        self.assertIn('rust', summary['no_reference_languages'])
        self.assertIn('python3', summary['no_reference_languages'])
        self.assertNotIn('java', summary['no_reference_languages'])


if __name__ == '__main__':
    unittest.main()
