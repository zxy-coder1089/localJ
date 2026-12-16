"""Resume: frozen judging-only recovery, entry fidelity, blocking rules, lifecycle."""
from pathlib import Path
import json
import tempfile
import threading
import unittest
from unittest import mock

from local.harness.identity import image_digest
from local.lab import execution_plan as plan_module
from local.lab import resume
from local.lab.behavior import sha
from local.lab.storage import LabError, Store


def cases(count=5):
    return [{'args': {'x': i}, 'expected': i} for i in range(count)]


def parent(*, state='failed', code='def solve(x):\n    return x\n', finish='stop',
           native=None, interface='portable-json-functions-v1', gen_state='succeeded', tamper_hash=False,
           no_inputs=False, contract='source-io-contract-v1', snapshot_contract=None,
           package_sha=''):
    rows = cases()
    group = {
        'qid': 7, 'language': 'python3', 'model_id': 'm1', 'model_name': 'Model',
        'interface': interface, 'input_contract': {'version': contract}, 'candidates': [{
            'id': 'c1', 'index': 1, 'code': code,
            'code_sha256': 'deadbeef' if tamper_hash else sha(code),
            'generation_state': gen_state, 'finish_reason': finish,
        }],
        'answer_evidence': {'evidence_level': 'executed_oracle_agreement',
                            'reference_languages': ['python3'],
                            'limitations': ['finite_tests_not_proof']},
    }
    if native is not None:
        native = dict(native)
        binding = {'qid': 7, 'language': 'python3',
                   'cases_sha256': sha(rows), 'image': image_digest()}
        binding.update(native.get('binding') or {})
        native['binding'] = binding
        group['native_adapter'] = native
    entry = {'qid': 7, 'full_corpus': rows, 'comparison': {'mode': 'ordered'},
             'validation_sha256': 'v' * 64,
             'input_contract': {'version': snapshot_contract or contract}}
    if package_sha:
        entry['package_sha256'] = package_sha
    return {'id': 'parent-1', 'title': 'parent', 'state': state,
            'spec': {'qids': [7], 'model_ids': ['m1'], 'languages': ['python3'],
                     'num_candidates': 1, 'probe_count': 2, 'probe_strategy': 'balanced',
                     'auto_testcases': True},
            'result': {'groups': [group], 'inputs': [] if no_inputs else [entry]}}


DETERMINISTIC = {'kind': 'deterministic', 'binding': {'qid': 7, 'language': 'python3'}, 'passed': True}
BRIDGE = {'kind': 'bridge', 'prefix': 'PRE', 'suffix': 'POST', 'adapter_sha256': 'a' * 64,
          'reference_sha256': 'r' * 64, 'passed': True}


class PrepareTest(unittest.TestCase):
    def test_reuses_code_and_corpus_with_zero_model(self):
        spec, summary = resume.prepare(parent(), {})
        self.assertEqual(spec['kind'], 'resume')
        self.assertEqual(spec['model_ids'], [])
        self.assertEqual(summary['model_calls_expected'], 0)
        self.assertEqual(summary['reused_candidates'], 1)
        self.assertEqual(spec['resume_plan'][0]['execution_path'], plan_module.PORTABLE)
        self.assertEqual(spec['resume_plan'][0]['corpus_sha256'], sha(cases()))
        self.assertEqual(spec['resume_plan'][0]['candidates'][0]['id'], 'c1')
        self.assertEqual(spec['resume_executor']['image'][:7], 'sha256:')

    def test_auto_testcases_is_not_a_blocker(self):
        spec, _ = resume.prepare(parent(), {})
        self.assertEqual(spec['model_budget']['state'], 'zero_model')

    def test_rejects_non_recoverable_state(self):
        with self.assertRaises(LabError) as caught:
            resume.prepare(parent(state='completed'), {})
        self.assertIn('只有失败、取消或中断', str(caught.exception))

    def test_blocks_without_corpus_snapshot(self):
        with self.assertRaises(LabError) as caught:
            resume.prepare(parent(no_inputs=True), {})
        self.assertIn('冻结语料快照缺失', str(caught.exception))

    def test_blocks_incomplete_or_tampered_code(self):
        for kwargs, needle in (({'finish': 'length'}, '截断'), ({'tamper_hash': True}, '哈希'),
                               ({'gen_state': 'failed'}, '生成未完成')):
            with self.assertRaises(LabError) as caught:
                resume.prepare(parent(**kwargs), {})
            self.assertIn(needle, str(caught.exception))

    def test_missing_native_plan_is_blocked_not_downgraded(self):
        with self.assertRaises(LabError) as caught:
            resume.prepare(parent(interface='leetcode_method'), {})
        message = str(caught.exception)
        self.assertIn('missing_native_plan', message)
        self.assertIn('不默认改用 portable', message)

    def test_deterministic_plan_is_reused(self):
        spec, _ = resume.prepare(parent(interface='leetcode_method', native=DETERMINISTIC), {})
        self.assertEqual(spec['resume_plan'][0]['execution_path'], plan_module.DETERMINISTIC)
        self.assertEqual(spec['resume_plan'][0]['native_plan']['binding']['qid'], 7)

    def test_bridge_without_reference_is_blocked(self):
        with mock.patch.object(plan_module, 'restore_reference', return_value=None):
            with self.assertRaises(LabError) as caught:
                resume.prepare(parent(interface='leetcode_method', native=BRIDGE), {})
        self.assertIn('bridge_dependency_missing', str(caught.exception))

    def test_blocks_contract_mismatch(self):
        with self.assertRaises(LabError) as caught:
            resume.prepare(parent(contract='a', snapshot_contract='b'), {})
        self.assertIn('依赖不一致', str(caught.exception))

    def test_blocks_package_changed_after_freeze(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / '7.json').write_text(json.dumps({'package_sha256': 'changed'}), encoding='utf-8')
            with mock.patch.object(plan_module.packages, 'DATA_DIR', root):
                with self.assertRaises(LabError) as caught:
                    resume.prepare(parent(package_sha='frozen'), {})
        self.assertIn('被修改', str(caught.exception))

    def test_unknown_interface_is_blocked(self):
        with self.assertRaises(LabError) as caught:
            resume.prepare(parent(interface='mystery_driver'), {})
        self.assertIn('未知或缺失的执行接口', str(caught.exception))

    def test_language_without_answer_evidence_is_blocked(self):
        source = parent()
        source['result']['groups'][0]['answer_evidence']['reference_languages'] = ['cpp']
        with self.assertRaises(LabError) as caught:
            resume.prepare(source, {})
        self.assertIn('缺少可用的独立答案依据', str(caught.exception))

    def test_blocks_invalidated_corpus(self):
        with mock.patch.object(resume, 'invalidations', lambda qid, digest: [{'reason': 'retired'}]):
            with self.assertRaises(LabError) as caught:
                resume.prepare(parent(), {})
        self.assertIn('失效', str(caught.exception))

    def test_request_key_is_stable_and_executor_bound(self):
        first, _ = resume.prepare(parent(), {})
        second, _ = resume.prepare(parent(), {})
        self.assertEqual(first['request_key'], second['request_key'])
        other, _ = resume.prepare(parent(code='def solve(x):\n    return x + 1\n'), {})
        self.assertNotEqual(first['request_key'], other['request_key'])


