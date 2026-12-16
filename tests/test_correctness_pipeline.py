"""New full grading must override old acceptance without polluting U or history."""
import json
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import patch
from local.tests.test_lab import StorageFixture, value
from local.tests.test_testcase_workflow import proposals,response,accepted
from local.lab.jobs import Engine
from local.lab import testcase_workflow as flow, correctness_audit as audit
from local.lab import audited_judging as grading
from local.lab.behavior import sha
from local.lab.metrics import analyze
from local.lab.storage import Store
from local.tools import verify_judge_correctness as cli
from contextlib import nullcontext


class PipelineTests(StorageFixture,unittest.TestCase):
    def execute(self, failure=False):
        job=self.store.create_job('audited test',self.spec())
        engine=Engine(self.store)
        def full(path,cases,**kw):
            if failure:raise ValueError('full execution incomplete')
            return {'state':'SUCCESS','ac_status':'Wrong Answer','total_testcases':len(cases),'total_correct':0,
                    'runtime':'1 ms','memory':'1 MB','version':grading.VERSION,'cases_sha256':sha(cases),
                    'correctness_order':'frozen_corpus_order','_meta':{}}
        def verdict(*a,**kw):
            n=len(kw['cases_override'])
            return {'state':'SUCCESS','ac_status':'Accepted','total_testcases':n,'total_correct':n,
                    '_meta':{},'runtime':'1 ms','memory':'1 MB'}
        with (patch('local.lab.jobs.docker_available',return_value=(True,'ok')),
              patch('local.lab.jobs.image_digest',return_value='sha256:'+'a'*64),
              patch('local.lab.jobs.generate',return_value={'raw':'code','code':'code','finish_reason':'stop'}),
              patch('local.lab.jobs.observe',return_value=value(1)),
              patch('local.lab.jobs.judge_one',side_effect=verdict),
              patch('local.lab.jobs.probe_verdict',side_effect=lambda q,c,o:{'state':'SUCCESS','ac_status':'Accepted','total_testcases':len(c),'total_correct':len(c)}),
              patch.object(audit,'evidence',return_value={'state':'verified','profile_version':grading.VERSION}),
              patch.object(grading,'run',side_effect=full) as run):
            engine.start(job['id'])
            deadline=time.monotonic()+5
            while self.store.job(job['id'])['state'] not in ('completed','failed','cancelled') and time.monotonic()<deadline:
                time.sleep(.01)
            engine.close()
            stored=self.store.job(job['id'])
        return stored,run

    def test_fresh_full_verdict_overrides_combined_ac_and_preserves_behavior(self):
        job,run=self.execute()
        self.assertEqual(job['state'],'completed')
        group=job['result']['groups'][0]
        self.assertEqual(group['local_pass_rate'],0)
        self.assertEqual(group['metrics']['uncertainty'],0)
        self.assertEqual(group['metrics'],analyze(group['candidates']))
        self.assertEqual(group['selection_advice']['state'],'abstained')
        frozen=job['result']['inputs'][0]['full_corpus']
        self.assertEqual(run.call_args.args[1],frozen)
        for c in group['candidates']:
            self.assertEqual(c['legacy_corpus_verdict']['ac_status'],'Accepted')
            self.assertEqual(c['corpus_verdict']['version'],grading.VERSION)
            self.assertEqual(c['corpus_verdict']['cases_sha256'],sha(frozen))

    def test_incomplete_fresh_execution_does_not_leave_an_accepted_primary_verdict(self):
        job,_=self.execute(failure=True)
        self.assertEqual(job['state'],'failed')
        self.assertEqual(job['result']['failure']['phase'],'full_corpus')
        c=job['result']['groups'][0]['candidates'][0]
        self.assertNotIn('corpus_verdict',c)
        self.assertNotIn('corpus_passed',c)
        self.assertEqual(c['legacy_corpus_verdict']['ac_status'],'Accepted')


