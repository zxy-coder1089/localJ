"""Rejudge: frozen evidence, execution-interface fidelity, invalidation, lifecycle."""
from pathlib import Path
import json
import tempfile
import threading
import unittest
from unittest import mock

from local.harness.identity import image_digest
from local.lab import execution_plan as plan_module
from local.lab import rejudge
from local.lab.behavior import sha
from local.lab.storage import LabError, Store


def parent_job(code='def solve(x):\n    return x\n', *, cases=5, finish='stop', state='succeeded',
               native=None, interface='portable-json-functions-v1', package_sha='', no_inputs=False):
    rows = [{'args': {'x': i}, 'expected': i} for i in range(cases)]
    group = {
        'qid': 7, 'language': 'python3', 'task': 'gen', 'interface': interface,
        'candidates': [{
            'id': 'cand-1', 'index': 1, 'code': code, 'code_sha256': sha(code),
            'generation_state': state, 'finish_reason': finish,
            'corpus_verdict': {'version': 'full-corpus-executed-v2'},
            'full_execution_evidence': {'driver_version': 'portable-json-functions-v1'},
        }],
        'input_contract': {'version': 'source-io-contract-v1'},
        # Every judged group carries the answer evidence the verdict rests on.
        'answer_evidence': {'evidence_level': 'executed_oracle_agreement',
                            'reference_languages': ['python3'],
                            'limitations': ['finite_tests_not_proof']},
    }
    if native is not None:
        # A real plan carries a binding; without it there is no proof of what the
        # reference gate actually covered, so the resolver refuses it.
        native = dict(native)
        binding = {'qid': 7, 'language': 'python3',
                   'cases_sha256': sha(rows), 'image': image_digest()}
        binding.update(native.get('binding') or {})
        native['binding'] = binding
        group['native_adapter'] = native
    entry = {'qid': 7, 'full_corpus': rows, 'comparison': {'mode': 'ordered'},
             'validation_sha256': 'v' * 64,
             'input_contract': {'version': 'source-io-contract-v1'}}
    if package_sha:
        entry['package_sha256'] = package_sha
    inputs = [] if no_inputs else [entry]
    return {'id': 'parent-1', 'title': 'parent', 'state': state,
            'spec': {'qids': [7], 'model_ids': ['m'], 'languages': ['python3']},
            'result': {'groups': [group], 'inputs': inputs}}


# Real production shapes: a deterministic plan carries a binding and no adapter
# fields; only a bridge plan has prefix/suffix/adapter_sha256.
DETERMINISTIC = {'kind': 'deterministic', 'binding': {'qid': 7, 'language': 'python3'}, 'passed': True}
BRIDGE = {'kind': 'bridge', 'prefix': 'PRE', 'suffix': 'POST', 'adapter_sha256': 'a' * 64,
          'reference_sha256': 'r' * 64, 'passed': True}


