"""Real judge control flow; compiler execution is an explicit test boundary."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from local import judge
from local.harness.identity import result_errors
from local.harness.runner import ExecResult, InfrastructureError


class AsanAdmissionTest(unittest.TestCase):
    def run_case(self, sanitizer, *, chunks=False):
        cases = [{'args': {'questions': [[10, 1]]}, 'expected': 10}] * (2 if chunks else 1)
        normal = [ExecResult('Accepted', runtime_available=True)] * (2 if chunks else 1)
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / '2140_C_1.txt'
            path.write_text('int mostPoints(void) { return 0; }')
            with patch.object(judge, 'render_output_driver', return_value='test driver'), \
                 patch.object(judge, 'chunk_indices', return_value=[[0], [1]] if chunks else [[0]]), \
                 patch.object(judge, 'ASAN_CONFIRM', True), \
                 patch.object(judge, 'run_submission', side_effect=normal + sanitizer) as execute:
                result = judge.judge_one(path, 'gen', 1000, 'docker', 5, cases_override=cases)
        return result, execute.call_count

    def test_success_records_completed_check(self):
        result, count = self.run_case([ExecResult('Accepted')])
        self.assertEqual(count, 2)
        self.assertEqual(result['_meta']['asan_status'], 'passed')
        self.assertEqual(result_errors(result), [])

    def test_infrastructure_failure_retries_then_blocks(self):
        result, count = self.run_case([InfrastructureError('offline')] * 2)
        self.assertEqual(count, 3)
        self.assertEqual(result['state'], 'INCOMPLETE')
        self.assertIn('execution:asan_incomplete', result_errors(result))

    def test_transient_infrastructure_failure_can_recover(self):
        result, _ = self.run_case([InfrastructureError('offline'), ExecResult('Accepted')])
        self.assertEqual(result_errors(result), [])
        self.assertEqual(len(result['_meta']['asan_attempts']), 2)

    def test_sanitizer_timeout_and_compile_failure_are_not_normal_ac(self):
        for status in ['Time Limit Exceeded', 'Compile Error', 'Wrong Answer', 'Runtime Error']:
            with self.subTest(status=status):
                result, _ = self.run_case([ExecResult(status)])
                self.assertEqual(result['state'], 'INCOMPLETE')
                self.assertTrue(result_errors(result))

    def test_confirmed_undefined_behavior_remains_completed_re(self):
        result, _ = self.run_case([ExecResult('Runtime Error', stderr='AddressSanitizer: bad read')])
        self.assertEqual(result['ac_status'], 'Runtime Error')
        self.assertEqual(result['_meta']['asan_status'], 'failed')
        self.assertEqual(result_errors(result), [])

    def test_host_verified_sanitizer_wrong_answer_is_completed_negative(self):
        from local.harness.output_protocol import PROTOCOL
        wrong = ExecResult('Wrong Answer', output_protocol=PROTOCOL, total_correct=0)
        result, _ = self.run_case([wrong])
        self.assertEqual(result['state'], 'SUCCESS')
        self.assertEqual(result['ac_status'], 'Wrong Answer')
        self.assertEqual(result['total_correct'], 0)
        self.assertEqual(result['_meta']['asan_status'], 'output_mismatch')
        self.assertNotIn('asan', result['_meta'])
        self.assertEqual(result_errors(result), [])
        result, _ = self.run_case([ExecResult('Accepted'), wrong], chunks=True)
        self.assertEqual(result['ac_status'], 'Wrong Answer')
        self.assertEqual(result['total_correct'], 1)
        self.assertEqual(result['_meta']['asan_failed_case'], 1)

    def test_later_chunk_failure_blocks_overall_ac(self):
        result, _ = self.run_case([ExecResult('Accepted'), InfrastructureError('offline'),
                                   InfrastructureError('offline')], chunks=True)
        self.assertEqual(result['state'], 'INCOMPLETE')
        self.assertTrue(result_errors(result))

    def test_current_identity_requires_evidence_even_if_metadata_is_missing(self):
        out = {'state': 'SUCCESS', 'ac_status': 'Accepted', 'total_testcases': 1, 'total_correct': 1}
        ident = {'slot': {'lang': 'cpp'}, 'config': {'asan_confirm': True}}
        self.assertIn('execution:asan_incomplete', result_errors(out, ident))
        out['_identity'] = ident
        self.assertIn('execution:asan_incomplete', result_errors(out))


if __name__ == '__main__':
    unittest.main()
