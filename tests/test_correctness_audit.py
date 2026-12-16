"""Evidence must establish functional faults, not count arbitrary non-AC runs."""
from copy import deepcopy
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from local.lab import audited_judging as grading, correctness_audit as audit
from local.lab import input_contracts as contracts
from local.lab.behavior import sha
from local.lab.correctness_assets import fixtures, BASE
from local.lab.selection import exclusions


def result(n=1,status='Accepted',meta=None):
    return {'state':'SUCCESS','ac_status':status,'total_testcases':n,'total_correct':n if status=='Accepted' else 0,
            'runtime':'1 ms','memory':'1 MB','_meta':meta or {}}


class FixtureTests(unittest.TestCase):
    def test_all_python_faults_have_actual_legal_distinguishing_witnesses(self):
        wrong=correct=0
        for qid in contracts.QIDS:
            assets=fixtures(qid)
            witnesses=[f['witness'] for f in assets if f['role']=='incorrect']
            for asset in assets:
                self.assertEqual(asset['code_sha256'],sha(asset['code']))
                if asset['language']!='python3':continue
                namespace={};exec(asset['code'],namespace)
                method=getattr(namespace['Solution'](),BASE[qid][0])
                inputs=witnesses if asset['role']=='correct' else [asset['witness']]
                for args in inputs:
                    self.assertTrue(contracts.valid(qid,args))
                    actual=method(**deepcopy(args));expected=contracts.answer(qid,args)
                    if asset['role']=='correct':self.assertEqual(actual,expected,(qid,asset['id'],args))
                    else:self.assertNotEqual(actual,expected,(qid,asset['id'],args))
                wrong+=asset['role']=='incorrect';correct+=asset['role']=='correct'
        self.assertEqual((wrong,correct),(30,30))
        self.assertEqual(sum(len(fixtures(q)) for q in contracts.QIDS),120)

    def test_oracle_scope_is_not_silently_relaxed(self):
        cases=[{'args':{'s':'a'*2001},'expected':1}]
        self.assertEqual(audit.checked_cases(3,cases),{'oracle_checked':0,'outside_oracle_scope':1})
        with self.assertRaises(ValueError):audit.checked_cases(20,[{'args':{'s':'abc'},'expected':False}])
        with self.assertRaises(ValueError):audit.checked_cases(20,[{'args':{'s':'()'},'expected':False}])
        self.assertEqual(audit.scope(1014)['oracle_limit']['max_length'],1000)


class FullExecutionTests(unittest.TestCase):
    def test_complete_execution_has_version_and_frozen_corpus_order(self):
        cases=[{'args':{'s':'()'},'expected':True}]
        with patch.object(grading.judging,'judge_one',return_value=result()) as run:
            out=grading.run(Path('20_Python3_1.txt'),cases)
        self.assertEqual(out['version'],grading.VERSION)
        self.assertEqual(out['cases_sha256'],sha(cases))
        self.assertEqual(run.call_args.kwargs['cases_override'],cases)
        self.assertEqual(run.call_args.kwargs['run_timeout_s'],5)

    def test_incomplete_dropped_unfinished_asan_and_invalid_counts_cannot_accept(self):
        invalid=[{**result(),'state':'INCOMPLETE'},result(meta={'dropped_unrepresentable':1}),
                 result(meta={'asan_required':True,'asan_status':'timeout'}),
                 {**result(),'total_correct':0},{**result(),'total_testcases':0}]
        for r in invalid:
            with self.subTest(result=r),patch.object(grading.judging,'judge_one',return_value=r):
                with self.assertRaises(ValueError):grading.run(Path('20_Python3_1.txt'),[{'args':{},'expected':0}])

    def test_infrastructure_failure_is_not_a_wrong_answer(self):
        from local.harness.runner import InfrastructureError
        with patch.object(grading.judging,'judge_one',side_effect=InfrastructureError('offline')):
            with self.assertRaises(InfrastructureError):grading.run(Path('20_Python3_1.txt'),[{'args':{},'expected':0}])

    def test_cpp_cannot_accept_missing_or_disabled_asan(self):
        with patch.object(grading.judging,'judge_one',return_value=result()):
            with self.assertRaises(ValueError):grading.run(Path('20_C++_1.txt'),[{'args':{},'expected':0}])
        with patch.object(grading.judging.legacy,'ASAN_CONFIRM',False):
            with self.assertRaises(ValueError):grading.run(Path('20_C++_1.txt'),[{'args':{},'expected':0}])

    def test_cancellation_before_and_after_execution_cannot_publish_a_verdict(self):
        for calls in ([RuntimeError('cancelled')],[None,RuntimeError('cancelled')]):
            with patch.object(grading.judging,'judge_one',return_value=result()):
                with self.assertRaisesRegex(RuntimeError,'cancelled'):
                    grading.run(Path('20_Python3_1.txt'),[{'args':{},'expected':0}],check_cancel=unittest.mock.Mock(side_effect=calls))

    def test_failed_fresh_execution_excludes_previously_passing_candidate(self):
        code='code';c={'code':code,'code_sha256':sha(code),'verdict':result(), 'validation_passed':True,
                     'outcomes':[{'kind':'value'}], 'corpus_verdict':{**result(status='Wrong Answer'),'version':grading.VERSION}}
        self.assertIn('full_execution_failed',exclusions(c,1,1))


class ReceiptTests(unittest.TestCase):
    def test_snapshot_binds_inputs_sources_and_activation_without_modifying_history(self):
        cases=[{'args':{'s':'()'},'expected':True}]
        with tempfile.TemporaryDirectory() as folder:
            row={'version':audit.VERSION,'qid':20,'binding':audit.binding(20,cases,['python3','cpp'],'sha256:test'),
                 'passed':True,'summary':{},'scope':audit.scope(20)}
            audit.save_receipt(row,promoted=True,data_dir=folder)
            self.assertTrue(audit.receipt(20,cases,data_dir=folder)['promoted'])
            self.assertIsNone(audit.receipt(20,cases+[cases[0]],data_dir=folder))
            self.assertIsNone(audit.receipt(20,cases,'changed',data_dir=folder))
            with patch.object(contracts,'fingerprint',return_value='changed'):
                self.assertIsNone(audit.receipt(20,cases,data_dir=folder))
            p=Path(folder)/'20.json';tampered=json.loads(p.read_text());tampered['passed']=False;p.write_text(json.dumps(tampered))
            self.assertIsNone(audit.receipt(20,cases,data_dir=folder))

    def test_compilation_failure_is_not_a_verified_functional_mutant(self):
        assets={f['code_sha256']:f for f in fixtures(20)}
        def execute(q,l,code,cases,image,cache,cancel):
            asset=assets.get(sha(code))
            if asset and asset['role']=='incorrect':
                r=result(len(cases),'Compile Error')
            else:r=result(len(cases))
            return {**r,'version':grading.VERSION,'cases_sha256':sha(cases),'correctness_order':'frozen_corpus_order'}
        with patch.object(audit,'_execute',side_effect=execute):
            row=audit.audit(20,[{'args':{'s':'()'},'expected':True}],['python3','cpp'],'sha256:test',cache_dir='unused')
        self.assertFalse(row['passed'])
        self.assertEqual(row['summary']['verified_non_equivalent'],0)
        self.assertIsNone(row['summary']['detection_rate'])
        self.assertEqual(row['summary']['pending'],4)


if __name__=='__main__':unittest.main()
