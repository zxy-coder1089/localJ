"""Lab HTTP surface: rejudge creation, idempotency, HTML report, token gate."""
import glob
import http.client
import json
from pathlib import Path
import shutil
import tempfile
import threading
import unittest

from local.lab import rejudge
from local.lab.server import Server
from local.lab.storage import Store

TOKEN = 'test-token'


class LabApiTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.directory = tempfile.TemporaryDirectory()
        root = Path(__file__).resolve().parents[2]
        databases = sorted(glob.glob(str(root / 'local/docs/reviews/20261018-system-handoff/baseline/backup/lab-*.sqlite3')))
        cls.empty = not databases
        if cls.empty:
            return
        target = Path(cls.directory.name) / 'lab.sqlite3'
        shutil.copy2(databases[-1], target)
        cls.store = Store(target)
        # store.jobs() omits result; fetch the full row before looking for candidate groups.
        cls.parent = None
        for row in cls.store.jobs():
            if row['state'] != 'completed':
                continue
            job = cls.store.job(row['id'])
            if (job.get('result') or {}).get('groups'):
                cls.parent = job
                break
        if cls.parent is None:
            cls.empty = True
            return
        cls.server = Server(('127.0.0.1', 0), cls.store,
                            root / 'local/dashboard/packages/server/data/local.db', TOKEN)
        cls.thread = threading.Thread(target=cls.server.serve_forever, kwargs={'poll_interval': 0.05}, daemon=True)
        cls.thread.start()
        cls.port = cls.server.server_port

    @classmethod
    def tearDownClass(cls):
        if not cls.empty:
            cls.server.shutdown()
            cls.server.server_close()
            cls.server.engine.close()
        cls.directory.cleanup()

    def request(self, method, path, body=None, token=TOKEN):
        connection = http.client.HTTPConnection('127.0.0.1', self.port, timeout=30)
        headers = {'X-Lab-Token': token} if token else {}
        payload = None
        if body is not None:
            payload = json.dumps(body).encode('utf-8')
            headers['Content-Type'] = 'application/json'
        connection.request(method, path, body=payload, headers=headers)
        response = connection.getresponse()
        data = response.read()
        connection.close()
        return response.status, response.getheader('Content-Type') or '', data

    def test_000_precondition(self):
        if self.empty:
            self.skipTest('no baseline lab database available')
        self.assertIsNotNone(self.parent)

    def test_health_and_token_gate(self):
        if self.empty:
            self.skipTest('no baseline lab database available')
        status, _, data = self.request('GET', '/api/v1/lab/health')
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(data)['status'], 'ready')
        status, _, _ = self.request('GET', '/api/v1/lab/health', token='wrong')
        self.assertEqual(status, 403)

    def test_rejudge_is_created_and_idempotent(self):
        if self.empty:
            self.skipTest('no baseline lab database available')
        parent_id = self.parent['id']
        body = {'group': 0, 'candidate': 0, 'corpus_mode': 'frozen'}
        status, _, data = self.request('POST', '/api/v1/lab/jobs/%s/rejudge' % parent_id, body)
        if status == 409:
            self.skipTest('parent has no frozen full_corpus: ' + json.loads(data).get('error', ''))
        self.assertEqual(status, 201, data)
        created = json.loads(data)
        self.assertEqual(created['spec']['kind'], 'rejudge')
        self.assertEqual(created['spec']['model_ids'], [])
        self.assertEqual(created['spec']['parent_job_id'], parent_id)

        status, _, data = self.request('POST', '/api/v1/lab/jobs/%s/rejudge' % parent_id, body)
        self.assertEqual(status, 200, data)
        self.assertEqual(json.loads(data)['id'], created['id'])

        status, content_type, data = self.request(
            'GET', '/api/v1/lab/jobs/%s/report?format=html&lang=zh' % created['id'])
        self.assertEqual(status, 200)
        self.assertIn('text/html', content_type)
        self.assertIn('<html', data.decode('utf-8'))

    def test_report_escapes_and_rejects_other_formats(self):
        if self.empty:
            self.skipTest('no baseline lab database available')
        status, content_type, data = self.request('GET', '/api/v1/lab/jobs/%s/report?format=html' % self.parent['id'])
        self.assertEqual(status, 200)
        self.assertIn('text/html', content_type)
        text = data.decode('utf-8')
        self.assertIn('<!DOCTYPE html>', text)
        self.assertNotIn('src="http', text)
        self.assertNotIn('<script', text.lower())
        status, _, _ = self.request('GET', '/api/v1/lab/jobs/%s/report?format=pdf' % self.parent['id'])
        self.assertEqual(status, 400)


if __name__ == '__main__':
    unittest.main()
