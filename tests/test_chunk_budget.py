"""Execution-budget semantics with controlled compiler/execution observations."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from local import judge
from local.harness.runner import ExecResult


class ChunkBudgetTest(unittest.TestCase):
    def run_chunks(self, results, n=2):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / '2140_Python3_1.txt'
            path.write_text('class Solution: pass')
            cases = [{'args': {'questions': [[10, 1]]}, 'expected': 10}] * n
            with patch.object(judge, 'render_output_driver', return_value='driver'), \
                 patch.object(judge, 'chunk_indices', return_value=[[i] for i in range(n)]), \
                 patch.object(judge, 'run_submission', side_effect=results) as run:
                out = judge.judge_one(path, 'gen', 1000, 'docker', 5, cases_override=cases)
        return out, run

    @staticmethod
    def observed(ms, wall=100000):
        return ExecResult('Accepted', runtime_ms=ms, runtime_available=True,
                          memory_mb=2, memory_available=True, wall_ms=wall)

    def test_compile_and_container_wall_time_does_not_spend_execution_budget(self):
        out, run = self.run_chunks([self.observed(1000), self.observed(2000)])
        self.assertEqual([call.kwargs['run_timeout_s'] for call in run.call_args_list], [5, 4])
        self.assertEqual(out['ac_status'], 'Accepted')
        self.assertEqual(out['_meta']['timing']['runtime_ms'], 3000)
        self.assertEqual(out['_meta']['timing']['wall_ms'], 200000)

    def test_exhausted_budget_stops_before_next_compile(self):
        out, run = self.run_chunks([self.observed(5000)], n=3)
        self.assertEqual(run.call_count, 1)
        self.assertEqual(out['ac_status'], 'Time Limit Exceeded')
        self.assertEqual(out['total_correct'], 1)

    def test_fractional_remaining_budget_has_no_one_second_floor(self):
        out, run = self.run_chunks([self.observed(4600), self.observed(200)])
        self.assertAlmostEqual(run.call_args_list[1].kwargs['run_timeout_s'], .4)
        self.assertEqual(out['ac_status'], 'Accepted')

    def test_measured_overrun_cannot_finish_accepted(self):
        out, _ = self.run_chunks([self.observed(4600), self.observed(500)])
        self.assertEqual(out['ac_status'], 'Time Limit Exceeded')

    def test_missing_runtime_blocks_budget_proof_and_is_not_zero(self):
        out, run = self.run_chunks([ExecResult('Accepted')])
        self.assertEqual(run.call_count, 1)
        self.assertEqual(out['state'], 'INCOMPLETE')
        self.assertIsNone(out['_meta']['timing']['runtime_ms'])
        self.assertEqual(out['runtime'], '')

    def test_observed_zero_is_valid_and_unknown_memory_stays_null(self):
        zero = ExecResult('Accepted', runtime_ms=0, runtime_available=True)
        out, _ = self.run_chunks([zero, zero])
        self.assertEqual(out['state'], 'SUCCESS')
        self.assertEqual(out['_meta']['timing']['runtime_ms'], 0)
        self.assertIsNone(out['_meta']['timing']['memory_mb'])
        self.assertEqual(out['memory'], '')


if __name__ == '__main__':
    unittest.main()
