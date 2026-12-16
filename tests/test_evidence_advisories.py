from copy import deepcopy
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from local.lab import evidence_advisories as advice
from local.lab.behavior import sha


class AdvisoryTests(unittest.TestCase):
    def test_execution_notice_requires_the_exact_source_and_executor(self):
        corpus=[{'args':{'x':1},'expected':1}]
        issue={'id':'test','qid':1341,'language':'mysql','cases_sha256':sha(corpus),'code_sha256':'a'*64,'executor_sha256':'b'*64}
        job={'result':{'inputs':[{'qid':1341,'full_corpus':corpus}],
            'groups':[{'qid':1341,'language':'mysql','candidates':[{'code_sha256':'a'*64,'full_execution_evidence':{'execution_environment':{'executor_sha256':'b'*64}}}]}]}}
        before=deepcopy(job)
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/'issues.json';path.write_text(json.dumps({'version':1,'issues':[issue]}),encoding='utf8')
            with patch.object(advice,'DATA_FILE',path):
                self.assertEqual(advice.for_job(job)[0]['status'],'invalidated_execution')
                self.assertEqual(job,before)
                changed=deepcopy(job);changed['result']['groups'][0]['candidates'][0]['full_execution_evidence']['execution_environment']['executor_sha256']='c'*64
                self.assertEqual(advice.for_job(changed),[])
                changed=deepcopy(job);changed['result']['groups'][0]['candidates'][0]['code_sha256']='c'*64
                self.assertEqual(advice.for_job(changed),[])

    def test_notices_bind_to_exact_question_and_corpus_without_mutation(self):
        corpus=[{'args':{'x':1},'expected':2}]
        job={'result':{'inputs':[{'qid':602,'full_corpus':corpus}],'groups':[{'qid':602,'candidates':[]} ]}}
        before=deepcopy(job)
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/'issues.json';path.write_text(json.dumps({'version':1,'issues':[{'id':'test','qid':602,'cases_sha256':sha(corpus),'reason_code':'main_unique_maximum_violated'}]}),encoding='utf8')
            with patch.object(advice,'DATA_FILE',path):
                notes=advice.for_job(job)
                self.assertEqual(len(notes),1);self.assertTrue(notes[0]['stored_result_unchanged'])
                self.assertEqual(job,before)
                changed=deepcopy(job);changed['result']['inputs'][0]['full_corpus'][0]['args']['x']=3
                self.assertEqual(advice.for_job(changed),[])
                changed=deepcopy(job);changed['result']['inputs'][0]['qid']=601
                self.assertEqual(advice.for_job(changed),[])


if __name__=='__main__':unittest.main()
