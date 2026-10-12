"""Host completion checks; no compiler or Docker required."""
import unittest
from local.harness.output_protocol import OutputVerifier, PREFIX, PROTOCOL
from local.harness.runner import ExecResult, _check_outputs


class OutputIntegrationTest(unittest.TestCase):
    def check(self, rc, stdout='', status='Runtime Error'):
        verifier = OutputVerifier(2140, [{'args': {}, 'expected': 10}])
        return _check_outputs(ExecResult(status, exit_code=rc, stdout=stdout), verifier)

    def test_magic_exit_never_accepted_even_with_correct_record(self):
        record = PREFIX + '{"case":0,"op":0,"value":10}'
        for stdout in ('', 'OK', record):
            self.assertEqual(self.check(42, stdout).status, 'Runtime Error')

    def test_zero_exit_requires_all_records(self):
        self.assertEqual(self.check(0).status, 'Runtime Error')
        result = self.check(0, PREFIX + '{"case":0,"op":0,"value":10}')
        self.assertEqual(result.status, 'Accepted')
        self.assertEqual(result.total_correct, 1)
        self.assertEqual(result.output_protocol, PROTOCOL)

    def test_wrong_record_precedes_later_timeout(self):
        result = self.check(124, PREFIX + '{"case":0,"op":0,"value":9}', 'Time Limit Exceeded')
        self.assertEqual(result.status, 'Wrong Answer')
        self.assertEqual(result.failed_case, 0)

    def test_compile_error_does_not_consume_output_as_return_values(self):
        result = self.check(90, PREFIX + '{"case":0,"op":0,"value":10}', 'Compile Error')
        self.assertEqual(result.status, 'Compile Error')
        self.assertEqual(result.total_correct, 0)


if __name__ == '__main__':
    unittest.main()
