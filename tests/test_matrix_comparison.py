from copy import deepcopy
import unittest
from local.lab.metrics import analyze
from local.lab.comparison import compare
from local.lab.storage import LabError


def value(v):
    return {'kind': 'value', 'semantic_key': str(v), 'value': v}


class ComparisonTests(unittest.TestCase):
    def job(self, outcomes):
        candidates = [{'id': str(i), 'index': i+1, 'outcomes': o} for i, o in enumerate(outcomes)]
        return {'result': {'groups': [{'qid': 1014, 'candidates': candidates, 'metrics': analyze(candidates)}],
                           'inputs': [{'qid': 1014, 'probes': [{'args': {'values': [i, 1]}} for i in range(len(outcomes[0]))]}]}}

    def test_fractional_and_frozen_input(self):
        job = self.job([[value(1), value(2)], [value(1), value(3)]])
        result = compare(job, 0, 0, 1)
        self.assertEqual((result['similarity'], result['matches'], result['total']), (.5, 1, 2))
        self.assertEqual(result['rows'][1]['input'], job['result']['inputs'][0]['probes'][1])

    def test_failure_consensus_and_ce_isolation(self):
        exception = {'kind': 'exception', 'exception_type': 'ValueError'}
        for kind, expected in [('exception', 1), ('timeout', 0), ('compile_error', 0)]:
            o = exception if kind == 'exception' else {'kind': kind}
            job = self.job([[deepcopy(o)], [deepcopy(o)]])
            self.assertEqual(compare(job, 0, 0, 1)['similarity'], expected)
            self.assertEqual(compare(job, 0, 0, 0)['similarity'], 1)

    def test_historical_missing_input_and_bounds(self):
        job = self.job([[value(1)], [value(2)]])
        job['result'].pop('inputs')
        self.assertFalse(compare(job, 0, 0, 1)['inputs_available'])
        self.assertIsNone(compare(job, 0, 0, 1)['rows'][0]['input'])
        with self.assertRaises(LabError):
            compare(job, -1, 0, 1)
        with self.assertRaises(LabError):
            compare(job, 0, 9, 1)

    def test_mismatched_historical_rules_are_not_rewritten(self):
        job = self.job([[value(1)], [value(2)]])
        job['result']['groups'][0]['metrics']['matrix'][0][1] = .5
        with self.assertRaises(LabError):
            compare(job, 0, 0, 1)