class RunTest(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.store = Store(Path(self.directory.name) / 'lab.sqlite3')
        self.engine = type('Engine', (), {'store': self.store, 'events': {},
                                          'lock': threading.RLock(), 'image': 'sha256:' + 'a' * 64})()

    def tearDown(self):
        self.directory.cleanup()

    def _install(self, source=None):
        source = source or parent()
        created = self.store.create_job(source['title'], source['spec'])
        with self.store.connect() as con:
            con.execute('UPDATE jobs SET state=?, result=? WHERE id=?',
                        (source['state'], json.dumps(source['result']), created['id']))
        self.parent_id = created['id']
        return self.store.job(created['id'])

    def _job(self, source=None):
        stored = self._install(source)
        spec, summary = resume.prepare(stored, {})
        return self.store.create_job(resume.title_for(spec, summary), spec)

    @staticmethod
    def verdict(status='Accepted'):
        return {'state': 'SUCCESS', 'ac_status': status, 'total_testcases': 5, 'total_correct': 5,
                'runtime': '1 ms', 'memory': '', 'version': 'full-corpus-json-v1',
                'cases_sha256': 'x', 'correctness_order': 'frozen_corpus_order', '_meta': {}}

    def test_runs_from_frozen_evidence_and_releases_slot(self):
        job = self._job()
        self.engine.events[job['id']] = threading.Event()
        with mock.patch.object(resume, 'run_observe', return_value=[]), \
             mock.patch.object(resume, 'run_full', return_value=self.verdict()):
            resume.run(self.engine, job['id'], threading.Event())
        done = self.store.job(job['id'])
        self.assertEqual(done['state'], 'completed', done.get('error'))
        self.assertEqual(done['result']['model_calls'], 0)
        self.assertEqual(done['result']['resumed_from'], self.parent_id)
        self.assertNotIn(job['id'], self.engine.events)

    def test_output_keeps_identity_and_full_corpus(self):
        # A resumed job must itself be rejudgeable/translatable, so the snapshot
        # and the candidate id have to survive.
        job = self._job()
        with mock.patch.object(resume, 'run_observe', return_value=[]), \
             mock.patch.object(resume, 'run_full', return_value=self.verdict()):
            resume.run(self.engine, job['id'], threading.Event())
        payload = self.store.job(job['id'])['result']
        entry = payload['inputs'][0]
        self.assertEqual(len(entry['full_corpus']), 5)
        self.assertIn('comparison', entry)
        self.assertIn('input_contract', entry)
        candidate = payload['groups'][0]['candidates'][0]
        self.assertEqual(candidate['id'], 'c1')
        self.assertEqual(candidate['source_candidate_id'], 'c1')
        self.assertEqual(candidate['generation']['resume'], 'reused_complete_code')

    def test_corpus_change_between_prepare_and_run_blocks(self):
        job = self._job()
        spec = self.store.job(job['id'])['spec']
        spec['resume_plan'][0]['corpus_sha256'] = 'f' * 64
        with self.store.connect() as con:
            con.execute('UPDATE jobs SET spec=? WHERE id=?', (json.dumps(spec), job['id']))
        resume.run(self.engine, job['id'], threading.Event())
        done = self.store.job(job['id'])
        self.assertEqual(done['state'], 'failed')
        self.assertIn('变化', done['error'])

    def test_cancellation_before_start(self):
        job = self._job()
        event = threading.Event(); event.set()
        resume.run(self.engine, job['id'], event)
        self.assertEqual(self.store.job(job['id'])['state'], 'cancelled')
        self.assertNotIn(job['id'], self.engine.events)

    def test_duplicate_request_reuses_one_job(self):
        stored = self._install()
        spec, summary = resume.prepare(stored, {})
        first, created = self.store.create_job_once(resume.title_for(spec, summary), spec)
        self.assertTrue(created)
        second, created_again = self.store.create_job_once(resume.title_for(spec, summary), spec)
        self.assertFalse(created_again)
        self.assertEqual(first['id'], second['id'])


if __name__ == '__main__':
    unittest.main()
