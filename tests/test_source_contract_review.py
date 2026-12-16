"""Known historical SQL defects cannot supply answers to new translations."""
from copy import deepcopy
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import patch

from local.lab import pipeline_jobs as pipeline,problem_packages as packages,workflow
from local.lab.behavior import sha
from local.lab.jobs import Engine,validate_spec
from local.lab.storage import Store


class SourceContractReviewTests(unittest.TestCase):
    def historical(self,qid):
        descriptor=deepcopy(packages.describe(qid))
        case=descriptor['official'][0]
        if qid==180:
            case['args']['tables']['Logs']['rows']=[[i,int(n)] for i,n in case['args']['tables']['Logs']['rows']]
            case['expected']['rows']=[[1]]
        else:
            case['expected']['columns']=case['expected']['columns'][:4]+['...']
            case['expected']['rows']=[row[:4]+['...'] for row in case['expected']['rows']]
        return descriptor

    def test_old_text_cells_are_rejected_without_coercing_the_snapshot(self):
        descriptor=self.historical(180);before=deepcopy(descriptor)
        with self.assertRaises(pipeline.SourceContractReviewError) as failure:
            pipeline.review_source_contract(180,descriptor)
        self.assertEqual(failure.exception.code,'source_contract_requires_review')
        self.assertEqual(before,descriptor)

    def test_old_numeric_text_answer_alone_is_rejected(self):
        descriptor=deepcopy(packages.describe(180));descriptor['official'][0]['expected']['rows']=[[1]]
        with self.assertRaisesRegex(pipeline.SourceContractReviewError,'TEXT'):
            pipeline.review_source_contract(180,descriptor)

    def test_pivot_ellipsis_is_rejected_even_when_visible_values_are_correct(self):
        with self.assertRaisesRegex(pipeline.SourceContractReviewError,'13'):
            pipeline.review_source_contract(1179,self.historical(1179))

    def test_corrected_contracts_pass_and_unrelated_frozen_formats_are_untouched(self):
        for qid in (180,1179):
            descriptor=packages.describe(qid);before=deepcopy(descriptor)
            pipeline.review_source_contract(qid,descriptor)
            self.assertEqual(before,descriptor)
        pipeline.review_source_contract(42,{'official':[{'args':{'original_format':True}}]})
        pipeline.review_source_contract(2877,{'official':[{'args':{'student_data':{'legacy':[]}}}]})

    def test_translation_retains_source_and_target_without_publishing_or_grading(self):
        for qid in (180,1179):
            with self.subTest(qid=qid),tempfile.TemporaryDirectory() as folder:
                store=Store(Path(folder)/'lab.db')
                profile=store.save_profile({'name':'fixture','model_name':'fixture','api_url':'http://localhost:1'})
                base={'workflow_version':workflow.VERSION,'qids':[qid],'model_ids':[profile['id']],
                      'languages':['python3'],'num_candidates':1,'auto_testcases':False,'metamorphic_checks':False}
                source=store.create_job('historical source',base)
                source_code='SELECT 1'
                frozen=workflow.contract_snapshot(qid,self.historical(qid))
                group={'qid':qid,'language':'sqlite','model_id':profile['id'],'model_name':'fixture',
                       'interface':'sqlite','input_contract':frozen,
                       'candidates':[{'id':'source','index':1,'code':source_code,'code_sha256':sha(source_code),
                                      'generation_state':'succeeded','finish_reason':'stop'}]}
                store.write_job(source['id'],state='completed',result={'groups':[group]})
                source_before=store.job(source['id'])
                spec=validate_spec({**base,'task':'trans','source_mode':'candidate','source_language':'sqlite',
                    'source_candidates':{str(qid):{'job_id':source['id'],'candidate_id':'source'}}},store)
                target=store.create_job('translate old source',spec);engine=Engine(store)
                try:
                    with (patch.object(pipeline,'generate',return_value={'code':'def solve(data): return {}','raw':'fixture','finish_reason':'stop'}) as generated,
                          patch.object(packages,'build') as build,
                          patch.object(pipeline,'image_digest') as image):
                        engine.start(target['id']);deadline=time.monotonic()+5
                        while store.job(target['id'])['state'] in ('queued','generating','evaluating') and time.monotonic()<deadline:time.sleep(.01)
                        engine.close()
                        generated.assert_called_once();build.assert_not_called();image.assert_not_called()
                finally:engine.close()
                result=store.job(target['id'])['result'];translated=result['groups'][0]
                self.assertEqual(store.job(target['id'])['state'],'failed')
                self.assertEqual(result['failures'][0]['code'],'source_contract_requires_review')
                self.assertEqual(result['failures'][0]['phase'],'source_contract_review')
                self.assertEqual(result['testcase_workflow']['state'],'failed')
                self.assertEqual(translated['source_code'],source_code)
                self.assertEqual(translated['input_contract'],frozen)
                self.assertEqual(translated['candidates'][0]['generation_state'],'succeeded')
                self.assertEqual(translated['candidates'][0]['code'],'def solve(data): return {}')
                self.assertIsNone(translated['candidates'][0].get('corpus_verdict'))
                self.assertEqual(store.job(source['id']),source_before)


if __name__=='__main__':unittest.main()
