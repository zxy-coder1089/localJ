"""Real HTTP responses, retry policy, cancellation, and secret-free evidence."""
from collections import deque
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import threading
import time
import unittest
from unittest.mock import patch

from local.lab.diagnostics import redact, response_preview
from local.lab.generation import generate, GenerationError, _retry_delay, thinking_control


def completion(content='def solve():\n    return 1', *, reason='stop', reasoning=''):
    return {'id': 'reply-123', 'choices': [{'finish_reason': reason,
            'message': {'content': content, 'reasoning_content': reasoning}}],
            'usage': {'prompt_tokens': 10, 'completion_tokens': 20, 'total_tokens': 30}}


class ProviderHandler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_POST(self):
        body = self.rfile.read(int(self.headers['Content-Length']))
        self.server.requests.append(json.loads(body))
        status, payload, extra_headers = self.server.replies.popleft()
        if isinstance(payload, dict) and payload.get('_drip'):
            self.send_response(status)
            self.send_header('Content-Type','application/json')
            self.send_header('Connection','close')
            self.end_headers()
            for _ in range(100):
                try:
                    self.wfile.write(payload.get('_data',b' '));self.wfile.flush()
                except OSError:
                    break
                time.sleep(.01)
            return
        payload = json.dumps(payload).encode() if isinstance(payload, dict) else payload
        self.send_response(status)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Content-Length', str(len(payload)))
        self.send_header('X-Request-ID', 'request-123')
        for key, value in extra_headers.items():
            self.send_header(key, value)
        self.end_headers()
        self.wfile.write(payload)


class GenerationDiagnosticsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = ThreadingHTTPServer(('127.0.0.1', 0), ProviderHandler)
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join(3)

    def setUp(self):
        self.server.replies = deque()
        self.server.requests = []
        self.profile = {'model_name': 'model', 'api_url': f'http://127.0.0.1:{self.server.server_port}/v1',
                        'max_tokens': 4096, 'api_key': 'fixture-private-key'}

    def reply(self, payload, status=200, **headers):
        self.server.replies.append((status, payload, headers))

    def fail(self, expected_code, **kwargs):
        with self.assertRaises(GenerationError) as raised:
            generate(self.profile, 'prompt', .7, **kwargs)
        error = raised.exception
        self.assertEqual(error.code, expected_code)
        self.assertNotIn(self.profile['api_key'], json.dumps(error.attempts))
        return error

    def test_success_preserves_code_and_records_usage(self):
        raw = '```python\nclass Solution:\n def f(self):\n  return 1\n```'
        self.reply(completion(raw))
        events = []
        result = generate(self.profile, 'prompt', .7, on_attempt=events.append)
        self.assertEqual(result['raw'], raw)
        self.assertEqual(result['code'], 'class Solution:\n def f(self):\n  return 1')
        attempt = result['generation']['attempts'][0]
        self.assertEqual(attempt['usage']['total_tokens'], 30)
        self.assertEqual(attempt['finish_reason'], 'stop')
        self.assertEqual(attempt['request_id'], 'request-123')
        self.assertEqual(attempt['http_status'], 200)
        self.assertIn('choices', json.loads(attempt['response_body']))
        self.assertEqual(events, [attempt])
        self.assertNotIn('fixture-private-key', json.dumps(result))

    def test_keepalive_whitespace_cannot_bypass_body_deadline(self):
        self.reply({'_drip':True})
        events=[]
        started=time.monotonic()
        with patch('local.lab.generation.RESPONSE_BUDGET_S',.12):
            error=self.fail('timeout',max_attempts=1,on_progress=events.append)
        self.assertLess(time.monotonic()-started,.8)
        self.assertGreater(error.attempts[0]['response_bytes'],0)
        self.assertFalse(error.attempts[0]['response_read_complete'])
        self.assertEqual(error.attempts[0]['http_status'],200)
        self.assertTrue(events[-1]['only_whitespace_so_far'])

    def test_cancel_during_body_keeps_partial_response_without_retry(self):
        self.reply({'_drip':True,'_data':b'fixture-private-key '})
        cancel=threading.Event();attempts=[]
        def progress(record):
            if record['received_bytes']:cancel.set()
        def check():
            if cancel.is_set():raise InterruptedError('cancelled')
        with self.assertRaises(InterruptedError):
            generate(self.profile,'prompt',.7,on_progress=progress,check_cancel=check,on_attempt=attempts.append)
        self.assertEqual(len(attempts),1)
        self.assertEqual(attempts[0]['code'],'cancelled')
        self.assertFalse(attempts[0]['retry_scheduled'])
        self.assertGreater(attempts[0]['response_bytes'],0)
        self.assertNotIn('fixture-private-key',json.dumps(attempts))

    def test_error_body_keepalive_also_respects_deadline(self):
        self.reply({'_drip':True},status=401)
        started=time.monotonic()
        with patch('local.lab.generation.RESPONSE_BUDGET_S',.12):
            error=self.fail('authentication',max_attempts=1)
        self.assertLess(time.monotonic()-started,.8)
        self.assertFalse(error.attempts[0]['response_read_complete'])
        self.assertFalse(error.retryable)

    def test_authentication_is_not_retried_and_body_is_sanitized(self):
        self.reply({'error': {'message': 'Bearer fixture-private-key rejected', 'api_key': 'another-private-value'}}, 401)
        error = self.fail('authentication')
        self.assertEqual(len(self.server.requests), 1)
        self.assertFalse(error.retryable)
        self.assertNotIn('another-private-value', error.attempts[0]['response_body'])
        self.assertIn('redacted', error.attempts[0]['response_body'])

    def test_provider_failure_retries_same_sampling_request(self):
        self.reply({'error': 'temporary'}, 503, **{'Retry-After': '0'})
        self.reply(completion())
        result = generate(self.profile, 'prompt', .7)
        self.assertEqual(len(result['generation']['attempts']), 2)
        self.assertEqual(self.server.requests[0], self.server.requests[1])
        self.assertTrue(result['generation']['attempts'][0]['retry_scheduled'])

    def test_rate_limit_has_a_fixed_attempt_cap(self):
        for _ in range(3):
            self.reply({'error': 'limited'}, 429, **{'Retry-After': '0'})
        error = self.fail('rate_limit')
        self.assertEqual(len(error.attempts), 3)
        self.assertEqual(len(self.server.requests), 3)
        self.assertFalse(error.attempts[-1]['retry_scheduled'])

    def test_long_retry_after_does_not_retry_early(self):
        self.reply({'error': 'limited'}, 429, **{'Retry-After': '120'})
        error = self.fail('rate_limit')
        self.assertEqual(len(error.attempts), 1)
        self.assertFalse(error.attempts[0]['retry_scheduled'])
        self.assertIsNone(_retry_delay({'Retry-After': 'NaN'}, 1))

    def test_reasoning_budget_exhaustion_keeps_response(self):
        self.reply(completion(None, reason='length', reasoning='some reasoning'))
        error = self.fail('reasoning_budget_exhausted')
        self.assertEqual(error.attempts[0]['reasoning_chars'], 14)
        self.assertEqual(error.attempts[0]['usage']['completion_tokens'], 20)
        self.assertEqual(error.attempts[0]['finish_reason'], 'length')
        self.assertEqual(len(self.server.requests), 1)

    def test_empty_and_reasoning_only_are_different(self):
        self.reply(completion(''))
        self.fail('empty_content')
        self.reply(completion('', reasoning='reason'))
        self.fail('reasoning_only')

    def test_invalid_shape_and_non_json_keep_evidence(self):
        for payload in ({'choices': []}, b'not-json', {'choices': [{'message': None}]}, b'{"usage":NaN}'):
            self.reply(payload)
            error = self.fail('invalid_response')
            self.assertTrue(error.attempts[0]['response_body'])
            self.assertEqual(len(error.attempts[0]['response_sha256']), 64)

    def test_empty_fence_is_not_treated_as_code(self):
        self.reply(completion('```python\n\n```'))
        self.fail('empty_code')

    def test_text_content_parts_are_supported(self):
        self.reply(completion([{'type': 'text', 'text': 'def f():\n'}, {'type': 'text', 'text': ' return 1'}]))
        self.assertEqual(generate(self.profile, 'prompt', .7)['code'], 'def f():\n return 1')

    def test_refusal_does_not_enter_execution(self):
        response = completion('', reason='content_filter')
        response['choices'][0]['message']['refusal'] = 'refused'
        self.reply(response)
        self.fail('refusal')

    def test_truncated_code_is_preserved_without_repair_or_extra_sampling(self):
        self.reply(completion('def f():\n    return', reason='length'))
        result = generate(self.profile, 'prompt', .7)
        self.assertEqual(result['code'], 'def f():\n    return')
        self.assertEqual(result['finish_reason'], 'length')
        self.assertEqual(len(self.server.requests), 1)

    def test_response_credential_echo_is_blocked_and_redacted(self):
        self.reply(completion('return "fixture-private-key"'))
        self.fail('credential_echo')

    def test_cancel_during_backoff_keeps_completed_attempt(self):
        self.reply({'error': 'retry'}, 503, **{'Retry-After': '1'})
        events = []
        cancelled = threading.Event()
        def on_attempt(record):
            events.append(record)
            cancelled.set()
        def check_cancel():
            if cancelled.is_set():
                raise InterruptedError('cancelled')
        with self.assertRaises(InterruptedError):
            generate(self.profile, 'prompt', .7, on_attempt=on_attempt, check_cancel=check_cancel)
        self.assertEqual(len(events), 1)
        self.assertEqual(len(self.server.requests), 1)

    def test_network_failure_retries_without_raw_exception_details(self):
        from urllib.error import URLError
        with patch('local.lab.generation.build_opener') as builder, patch('local.lab.generation._wait'):
            builder.return_value.open.side_effect = URLError('fixture-private-key')
            error = self.fail('connection')
        self.assertEqual(len(error.attempts), 3)

    def test_redaction_covers_field_names_bearer_and_nested_values(self):
        record = {'Authorization': 'not-same-key', 'items': [{'fixture-private-key': 'Bearer other-key'}], 'text': 'fixture-private-key'}
        result = json.dumps(redact(record, (self.profile['api_key'],)))
        self.assertNotIn('fixture-private-key', result)
        self.assertNotIn('other-key', result)
        self.assertNotIn('not-same-key', result)
        preview = response_preview(b'not-json fixture-private-key', (self.profile['api_key'],), limit=10)
        self.assertTrue(preview['response_capture_truncated'])

    def test_deepseek_and_compatibility_thinking_parameters(self):
        self.assertEqual(thinking_control({'enable_thinking': False}, 'https://api.deepseek.com/chat/completions'),
                         {'thinking': {'type': 'disabled'}})
        self.assertEqual(thinking_control({'enable_thinking': True}, 'https://other.example/v1/chat/completions'),
                         {'enable_thinking': True})
        self.assertEqual(thinking_control({'enable_thinking': None}, 'https://api.deepseek.com/chat/completions'), {})
        self.profile.update(enable_thinking=False, thinking_parameter='thinking')
        self.reply(completion())
        generate(self.profile, 'prompt', .7)
        self.assertEqual(self.server.requests[0]['thinking'], {'type': 'disabled'})
        self.assertNotIn('enable_thinking', self.server.requests[0])

    def test_response_read_limit_is_explicit_and_hash_is_for_read_bytes(self):
        payload = json.dumps(completion()).encode()
        self.reply(payload)
        with patch('local.lab.generation.MAX_RESPONSE', 32):
            error = self.fail('response_too_large')
        record = error.attempts[0]
        import hashlib
        self.assertFalse(record['response_read_complete'])
        self.assertEqual(record['response_declared_bytes'], len(payload))
        self.assertEqual(record['response_bytes'], 33)
        self.assertEqual(record['response_sha256'], hashlib.sha256(payload[:33]).hexdigest())


if __name__ == '__main__':
    unittest.main()
