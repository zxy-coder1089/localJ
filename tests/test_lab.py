"""Behavior kernels, real CRUD, secret handling and asynchronous job lifecycle."""
from copy import deepcopy
from http.client import HTTPConnection
import json
import os
from pathlib import Path
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

from local.harness.typespec import parse_python_snippet
from local.common import load_snippet
from local.lab.behavior import partition_cases, semantic_key
from local.lab.generation import clean_code, generate
from local.lab.jobs import Engine, validate_spec
from local.lab.metrics import analyze, cross_language, normalize_value
from local.lab.server import Server
from local.lab.storage import Store, LabError


def value(v):
    return {'kind': 'value', 'semantic_key': str(v), 'value': v, 'status': 'Collected'}


def candidate(ident, values):
    return {'id': ident, 'outcomes': [value(v) for v in values]}


class MetricTests(unittest.TestCase):
    def test_consensus_is_zero(self):
        self.assertAlmostEqual(analyze([candidate('a', [1, 2]), candidate('b', [1, 2])])['uncertainty'], 0)

    def test_disjoint_is_one(self):
        self.assertAlmostEqual(analyze([candidate('a', [1]), candidate('b', [2])])['uncertainty'], 1)

    def test_two_balanced_groups(self):
        result = analyze([candidate(str(i), [i // 2]) for i in range(4)])
        self.assertAlmostEqual(result['uncertainty'], 0.5)
        self.assertEqual(result['behavior_groups'], 2)

    def test_compile_and_timeout_isolation(self):
        for kind in ('compile_error', 'timeout', 'failure'):
            result = analyze([{'id': str(i), 'outcomes': [{'kind': kind}]} for i in range(3)])
            self.assertEqual(result['uncertainty'], 1)
            self.assertIsNone(result['selected_candidate'])

    def test_differentiated_exceptions(self):
        same = [{'id': str(i), 'outcomes': [{'kind': 'exception', 'exception_type': 'IndexError'}]} for i in range(2)]
        self.assertEqual(analyze(same)['uncertainty'], 0)
        same[1]['outcomes'][0]['exception_type'] = 'ValueError'
        self.assertEqual(analyze(same)['uncertainty'], 1)

    def test_labels_do_not_enter_metric_or_selection(self):
        cs = [candidate('a', [1, 2]), candidate('b', [1, 2]), candidate('c', [3, 4])]
        before = analyze(cs)
        for c in cs:
            c.update(validation_passed=False, verdict={'ac_status': 'Wrong Answer'})
        self.assertEqual(before, analyze(cs))
        self.assertEqual(before['uncertainty'], analyze(deepcopy(cs))['uncertainty'])

    def test_incomplete_and_infra_not_fake_zero(self):
        for cs in ([candidate('a', [])], [candidate('a', [1]), candidate('b', [])],
                   [{'id': 'a', 'outcomes': [{'kind': 'infrastructure_error'}]}, candidate('b', [1])]):
            self.assertIsNone(analyze(cs)['uncertainty'])

    def test_normalization_preserves_order_and_types(self):
        self.assertNotEqual(normalize_value([[1], [2]], mode='ordered'), normalize_value([[2], [1]], mode='ordered'))
        self.assertEqual(normalize_value([[1], [2]], mode='rows_unordered'), normalize_value([[2], [1]], mode='rows_unordered'))
        self.assertNotEqual(normalize_value([[1, 2]], mode='rows_unordered'), normalize_value([[2, 1]], mode='rows_unordered'))
        self.assertEqual(normalize_value([[1, 2]], mode='all_unordered'), normalize_value([[2, 1]], mode='all_unordered'))

    def test_valid_alternative_answers_have_consensus(self):
        sig = parse_python_snippet(load_snippet(1304, 'python3'))
        probe = {'args': {'n': 3}}
        a = semantic_key(1304, sig, probe, [-1, 0, 1])
        b = semantic_key(1304, sig, probe, [4, -5, 1])
        self.assertEqual(a, b)
        self.assertNotEqual(a, semantic_key(1304, sig, probe, [1, 1, -2]))

    def test_cross_language_does_not_merge_crashes(self):
        groups = [{'qid': 1, 'model_id': 'm', 'language': l, 'candidates': [candidate(l, [1])]} for l in ('python3', 'cpp')]
        self.assertEqual(cross_language(groups)[0]['agreement'], 1)
        for g in groups:
            g['candidates'][0]['outcomes'] = [{'kind': 'exception', 'exception_type': 'IndexError'}]
        self.assertEqual(cross_language(groups)[0]['agreement'], 0)

    def test_probe_partition_has_no_answer_or_duplicate_leak(self):
        cases = [{'args': {'values': [i, 2]}, 'expected': i + 1} for i in range(1, 6)]
        cases.append(deepcopy(cases[0]))
        probes, validation = partition_cases(1014, cases, 2)
        self.assertEqual(len(probes), 2)
        self.assertEqual(len(validation), 3)
        self.assertTrue(all(set(p) == {'args'} for p in probes))
        self.assertFalse({json.dumps(p['args'], sort_keys=True) for p in probes} & {json.dumps(v['args'], sort_keys=True) for v in validation})
        self.assertEqual((probes, validation), partition_cases(1014, list(reversed(cases)), 2))

    def test_cleaner_does_not_repair_code(self):
        code = 'class Solution:\n def f(self):\n  return 1'
        self.assertEqual(clean_code('```python\n' + code + '\n```'), code)
        self.assertEqual(clean_code(code), code)


class StorageFixture:
    def setUp(self):
        from local.harness import runner
        self.addCleanup(setattr, runner, 'DOCKER_IMAGE', runner.DOCKER_IMAGE)
        self.temp = tempfile.TemporaryDirectory()
        self.store = Store(Path(self.temp.name) / 'lab.sqlite3')
        corpus_patch = patch('local.lab.testcase_workflow.DATA_DIR', Path(self.temp.name) / 'lab_corpus')
        corpus_patch.start()
        self.addCleanup(corpus_patch.stop)
        self.profile = self.store.save_profile({'name': 'test', 'model_name': 'test-model', 'api_url': 'http://127.0.0.1:9999/v1', 'api_key': 'secret-123'})

    def tearDown(self):
        self.temp.cleanup()

    def spec(self):
        return {'qids': [1014], 'model_ids': [self.profile['id']], 'languages': ['python3'], 'task': 'gen',
                'source_language': 'python3', 'num_candidates': 2, 'probe_count': 2, 'temperature': 0.7, 'probe_strategy': 'balanced', 'metamorphic_checks': False}


class StorageTests(StorageFixture, unittest.TestCase):

    def test_profile_crud_secrets_not_returned(self):
        self.assertNotIn('secret-123', json.dumps(self.store.profiles()))
        self.store.save_profile({'name': 'renamed', 'api_key': ''}, self.profile['id'])
        self.assertEqual(self.store.profile(self.profile['id'], private=True)['api_key'], 'secret-123')
        self.store.save_profile({'clear_api_key': True}, self.profile['id'])
        self.assertFalse(self.store.profile(self.profile['id'])['credential_configured'])
        self.store.delete_profile(self.profile['id'])
        with self.assertRaises(LabError): self.store.profile(self.profile['id'])

    def test_environment_key_is_not_copied_into_database(self):
        self.store.save_profile({'clear_api_key': True, 'key_env': 'LAB_TEST_KEY'}, self.profile['id'])
        with patch.dict(os.environ, {'LAB_TEST_KEY': 'from-environment'}):
            self.store.save_profile({'name': 'env profile'}, self.profile['id'])
            self.assertEqual(self.store.profile(self.profile['id'], private=True)['api_key'], 'from-environment')
        self.assertFalse(self.store.profile(self.profile['id'])['credential_configured'])

    def test_remote_http_and_url_credentials_rejected(self):
        for url in ('http://example.com/v1', 'https://user:secret@example.com/v1', 'https://example.com/v1?api_key=x'):
            with self.assertRaises(LabError): self.store.save_profile({'api_url': url}, self.profile['id'])

    def test_thinking_parameter_type_and_default(self):
        self.assertEqual(self.profile['thinking_parameter'], 'auto')
        for value in (False, 0, [], 'unknown'):
            with self.assertRaises(LabError): self.store.save_profile({'thinking_parameter': value}, self.profile['id'])
        self.store.save_profile({'enable_thinking': False, 'thinking_parameter': 'thinking'}, self.profile['id'])
        self.assertEqual(self.store.profile(self.profile['id'])['thinking_parameter'], 'thinking')

    def test_task_crud_and_frozen_results(self):
        job = self.store.create_job('draft', self.spec())
        self.store.update_job(job['id'], 'edited', self.spec())
        self.store.write_job(job['id'], state='completed', result={'evidence': True})
        self.store.update_job(job['id'], 'renamed')
        with self.assertRaises(LabError): self.store.update_job(job['id'], 'changed', self.spec())
        self.store.delete_job(job['id'])
        with self.assertRaises(LabError): self.store.job(job['id'])
        self.assertEqual(self.store.jobs(), [])

    def test_active_task_guards_model_edit_and_duplicate_run(self):
        job = self.store.create_job('job', self.spec())
        self.store.queue(job['id'])
        for action in (lambda: self.store.queue(job['id']), lambda: self.store.delete_profile(self.profile['id']),
                       lambda: self.store.save_profile({'name': 'changed'}, self.profile['id']),
                       lambda: self.store.update_job(job['id'], 'changed'), lambda: self.store.delete_job(job['id'])):
            with self.assertRaises(LabError): action()

    def test_restart_marks_jobs_interrupted(self):
        job = self.store.create_job('job', self.spec())
        self.store.queue(job['id'])
        self.store.recover()
        self.assertEqual(self.store.job(job['id'])['state'], 'interrupted')

    def test_spec_bounds_and_missing_sources(self):
        self.assertEqual(validate_spec(self.spec(), self.store), self.spec())
        for override in ({'temperature': 0}, {'num_candidates': True}, {'qids': [999999]},
                         {'task': 'trans', 'source_language': 'python3'}, {'languages': ['shell']}, {'qids': [1014, 1014]}):
            with self.assertRaises(LabError): validate_spec({**self.spec(), **override}, self.store)
        with self.assertRaises(LabError): validate_spec(None, self.store)


class EngineTests(StorageFixture, unittest.TestCase):
    def wait_job(self, ident):
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            if self.store.job(ident)['state'] in ('completed', 'failed', 'cancelled'):
                return
            time.sleep(0.01)
        self.fail('job did not finish')

    def test_pipeline_and_export_are_bound_without_secrets(self):
        job = self.store.create_job('job', self.spec())
        engine = Engine(self.store)
        prediction = {'raw': 'code', 'code': 'code', 'raw_sha256': 'x', 'finish_reason': 'stop', 'usage': {}}
        verdict = {'state': 'SUCCESS', 'ac_status': 'Wrong Answer', 'total_testcases': 1, 'total_correct': 0, 'runtime': '1 ms', 'memory': '1 MB'}
        with (patch('local.lab.jobs.docker_available', return_value=(True, 'version')),
             patch('local.lab.jobs.image_digest', return_value='sha256:' + 'a' * 64),
             patch('local.lab.jobs.generate', return_value=prediction),
             patch('local.lab.jobs.observe', return_value=value(42)),
             patch('local.lab.jobs.judge_one', side_effect=lambda *a, **kw: {**verdict, '_meta': {}, 'total_testcases': len(kw['cases_override'])})):
            engine.start(job['id'])
            self.wait_job(job['id'])
            engine.close()
        result = self.store.job(job['id'])
        self.assertEqual(result['state'], 'completed')
        group = result['result']['groups'][0]
        self.assertEqual(group['metrics']['uncertainty'], 0)
        self.assertEqual(group['local_pass_rate'], 0)  # Consistently wrong must remain visibly wrong.
        self.assertNotIn('secret-123', json.dumps(result))
        self.assertEqual(result['result']['manifest']['image'], 'sha256:' + 'a' * 64)
        self.assertTrue(group['prompt'])
        self.assertTrue(result['result']['inputs'][0]['validation'])

    def test_api_failure_preserves_failure_without_fabricated_results(self):
        job = self.store.create_job('job', self.spec())
        engine = Engine(self.store)
        with (patch('local.lab.jobs.docker_available', return_value=(True, 'ok')),
             patch('local.lab.jobs.image_digest', return_value='sha256:' + 'a' * 64),
             patch('local.lab.jobs.generate', side_effect=RuntimeError('secret-123 rejected'))):
            engine.start(job['id'])
            self.wait_job(job['id'])
            engine.close()
        result = self.store.job(job['id'])
        self.assertEqual(result['state'], 'failed')
        self.assertNotIn('secret-123', json.dumps(result))
        self.assertIsNone(result['result']['groups'][0]['metrics'])

    def test_testcase_build_failure_stops_before_solution_generation(self):
        spec = {**self.spec(), 'auto_testcases': True, 'testcase_count': 12}
        job = self.store.create_job('missing trustworthy tests', spec)
        engine = Engine(self.store)
        with (patch('local.lab.jobs.docker_available', return_value=(True, 'ok')),
              patch('local.lab.jobs.image_digest', return_value='sha256:'+'a'*64),
              patch('local.lab.testcase_workflow.build', side_effect=ValueError('oracle/reference conflict')),
              patch('local.lab.jobs.generate') as generate):
            engine.start(job['id'])
            self.wait_job(job['id'])
            engine.close()
        result = self.store.job(job['id'])
        self.assertEqual(result['state'], 'failed')
        self.assertEqual(result['result']['failure']['phase'], 'testcase_generation')
        self.assertEqual(result['result']['testcase_workflow']['state'], 'failed')
        self.assertEqual(result['result']['groups'], [])
        generate.assert_not_called()

    def test_validation_cannot_accept_a_dropped_legal_input(self):
        job = self.store.create_job('incomplete validation', self.spec())
        engine = Engine(self.store)
        def dropped(*args, **kwargs):
            n = len(kwargs['cases_override'])
            return {'state':'SUCCESS','ac_status':'Accepted','total_testcases':n-1,'total_correct':n-1,
                    'runtime':'1 ms','memory':'1 MB','_meta':{'dropped_unrepresentable':1}}
        with (patch('local.lab.jobs.docker_available', return_value=(True, 'ok')),
              patch('local.lab.jobs.image_digest', return_value='sha256:'+'a'*64),
              patch('local.lab.jobs.generate', return_value={'raw':'code','code':'code','finish_reason':'stop'}),
              patch('local.lab.jobs.observe', return_value=value(1)),
              patch('local.lab.jobs.judge_one', side_effect=dropped)):
            engine.start(job['id'])
            self.wait_job(job['id'])
            engine.close()
        result = self.store.job(job['id'])
        self.assertEqual(result['state'], 'failed')
        candidate = result['result']['groups'][0]['candidates'][0]
        self.assertIsNone(candidate['verdict'])
        self.assertNotIn('validation_passed', candidate)

    def test_cancel_stops_after_current_call(self):
        job = self.store.create_job('job', self.spec())
        engine = Engine(self.store)
        entered = threading.Event()
        release = threading.Event()
        def blocked(*args, **kwargs):
            entered.set()
            release.wait(3)
            return {'raw': 'code', 'code': 'code'}
        with (patch('local.lab.jobs.docker_available', return_value=(True, 'ok')),
             patch('local.lab.jobs.image_digest', return_value='sha256:' + 'a' * 64),
             patch('local.lab.jobs.generate', side_effect=blocked) as mocked):
            engine.start(job['id'])
            self.assertTrue(entered.wait(3))
            engine.cancel(job['id'])
            release.set()
            engine.close()
        self.assertEqual(self.store.job(job['id'])['state'], 'cancelled')
        self.assertEqual(mocked.call_count, 1)

    def test_generation_error_has_context_and_no_fake_candidate_verdict(self):
        from local.lab.generation import GenerationError
        job = self.store.create_job('diagnostic failure', self.spec())
        engine = Engine(self.store)
        failure = GenerationError('no code', code='reasoning_only', suggestion='inspect response',
                                  attempts=[{'attempt': 1, 'response_body': 'reasoning without code'}])
        with (patch('local.lab.jobs.docker_available', return_value=(True, 'ok')),
              patch('local.lab.jobs.image_digest', return_value='sha256:' + 'a' * 64),
              patch('local.lab.jobs.generate', side_effect=failure)):
            engine.start(job['id'])
            self.wait_job(job['id'])
            engine.close()
        result = self.store.job(job['id'])
        self.assertEqual(result['result']['failure']['phase'], 'generation')
        self.assertEqual(result['result']['failure']['code'], 'reasoning_only')
        self.assertEqual(result['result']['failure']['context']['candidate_index'], 1)
        candidate = result['result']['groups'][0]['candidates'][0]
        self.assertEqual(candidate['generation_state'], 'failed')
        self.assertEqual(candidate['generation']['attempts'][0]['response_body'], 'reasoning without code')
        self.assertIsNone(candidate['verdict'])
        self.assertEqual(candidate['outcomes'], [])
        self.assertIsNone(result['result']['groups'][0]['metrics'])


class APITests(StorageFixture, unittest.TestCase):
    def setUp(self):
        super().setUp()
        import sqlite3
        db = Path(self.temp.name) / 'benchmark.sqlite3'
        with sqlite3.connect(db) as con:
            con.execute('CREATE TABLE problems (qid INTEGER,title TEXT,difficulty TEXT,corpus_cases INTEGER)')
            con.execute("INSERT INTO problems VALUES (1014,'Best sightseeing pair','Medium',20)")
        con.close()
        self.server = Server(('127.0.0.1', 0), self.store, db, 'test-token')
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def tearDown(self):
        self.server.shutdown()
        self.server.engine.close()
        self.server.server_close()
        self.thread.join()
        super().tearDown()

    def request(self, method, path, data=None, token='test-token', timeout=5):
        con = HTTPConnection('127.0.0.1', self.server.server_port, timeout=timeout)
        try:
            con.request(method, '/api/v1/lab/' + path, body=json.dumps(data) if data is not None else None,
                        headers={'X-Lab-Token': token, 'Content-Type': 'application/json'})
            with con.getresponse() as response:
                return response.status, json.loads(response.read())
        finally:
            con.close()

    def test_http_catalog_auth_and_model_secret(self):
        self.assertEqual(self.request('GET', 'health', token='wrong')[0], 403)
        # This integration path verifies the real, growing on-disk catalog;
        # its cold metadata IO is separate from submission execution budgets.
        catalog = self.request('GET', 'catalog', timeout=60)[1]
        self.assertGreater(catalog['counts']['total'], 100)
        self.assertEqual(catalog['counts']['historical'], 100)
        problem = next(p for p in catalog['problems'] if p['qid'] == 1014)
        self.assertTrue(problem['ready'])
        self.assertEqual(problem['scope'], 'ft100')
        status, data = self.request('GET', 'models')
        self.assertEqual(status, 200)
        self.assertNotIn('secret-123', json.dumps(data))

    def test_http_task_crud_and_bad_spec(self):
        self.assertEqual(self.request('POST', 'jobs', {'title': 'bad', 'spec': None})[0], 400)
        status, job = self.request('POST', 'jobs', {'title': 'test', 'spec': self.spec()})
        self.assertEqual(status, 201)
        self.assertEqual(self.request('PUT', 'jobs/' + job['id'], {'title': 'renamed'})[0], 200)
        self.assertEqual(self.request('POST', 'jobs/' + job['id'] + '/clone', {})[0], 201)
        self.assertEqual(self.request('DELETE', 'jobs/' + job['id'])[0], 200)
        self.assertEqual(self.request('GET', 'jobs/' + job['id'])[0], 404)

    def test_action_body_does_not_poison_keepalive(self):
        job = self.store.create_job('clone test', self.spec())
        con = HTTPConnection('127.0.0.1', self.server.server_port, timeout=5)
        headers = {'X-Lab-Token': 'test-token', 'Content-Type': 'application/json'}
        con.request('POST', '/api/v1/lab/jobs/' + job['id'] + '/clone', body='{}', headers=headers)
        response = con.getresponse()
        self.assertEqual(response.status, 201)
        response.read()
        con.request('GET', '/api/v1/lab/health', headers=headers)
        response = con.getresponse()
        self.assertEqual(response.status, 200)
        response.read()
        con.close()


if __name__ == '__main__':
    unittest.main()