class PrepareTest(unittest.TestCase):
    def test_portable_parent_stays_portable(self):
        spec = rejudge.prepare(parent_job(), {'group': 0, 'candidate': 0, 'corpus_mode': 'frozen'})
        self.assertEqual(spec['frozen']['execution_path'], plan_module.PORTABLE)
        self.assertIsNone(spec['native_plan'])

    def test_deterministic_native_plan_is_reused(self):
        spec = rejudge.prepare(parent_job(interface='leetcode_method', native=DETERMINISTIC),
                               {'group': 0, 'candidate': 0, 'corpus_mode': 'frozen'})
        self.assertEqual(spec['frozen']['execution_path'], plan_module.DETERMINISTIC)
        self.assertEqual(spec['native_plan']['binding']['qid'], 7)

    def test_missing_native_plan_is_blocked_not_downgraded(self):
        # The reviewed defect: a native task with no plan used to fall back to the
        # portable driver, which may resolve a helper and yield a false AC.
        with self.assertRaises(LabError) as caught:
            rejudge.prepare(parent_job(interface='leetcode_method'),
                            {'group': 0, 'candidate': 0, 'corpus_mode': 'frozen'})
        message = str(caught.exception)
        self.assertIn('missing_native_plan', message)
        self.assertIn('不默认改用 portable', message)

    def test_unpassed_plan_is_blocked(self):
        with self.assertRaises(LabError):
            rejudge.prepare(parent_job(interface='leetcode_method',
                                       native={**DETERMINISTIC, 'passed': False}),
                            {'group': 0, 'candidate': 0, 'corpus_mode': 'frozen'})

    def test_bridge_without_recoverable_reference_is_blocked(self):
        with mock.patch.object(plan_module, 'restore_reference', return_value=None):
            with self.assertRaises(LabError) as caught:
                rejudge.prepare(parent_job(interface='leetcode_method', native=BRIDGE),
                                {'group': 0, 'candidate': 0, 'corpus_mode': 'frozen'})
        self.assertIn('bridge_dependency_missing', str(caught.exception))

    def test_bridge_with_verifiable_reference_is_reused(self):
        with mock.patch.object(plan_module, 'restore_reference', return_value='REF'):
            spec = rejudge.prepare(parent_job(interface='leetcode_method', native=BRIDGE),
                                   {'group': 0, 'candidate': 0, 'corpus_mode': 'frozen'})
        self.assertEqual(spec['frozen']['execution_path'], plan_module.BRIDGE)
        self.assertEqual(spec['native_plan']['reference_code'], 'REF')

    def test_executor_is_bound_into_the_request_key(self):
        portable = rejudge.prepare(parent_job(), {'group': 0, 'candidate': 0, 'corpus_mode': 'frozen'})
        native = rejudge.prepare(parent_job(interface='leetcode_method', native=DETERMINISTIC),
                                 {'group': 0, 'candidate': 0, 'corpus_mode': 'frozen'})
        self.assertNotEqual(portable['request_key'], native['request_key'])

    def test_freezes_code_corpus_and_config(self):
        spec = rejudge.prepare(parent_job(), {'group': 0, 'candidate': 0, 'corpus_mode': 'frozen'})
        self.assertEqual(spec['kind'], 'rejudge')
        self.assertEqual(spec['model_ids'], [])
        self.assertEqual(len(spec['corpus']), 5)
        self.assertEqual(spec['corpus_sha256'], sha(spec['corpus']))
        self.assertTrue(spec['request_key'])
        self.assertEqual(spec['executor']['image'][:7], 'sha256:')

    def test_blocks_hash_mismatch_and_truncation(self):
        broken = parent_job()
        broken['result']['groups'][0]['candidates'][0]['code_sha256'] = 'deadbeef'
        with self.assertRaises(LabError) as caught:
            rejudge.prepare(broken, {'group': 0, 'candidate': 0, 'corpus_mode': 'frozen'})
        self.assertIn('哈希', str(caught.exception))
        with self.assertRaises(LabError) as caught:
            rejudge.prepare(parent_job(finish='length'), {'group': 0, 'candidate': 0, 'corpus_mode': 'frozen'})
        self.assertIn('截断', str(caught.exception))

    def test_blocks_missing_corpus(self):
        with self.assertRaises(LabError) as caught:
            rejudge.prepare(parent_job(no_inputs=True), {'group': 0, 'candidate': 0, 'corpus_mode': 'frozen'})
        self.assertIn('冻结语料', str(caught.exception))

    def test_blocks_contract_mismatch(self):
        broken = parent_job()
        broken['result']['inputs'][0]['input_contract'] = {'version': 'other-contract'}
        with self.assertRaises(LabError) as caught:
            rejudge.prepare(broken, {'group': 0, 'candidate': 0, 'corpus_mode': 'frozen'})
        self.assertIn('依赖不一致', str(caught.exception))

    def test_blocks_package_changed_after_freeze(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / '7.json').write_text(json.dumps({'package_sha256': 'changed'}), encoding='utf-8')
            with mock.patch.object(plan_module.packages, 'DATA_DIR', root):
                with self.assertRaises(LabError) as caught:
                    rejudge.prepare(parent_job(package_sha='frozen'),
                                    {'group': 0, 'candidate': 0, 'corpus_mode': 'frozen'})
        self.assertIn('依赖不一致', str(caught.exception))
        self.assertIn('被修改', str(caught.exception))

    def test_unknown_interface_is_blocked(self):
        with self.assertRaises(LabError) as caught:
            rejudge.prepare(parent_job(interface='mystery_driver'),
                            {'group': 0, 'candidate': 0, 'corpus_mode': 'frozen'})
        self.assertIn('未知或缺失的执行接口', str(caught.exception))

    def test_missing_interface_is_derived_from_the_package(self):
        with mock.patch.object(plan_module.packages, 'code_interface',
                               return_value='portable-json-functions-v1'):
            spec = rejudge.prepare(parent_job(interface=None),
                                   {'group': 0, 'candidate': 0, 'corpus_mode': 'frozen'})
        self.assertEqual(spec['frozen']['execution_path'], plan_module.PORTABLE)

    def test_gate_binding_on_another_corpus_is_blocked(self):
        plan = dict(DETERMINISTIC, binding={'qid': 7, 'language': 'python3',
                                            'cases_sha256': 'f' * 64, 'image': image_digest()})
        with self.assertRaises(LabError) as caught:
            rejudge.prepare(parent_job(interface='leetcode_method', native=plan),
                            {'group': 0, 'candidate': 0, 'corpus_mode': 'frozen'})
        self.assertIn('native_gate_binding_mismatch', str(caught.exception))

    def test_language_without_answer_evidence_is_blocked(self):
        source = parent_job()
        source['result']['groups'][0]['answer_evidence']['reference_languages'] = ['cpp']
        with self.assertRaises(LabError) as caught:
            rejudge.prepare(source, {'group': 0, 'candidate': 0, 'corpus_mode': 'frozen'})
        self.assertIn('缺少可用的独立答案依据', str(caught.exception))
        self.assertIn('没有参考执行记录', str(caught.exception))

    def test_blocks_bad_selection(self):
        for payload in ({'group': 9, 'candidate': 0}, {'group': 0, 'candidate': 9},
                        {'group': '0', 'candidate': 0}, {'group': 0, 'candidate': 0, 'corpus_mode': 'nope'}):
            with self.assertRaises(LabError):
                rejudge.prepare(parent_job(), payload)

    def test_blocks_retired_corpus(self):
        with mock.patch.object(rejudge, 'invalidations', lambda qid, digest: [{'reason': 'retired'}]):
            with self.assertRaises(LabError) as caught:
                rejudge.prepare(parent_job(), {'group': 0, 'candidate': 0, 'corpus_mode': 'frozen'})
        self.assertIn('失效', str(caught.exception))


