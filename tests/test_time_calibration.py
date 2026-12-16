import unittest

from local.tools.time_calibration import control_case, aggregate, selected_tasks, comparison_profiles


class CalibrationTests(unittest.TestCase):
    def test_independent_small_control_answers(self):
        self.assertEqual(control_case(1014, 4)['expected'], 656)
        self.assertEqual(control_case(1673, 4), {'args': {'nums': [4, 3, 2, 1], 'k': 2}, 'expected': [2, 1]})
        self.assertEqual(control_case(1957, 8), {'args': {'s': 'aaabbbaa'}, 'expected': 'aabbaa'})
        self.assertEqual(control_case(2009, 5)['expected'], 2)
        for qid in (1014, 1673, 1957, 2009):
            with self.assertRaises(ValueError): control_case(qid, 500001)

    def test_holdout_is_never_selected_for_targeted_measurement(self):
        plan = {'tasks': [{'branch': branch, 'slot': {'qid': 1014, 'eval_split': split}}
                          for branch, split in [('performance', 'dev'), ('performance', 'holdout'), ('wa', 'dev')]]}
        self.assertEqual(len(selected_tasks(plan, {1014})), 1)
        self.assertEqual(selected_tasks(plan, {1957}), [])

    def test_missing_or_unstable_timing_is_not_filled_with_zero(self):
        base = {'qid': 1, 'language': 'python3', 'role': 'candidate', 'model': 'm', 'size': 10}
        rows = [{**base, 'runtime_ms': None, 'wall_clock_ms': 100, 'status': 'Time Limit Exceeded'},
                {**base, 'runtime_ms': 3, 'wall_clock_ms': 90, 'status': 'Accepted'}]
        summary = aggregate(rows)[0]
        self.assertIsNone(summary['median_runtime_ms'])
        self.assertFalse(summary['stable_status'])
        self.assertEqual(summary['median_wall_ms'], 95)

    def test_cost_ratio_requires_positive_observed_reference_runtime(self):
        base = {'qid': 1, 'language': 'python3', 'model': 'm', 'size': 10, 'statuses': ['Accepted']}
        rows = [{**base, 'role': 'reference', 'median_runtime_ms': 0},
                {**base, 'role': 'candidate', 'median_runtime_ms': 100}]
        self.assertIsNone(comparison_profiles(rows)[0]['runtime_ratio_to_reference'])
        rows[0]['median_runtime_ms'] = 2
        self.assertEqual(comparison_profiles(rows)[0]['runtime_ratio_to_reference'], 50)


if __name__ == '__main__':
    unittest.main()
