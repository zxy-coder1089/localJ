"""Counterexample collection: the observed value must be real or explicitly absent."""
import unittest

from local.lab import counterexample


CASES = [{'args': {'x': i}, 'expected': i} for i in range(3)]


def run_returning(outputs=None, status='Wrong Answer', error=None):
    def run(cases, collect=False):
        if error is not None:
            raise error
        assert collect is True, 'the counterexample must be collected, not just counted'
        return {'ac_status': status, 'outputs': outputs}
    return run


class DescribeTest(unittest.TestCase):
    def test_accepted_produces_nothing(self):
        self.assertIsNone(counterexample.describe(
            run_returning(), CASES, {'ac_status': 'Accepted', 'total_correct': 3}))

    def test_wrong_answer_keeps_the_real_actual_value(self):
        record = counterexample.describe(run_returning(outputs=[99]),
                                         CASES, {'ac_status': 'Wrong Answer', 'total_correct': 1})
        self.assertEqual(record['case'], 2)
        self.assertEqual(record['args'], {'x': 1})
        self.assertEqual(record['expected'], 1)
        self.assertEqual(record['actual'], 99)
        self.assertEqual(record['actual_source'], 'collected')

    def test_no_output_is_reported_as_not_collected(self):
        # A crash or timeout yields no value; the record must not invent one.
        record = counterexample.describe(run_returning(outputs=[], status='Runtime Error'),
                                         CASES, {'ac_status': 'Runtime Error', 'total_correct': 0})
        self.assertIsNone(record['actual'])
        self.assertEqual(record['actual_source'], 'not_collected')

    def test_collection_failure_is_recorded(self):
        record = counterexample.describe(run_returning(error=RuntimeError('sandbox down')),
                                         CASES, {'ac_status': 'Wrong Answer', 'total_correct': 0})
        self.assertIsNone(record['actual'])
        self.assertEqual(record['actual_source'], 'collection_failed')
        self.assertIn('sandbox down', record['actual_error'])

    def test_out_of_range_index_is_ignored(self):
        self.assertIsNone(counterexample.describe(
            run_returning(outputs=[1]), CASES, {'ac_status': 'Wrong Answer', 'total_correct': 9}))


if __name__ == '__main__':
    unittest.main()