class PublicationTests(unittest.TestCase):
    def test_read_only_audit_retains_matching_activation(self):
        row={'qid':20,'passed':True}
        with patch.object(audit,'receipt',return_value={'promoted':True}),patch.object(audit,'save_receipt') as save:
            cli.record_audit(row,[],'image')
            save.assert_called_once_with(row,promoted=True)
        with patch.object(audit,'receipt',return_value=None),patch.object(audit,'save_receipt') as save:
            cli.record_audit(row,[],'image')
            save.assert_called_once_with(row,promoted=False)

    def test_repair_failure_and_concurrent_change_never_publish(self):
        old={'cases':[],'generated_cases':[],'languages':['python3','cpp'],'cases_sha256':'old'}
        row={'fixtures':[{'role':'incorrect','state':'survived','non_equivalent_verified':True,'witness':{'s':'('}}]}
        with patch.object(cli,'read_bundle',return_value=old),patch.object(audit,'audit',return_value={'passed':False}),patch.object(cli,'save') as save:
            with self.assertRaisesRegex(ValueError,'not published'):cli.repair(20,row,'image','cache')
            self.assertTrue(all(c.args[0].parent.name=='repair_attempts' for c in save.call_args_list))
        def accepted_full(path,cases,**kwargs):
            return {'state':'SUCCESS','ac_status':'Accepted','total_testcases':len(cases),'total_correct':len(cases),
                    'runtime':'1 ms','memory':'1 MB','version':grading.VERSION,'cases_sha256':sha(cases),'correctness_order':'frozen_corpus_order'}
        with (patch.object(cli,'read_bundle',side_effect=[old,{**old,'cases_sha256':'changed'}]),
              patch.object(audit,'audit',return_value={'passed':True}),
              patch.object(grading,'run',side_effect=accepted_full),patch.object(cli,'lock',return_value=nullcontext()),
              patch.object(cli,'save') as save):
            with self.assertRaisesRegex(ValueError,'changed during repair'):cli.repair(20,row,'image','cache')
            self.assertTrue(all(c.args[0].parent.name=='repair_attempts' for c in save.call_args_list))

    def test_functional_gate_failure_preserves_old_corpus_and_resume_rechecks(self):
        with tempfile.TemporaryDirectory() as tmp:
            directory=Path(tmp)
            profile={'id':'fixture','name':'fixture','model_name':'fixture','api_url':'http://localhost:1'}
            with patch.object(flow,'generate',return_value=response(proposals(2,8))),patch.object(flow,'judge_one',side_effect=accepted):
                old=flow.build(20,profile,12,['python3','cpp'],'sha256:fixture',data_dir=directory)
            before=(directory/'20.json').read_bytes()
            with (patch.object(flow,'generate',return_value=response(proposals(8,12))),
                  patch.object(flow,'judge_one',side_effect=accepted),
                  patch.object(audit,'receipt',return_value={'passed':True,'promoted':True}),
                  patch.object(audit,'audit',return_value={'passed':False,'report_sha256':'failed-evidence'}),
                  patch.object(audit,'save_receipt') as save_receipt):
                with self.assertRaisesRegex(ValueError,'门禁'):
                    flow.build(20,profile,20,['python3','cpp'],'sha256:fixture',data_dir=directory)
                save_receipt.assert_not_called()
            self.assertEqual((directory/'20.json').read_bytes(),before)
            self.assertEqual(json.loads((directory/'functional_reports/20-failed-evidence.json').read_text())['passed'],False)
            self.assertTrue((directory/'pending/20.json').exists())
            with (patch.object(flow,'generate') as generator,
                  patch.object(flow,'judge_one',side_effect=accepted),
                  patch.object(audit,'receipt',return_value={'passed':True,'promoted':True}),
                  patch.object(audit,'audit',return_value={'passed':True,'report_sha256':'verified'}),
                  patch.object(audit,'save_receipt') as save_receipt):
                new=flow.build(20,profile,20,['python3','cpp'],'sha256:fixture',data_dir=directory)
                generator.assert_not_called()
                save_receipt.assert_called_once()
                self.assertEqual(new['functional_report_sha256'],'verified')
                self.assertNotEqual(new['cases_sha256'],old['cases_sha256'])


if __name__=='__main__':unittest.main()