class RunTest(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.store = Store(Path(self.directory.name) / 'lab.sqlite3')
        self.engine = type('Engine', (), {'store': self.store, 'events': {},
                                          'lock': threading.RLock(), 'image': 'sha256:' + 'a' * 64})()

    def tearDown(self):
        self.directory.cleanup()

    def _job(self, source=None):
        spec = rejudge.prepare(source or parent_job(), {'group': 0, 'candidate': 0, 'corpus_mode': 'frozen'})
        return self.store.create_job(rejudge.title_for(spec), spec)

    @staticmethod
    def verdict(status='Accepted', correct=5):
        return {'state': 'SUCCESS', 'ac_status': status, 'total_testcases': 5, 'total_correct': correct,
                'runtime': '1 ms', 'memory': '', 'version': 'full-corpus-json-v1',
                'cases_sha256': 'x', 'correctness_order': 'frozen_corpus_order', '_meta': {}}

    def test_uses_same_entry_and_releases_slot(self):
        job = self._job()
        self.engine.events[job['id']] = threading.Event()
        with mock.patch.object(rejudge, 'run_full', return_value=self.verdict()) as run_full:
            rejudge.run(self.engine, job['id'], threading.Event())
        self.assertEqual(len(run_full.call_args.args[3]), 5)
        self.assertIsNone(run_full.call_args.args[5])
        self.assertNotIn(job['id'], self.engine.events)
        payload = self.store.job(job['id'])['result']
        self.assertEqual(payload['model_calls'], 0)
        self.assertEqual(payload['executor']['path'], plan_module.PORTABLE)

    def test_native_plan_is_forwarded(self):
        job = self._job(parent_job(interface='leetcode_method', native=DETERMINISTIC))
        with mock.patch.object(rejudge, 'run_full', return_value=self.verdict()) as run_full:
            rejudge.run(self.engine, job['id'], threading.Event())
        self.assertEqual(run_full.call_args.args[5]['binding']['qid'], 7)
        self.assertEqual(self.store.job(job['id'])['result']['executor']['path'],
                         plan_module.DETERMINISTIC)

    def test_slot_released_after_failure_and_cancel(self):
        failing = self._job()
        self.engine.events[failing['id']] = threading.Event()
        with mock.patch.object(rejudge, 'run_full', side_effect=RuntimeError('sandbox down')):
            rejudge.run(self.engine, failing['id'], threading.Event())
        self.assertNotIn(failing['id'], self.engine.events)
        cancelling = self._job()
        self.engine.events[cancelling['id']] = threading.Event()
        event = threading.Event(); event.set()
        with mock.patch.object(rejudge, 'run_full') as run_full:
            rejudge.run(self.engine, cancelling['id'], event)
        run_full.assert_not_called()
        self.assertNotIn(cancelling['id'], self.engine.events)

    def test_invalidated_corpus_blocks_execution(self):
        job = self._job()
        with mock.patch.object(rejudge, 'invalidations', lambda qid, digest: [{'reason': 'retired'}]):
            rejudge.run(self.engine, job['id'], threading.Event())
        self.assertEqual(self.store.job(job['id'])['state'], 'failed')
        self.assertIn('失效', self.store.job(job['id'])['error'])

    def test_first_failure_recorded(self):
        job = self._job()
        with mock.patch.object(rejudge, 'run_full', return_value=self.verdict('Wrong Answer', 1)):
            rejudge.run(self.engine, job['id'], threading.Event())
        payload = self.store.job(job['id'])['result']
        self.assertEqual(payload['first_failure']['case'], 2)
        self.assertEqual(payload['first_failure']['expected'], 1)


class IdempotencyTest(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.store = Store(Path(self.directory.name) / 'lab.sqlite3')

    def tearDown(self):
        self.directory.cleanup()

    def _spec(self, interface='portable-json-functions-v1', native=None):
        return rejudge.prepare(parent_job(interface=interface, native=native),
                               {'group': 0, 'candidate': 0, 'corpus_mode': 'frozen'})

    def test_concurrent_requests_create_one_job(self):
        spec = self._spec()
        results, errors = [], []
        barrier = threading.Barrier(8)

        def worker():
            try:
                barrier.wait()
                results.append(self.store.create_job_once('rejudge', spec))
            except Exception as error:                              # noqa: BLE001
                errors.append(error)

        threads = [threading.Thread(target=worker) for _ in range(8)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        self.assertEqual(errors, [])
        self.assertEqual(len({job['id'] for job, _ in results}), 1)
        self.assertEqual(sum(1 for _, created in results if created), 1)

    def test_failed_job_does_not_own_the_key_forever(self):
        spec = self._spec()
        first, created = self.store.create_job_once('rejudge', spec)
        self.assertTrue(created)
        self.store.write_job(first['id'], state='failed', stage='x', error='boom')
        second, created_again = self.store.create_job_once('rejudge', spec)
        self.assertTrue(created_again, 'a failed attempt must not block a new round')
        self.assertNotEqual(first['id'], second['id'])
        self.assertNotEqual(second['spec']['request_key'], spec['request_key'])

    def test_soft_deleted_job_does_not_own_the_key_forever(self):
        spec = self._spec()
        first, _ = self.store.create_job_once('rejudge', spec)
        self.store.delete_job(first['id'])
        second, created_again = self.store.create_job_once('rejudge', spec)
        self.assertTrue(created_again)
        self.assertNotEqual(first['id'], second['id'])

    def test_completed_job_is_reused_not_repeated(self):
        spec = self._spec()
        first, _ = self.store.create_job_once('rejudge', spec)
        self.store.write_job(first['id'], state='completed', stage='done', result={})
        second, created_again = self.store.create_job_once('rejudge', spec)
        self.assertFalse(created_again)
        self.assertEqual(first['id'], second['id'])


if __name__ == '__main__':
    unittest.main()
