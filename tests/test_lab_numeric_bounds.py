"""A real lower signed bound is not an overflow; arbitrary overflows remain blocked."""
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from local.lab import judging


class NumericBoundsTests(unittest.TestCase):
    def baseline(self):
        return {'state':'SUCCESS','ac_status':'Accepted','total_testcases':0,'total_correct':0,
                '_meta':{'qid':7,'lang':'python3','dropped_unrepresentable':1,'asan_required':False}}

    def test_complete_host_checked_replay_includes_int32_min(self):
        from local.common import REFERENCE_DIR
        path = REFERENCE_DIR/'7/7_Python3_ans1.txt'
        outcome = SimpleNamespace(status='Accepted',total_correct=1,runtime_available=False,memory_available=False,
                                  log='',supervisor_protocol='fixture',wall_ms=1,timing_source='unavailable')
        with patch.object(judging.legacy,'judge_one',return_value=self.baseline()), patch.object(judging,'run_submission',return_value=outcome) as run:
            result = judging.judge_one(path,'gen',1,'docker',cases_override=[{'args':{'x':-2147483648},'expected':0}])
        self.assertEqual(result['total_testcases'],1)
        self.assertEqual(result['_meta']['dropped_unrepresentable'],0)
        self.assertEqual(len(run.call_args.kwargs['output_verifier'].cases),1)
        self.assertEqual(result['_meta']['numeric_recheck']['legacy_dropped'],1)

    def test_true_overflow_never_bypasses_the_filter(self):
        with patch.object(judging.legacy,'judge_one',return_value=self.baseline()), patch.object(judging,'run_submission') as run:
            result = judging.judge_one(Path('not-read.txt'),'gen',1,'docker',cases_override=[{'args':{'x':-2147483649},'expected':0}])
        run.assert_not_called()
        self.assertEqual(result['_meta']['dropped_unrepresentable'],1)


if __name__ == '__main__':
    unittest.main()
