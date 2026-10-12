"""Reference values are typed proposals, never accepted correctness evidence."""
import json
import unittest
from local.harness.output_protocol import OutputCollector, PREFIX
from local.harness.runner import ExecResult, _check_outputs


def record(case, value, op=0):
    return PREFIX + json.dumps({'case': case, 'op': op, 'value': value})


class CollectionTest(unittest.TestCase):
    def test_complete_plain_output_is_collected_not_accepted(self):
        collector = OutputCollector(2140, [{'args': {'questions': [[10, 1]]}}])
        result = _check_outputs(ExecResult('Runtime Error', stdout=record(0, 10)), collector)
        self.assertEqual(result.status, 'Collected')
        self.assertEqual(collector.outputs, [10])

    def test_design_collects_every_operation_including_null(self):
        cases = [{'ops': ['SnapshotArray', 'snap'], 'args': [[3], []]}]
        collector = OutputCollector(1146, cases)
        collector.feed(record(0, None, 0))
        self.assertEqual(collector.finish(0).status, 'Runtime Error')
        collector.feed(record(0, 0, 1))
        self.assertEqual(collector.finish(0).status, 'Collected')
        self.assertEqual(collector.outputs, [[None, 0]])

    def test_invalid_type_and_premature_exit_do_not_complete(self):
        for value, rc in [(True, 0), (10, 42)]:
            collector = OutputCollector(2140, [{'args': {}}])
            collector.feed(record(0, value))
            self.assertNotEqual(collector.finish(rc).status, 'Collected')


if __name__ == '__main__':
    unittest.main()
