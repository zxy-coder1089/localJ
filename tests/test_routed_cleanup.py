import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from local.common import LANGS
from local.tools import gap_workflow as w
from local.tools.format_diagnostics import variant


class CleanupTests(unittest.TestCase):
    def test_performance_branch_refuses_nondeterministic_timeout(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);corpus=root/'corpus';(corpus/'2597').mkdir(parents=True)
            baseline=[{'args':{'nums':[1],'k':1},'expected':1}]
            raw=json.dumps(baseline).encode();(corpus/'2597/cases.json').write_bytes(raw)
            slot={'qid':2597,'model':'m','lang':'python3','cand':1,'task':'gen','leetcode':'Time Limit Exceeded'}
            task={'id':'target','slot':slot,'branch':'performance','status':'running'}
            job={'tasks':[task],'covered_slots':[slot],'skipped_slots':[]}
            args=SimpleNamespace(job=root/'job',seed=1,samples=1,publish=True)
            directory=args.job/'target';directory.mkdir(parents=True)
            found={'args':{'nums':[2,4,6],'k':2},'expected':4}
            ac={'identity':{},'result':{'ac_status':'Accepted'}}
            tle={'identity':{},'result':{'ac_status':'Time Limit Exceeded','total_correct':1}}
            with patch.object(w,'CORPUS',corpus),patch.object(w,'observe',side_effect=[ac,tle,ac,tle,ac,ac]),\
                 patch('local.gen_testcases.routed_inputs.generate',return_value=found['args']),\
                 patch('local.gen_testcases.differential.python_outputs',return_value=[4]),\
                 patch('local.gen_testcases.scale_expand.validate',return_value=([found],{})),\
                 patch('local.gen_testcases.validate.golden_one') as refs,\
                 patch('local.gen_testcases.corpus_io.publish_cases') as publish:
                self.assertEqual(w.repair_wa(task,job,directory,args)['status'],'unstable_timeout')
                refs.assert_not_called();publish.assert_not_called()
            self.assertEqual((corpus/'2597/cases.json').read_bytes(),raw)
    def test_cleanup_cannot_discard_negative_coverage_or_skip_references(self):
        for failure in ('regression','reference',None):
            with self.subTest(failure=failure),tempfile.TemporaryDirectory() as tmp:
                root=Path(tmp);corpus=root/'corpus';(corpus/'2332').mkdir(parents=True)
                invalid={'args':{'buses':[2],'passengers':[1],'capacity':1},'expected':0}
                valid={'args':{'buses':[2],'passengers':[2],'capacity':1},'expected':1}
                raw=json.dumps([invalid,valid]).encode();(corpus/'2332/cases.json').write_bytes(raw)
                slot={'qid':2332,'model':'m','lang':'python3','cand':1,'task':'gen','leetcode':'Wrong Answer'}
                entry={'qid':2332,'status':'pending'};job={'cleanups':[entry],'covered_slots':[slot]}
                args=SimpleNamespace(job=root/'job',publish=True)
                vr={'planned':1,'executed':1,'broken':0,'regressed':int(failure=='regression'),
                    'missing':0,'judge_error':0,'results':[{**slot,'identity':{}}]}
                refs=lambda q,lang,*a:{'lang':lang,'status_full':'Wrong Answer' if failure=='reference' and lang=='cpp' else 'Accepted','runtime_ms':1}
                with patch.object(w,'CORPUS',corpus),patch('local.gen_testcases.validate.golden_one',side_effect=refs),\
                     patch('local.gen_testcases.apply_found.verify_candidate',return_value=vr),\
                     patch('local.harness.identity.verification_identity',return_value={}),\
                     patch.object(w,'backup_database'),patch.object(w,'invalidate'),\
                     patch('local.gen_testcases.corpus_io.publish_cases') as publish:
                    if failure:
                        with self.assertRaises(ValueError):w.cleanup(entry,job,args)
                        publish.assert_not_called()
                    else:
                        self.assertEqual(w.cleanup(entry,job,args)['removed'],1)
                        self.assertEqual(publish.call_args.args[1],[valid])
                        self.assertEqual(json.loads((args.job/'job.json').read_bytes())['cleanups'][0]['status'],'publishing')
                self.assertEqual((corpus/'2332/cases.json').read_bytes(),raw)

    def test_format_variant_only_isolates_initial_whitespace(self):
        self.assertEqual(variant(' class Solution:\n    pass\n'),'class Solution:\n    pass\n')
        self.assertIsNone(variant('class Solution:\n    pass\n'))
        self.assertIsNone(variant(' class Solution:\npass\n'))
        self.assertIsNone(variant(' class Solution:\n    def f(:\n        pass\n'))

    def test_cleanup_addition_requires_independent_answer_dev_target_and_nonregression(self):
        for failure in ('holdout','oracle','regression','target',None):
            with self.subTest(failure=failure),tempfile.TemporaryDirectory() as tmp:
                root=Path(tmp);corpus=root/'corpus';(corpus/'2145').mkdir(parents=True)
                invalid={'args':{'differences':[0],'lower':1,'upper':0},'expected':0}
                valid={'args':{'differences':[0],'lower':0,'upper':0},'expected':1}
                raw=json.dumps([invalid,valid]).encode();(corpus/'2145/cases.json').write_bytes(raw)
                proposal={'qid':2145,'case':{'args':{'differences':[1],'lower':0,'upper':0},'expected':99}}
                inputs=root/'inputs';w.save(inputs/'2145.json',proposal)
                slot={'qid':2145,'model':'m','lang':'c','cand':1,'task':'gen','leetcode':'Runtime Error',
                      'eval_split':'holdout' if failure=='holdout' else 'dev'}
                entry={'qid':2145,'status':'pending'}
                job={'cleanups':[entry],'tasks':[{'slot':slot,'branch':'crash'}],'covered_slots':[slot]}
                args=SimpleNamespace(job=root/'job',publish=True,candidate_dir=inputs,cleanup_add_candidates=True)
                vr={'planned':1,'executed':1,'broken':0,'regressed':int(failure=='regression'),
                    'missing':0,'judge_error':0,'results':[{**slot,'identity':{},
                        'outcome':'same' if failure=='target' else 'fixed'}]}
                case={'args':proposal['case']['args'],'expected':0}
                refs=lambda q,lang,*a:{'lang':lang,'status_full':'Accepted','runtime_ms':1}
                with patch.object(w,'CORPUS',corpus),\
                     patch('local.gen_testcases.differential.python_outputs',return_value=[1 if failure=='oracle' else 0]),\
                     patch('local.gen_testcases.scale_expand.validate',return_value=([case],{})),\
                     patch('local.gen_testcases.validate.golden_one',side_effect=refs),\
                     patch('local.gen_testcases.apply_found.verify_candidate',return_value=vr),\
                     patch('local.harness.identity.verification_identity',return_value={}),\
                     patch.object(w,'backup_database'),patch.object(w,'invalidate'),\
                     patch('local.gen_testcases.corpus_io.publish_cases') as publish:
                    if failure:
                        with self.assertRaises(ValueError):w.cleanup(entry,job,args)
                        publish.assert_not_called()
                    else:
                        result=w.cleanup(entry,job,args)
                        self.assertEqual((result['removed'],result['added']),(1,1))
                        self.assertEqual(publish.call_args.args[1],[valid,case])
                        self.assertEqual(entry['publication']['added_candidate']['oracle']['status'],'verified')
                self.assertEqual((corpus/'2145/cases.json').read_bytes(),raw)


if __name__=='__main__':unittest.main()
