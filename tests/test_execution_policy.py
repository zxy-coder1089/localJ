"""Execution policy: replay only through the entry that produced the verdict."""
import unittest

from local.lab import execution_plan as ep
from local.lab.execution_plan import Blocked


def group(executor=None, interface='leetcode_method', native=None):
    row = {'qid': 1, 'language': 'python3', 'interface': interface}
    if executor is not None:
        row['executor'] = {'entry': executor, 'version': 'x'}
    if native is not None:
        row['native_adapter'] = native
    return row


class ExecutorPolicyTest(unittest.TestCase):
    def test_audited_entry_is_replayed_through_itself(self):
        plan, path = ep.resolve(group('audited_judging'))
        self.assertEqual(path, ep.AUDITED)
        self.assertIsNone(plan)

    def test_combined_entry_resolves_to_its_own_replay(self):
        # The live pipeline always produces the combined verdict (no problem carries
        # an audited profile), so this path has to be replayable, not refused.
        plan, path = ep.resolve(group('combined_validation_probes'))
        self.assertEqual(path, ep.COMBINED)
        self.assertIsNone(plan)

    def test_unknown_entry_is_refused(self):
        with self.assertRaises(Blocked) as caught:
            ep.resolve(group('some_new_judge'))
        self.assertEqual(caught.exception.code, 'unknown_executor')

    def test_legacy_group_without_executor_still_resolves_by_interface(self):
        # Older jobs predate the executor record; they keep the interface-based path.
        plan, path = ep.resolve(group(None, interface='portable-json-functions-v1'))
        self.assertEqual(path, ep.PORTABLE)


if __name__ == '__main__':
    unittest.main()
