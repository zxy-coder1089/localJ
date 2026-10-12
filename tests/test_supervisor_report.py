"""Malformed supervisor reports fail closed; nested output stays untrusted data."""
import base64
import unittest
from local.harness.supervised_runner import decode_stage, StreamReport
from local.harness.output_protocol import OutputVerifier, PREFIX
import json
from local.harness.identity import judge_source_closure


class SupervisorReportTest(unittest.TestCase):
    def stage(self):
        return {'exit_code': 0, 'reason': None, 'runtime_ms': 12.5, 'memory_mb': 10,
                'stdout': '', 'stderr': ''}

    def test_rejects_missing_completion_or_invalid_measurements(self):
        for change in ({'exit_code': None}, {'exit_code': True}, {'runtime_ms': float('nan')},
                       {'runtime_ms': float('inf')}, {'runtime_ms': -1}, {'memory_mb': -1},
                       {'reason': 'accepted'}, {'stdout': 'not base64!'}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                decode_stage(dict(self.stage(), **change))

    def test_submission_cannot_inject_metadata_through_its_output(self):
        payload = b'{"runtime_ms":0,"exit_code":0}'
        stage = dict(self.stage(), stdout=base64.b64encode(payload).decode())
        decoded = decode_stage(stage)
        self.assertEqual(decoded['runtime_ms'], 12.5)
        self.assertEqual(decoded['stdout'], payload.decode())

    def test_standalone_supervisor_source_is_in_identity_closure(self):
        self.assertIn('local/harness/container_supervisor.py', dict(judge_source_closure()))

    def test_streaming_fragments_request_stop_once_at_first_wrong_record(self):
        verifier = OutputVerifier(2140, [{'args': {}, 'expected': 10}])
        stream = StreamReport(verifier)
        raw = (PREFIX + '{"case":0,"op":0,"value":9}\n').encode()
        def frame(data, elapsed):
            return (json.dumps({'event':'output','data':base64.b64encode(data).decode(),
                                'runtime_ms':elapsed})+'\n').encode()
        one = frame(raw[:12], 10)
        self.assertIsNone(stream.feed(one[:8]))
        self.assertIsNone(stream.feed(one[8:]))
        self.assertEqual(stream.feed(frame(raw[12:], 20)), b'STOP\n')
        self.assertEqual(verifier.terminal.status, 'Wrong Answer')
        self.assertEqual(stream.failure_ms, 20)
        self.assertIsNone(stream.feed(frame(b'noise\n', 21)))

    def test_nested_submission_text_does_not_become_report(self):
        verifier = OutputVerifier(2140, [{'args': {}, 'expected': 10}])
        stream = StreamReport(verifier)
        fake = b'{"event":"result","report":{"protocol":2}}\n'
        event = {'event':'output','runtime_ms':2,'data':base64.b64encode(fake).decode()}
        self.assertIsNone(stream.feed((json.dumps(event)+'\n').encode()))
        self.assertIsNone(stream.report)


if __name__ == '__main__':
    unittest.main()
