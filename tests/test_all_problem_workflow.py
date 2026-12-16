"""Generation admission, actual generated-source lineage and fail-closed grading."""
from copy import deepcopy
import json
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import patch

from local.lab import workflow,problem_io,problem_packages as packages,portable_drivers,portable_judging as grading,pipeline_jobs,native_adapters
from local.lab.behavior import sha
from local.lab.jobs import Engine,validate_spec
from local.lab.storage import Store,LabError


class WorkflowTests(unittest.TestCase):
    def setUp(self):
        from local.harness import runner
        self.addCleanup(setattr,runner,'DOCKER_IMAGE',runner.DOCKER_IMAGE)
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.store=Store(Path(self.tmp.name)/'lab.db')
        self.profile=self.store.save_profile({'name':'test','model_name':'fixture','api_url':'http://localhost:1'})
        self.spec={'workflow_version':workflow.VERSION,'qids':[42],'model_ids':[self.profile['id']],
                   'languages':['python3'],'num_candidates':1,'auto_testcases':False,'metamorphic_checks':False}

    def source(self):
        job=self.store.create_job('actual source',self.spec)
        group={'qid':42,'language':'python3','model_id':self.profile['id'],'model_name':'test','interface':portable_drivers.VERSION,
               'candidates':[{'id':'source-candidate','index':1,'code':'def solve(data): return 7','code_sha256':sha('def solve(data): return 7'),
                              'generation_state':'succeeded','finish_reason':'stop'}]}
        self.store.write_job(job['id'],state='completed',result={'groups':[group]})
        return job,group

    def finish(self,engine,ident):
        deadline=time.monotonic()+5
        while self.store.job(ident)['state'] in ('queued','generating','evaluating') and time.monotonic()<deadline:time.sleep(.01)
        engine.close()

    def test_every_catalog_problem_can_create_generation_without_test_corpus_or_template(self):
        rows=json.loads(workflow.INDEX.read_text(encoding='utf8'))
        self.assertEqual(len(rows),2944)
        for row in rows:
            with self.subTest(qid=row['qid']):
                result=validate_spec({**self.spec,'qids':[row['qid']]},self.store)
                self.assertEqual(result['qids'],[row['qid']])
        with self.assertRaises(LabError):validate_spec({**self.spec,'qids':[999999]},self.store)

    def test_saved_candidate_is_frozen_and_survives_parent_deletion(self):
        job,group=self.source()
        spec=validate_spec({**self.spec,'task':'trans','source_mode':'candidate','source_language':'python3',
                            'languages':['cpp'],'source_candidates':{'42':{'job_id':job['id'],'candidate_id':'source-candidate'}}},self.store)
        self.assertEqual(spec['source_snapshots']['42']['code'],group['candidates'][0]['code'])
        self.store.delete_job(job['id'])
        self.assertEqual(validate_spec(spec,self.store,trusted_snapshots=True)['source_snapshots'],spec['source_snapshots'])
        with self.assertRaises(LabError):validate_spec(spec,self.store)
        damaged=deepcopy(spec);damaged['source_snapshots']['42']['code']='tampered'
        with self.assertRaises(LabError):validate_spec(damaged,self.store,trusted_snapshots=True)

    def test_wrong_problem_language_truncation_and_forged_snapshot_are_rejected(self):
        job,group=self.source();choice={'job_id':job['id'],'candidate_id':'source-candidate'}
        for qid,language in ((3,'python3'),(42,'cpp')):
            with self.assertRaises(LabError):workflow.resolve_source(self.store,choice,qid,language)
        group['candidates'][0]['finish_reason']='length'
        self.store.write_job(job['id'],result={'groups':[group]})
        self.assertEqual(workflow.sources(self.store,42,'python3'),[])
        with self.assertRaises(LabError):workflow.resolve_source(self.store,choice,42,'python3')

    def test_generation_is_retained_when_independent_judging_is_unavailable(self):
        spec=validate_spec(self.spec,self.store);job=self.store.create_job('retained',spec);engine=Engine(self.store)
        descriptor={'qid':42,'official':[{'args':{'height':[1,0,1]},'expected':1}],'comparison':{'mode':'ordered'},'kind':'algorithm','interface_note':'json'}
        with (patch.object(packages,'describe',return_value=descriptor),
              patch.object(pipeline_jobs,'generate',return_value={'code':'def solve(data): return 1','raw':'code','finish_reason':'stop'}),
              patch.object(pipeline_jobs,'image_digest',side_effect=ValueError('sandbox unavailable'))):
            engine.start(job['id']);self.finish(engine,job['id'])
        stored=self.store.job(job['id']);self.assertEqual(stored['state'],'failed')
        candidate=stored['result']['groups'][0]['candidates'][0]
        self.assertEqual(candidate['generation_state'],'succeeded');self.assertIn('def solve',candidate['code'])
        self.assertNotIn('corpus_verdict',candidate)

    def test_chained_translation_generates_source_before_target_and_never_uses_reference(self):
        spec=validate_spec({**self.spec,'task':'trans','source_mode':'generate','languages':['cpp'],'source_language':'python3'},self.store)
        job=self.store.create_job('chain',spec);engine=Engine(self.store);prompts=[]
        descriptor={'qid':42,'official':[{'args':{'height':[1,0,1]},'expected':1}],'comparison':{'mode':'ordered'},'kind':'algorithm','interface_note':'json'}
        def generated(profile,prompt,*a,**kw):
            prompts.append(prompt)
            return {'code':'def solve(data): return 7' if len(prompts)==1 else 'Mci solve(Mci data){return Mci(7);}', 'raw':'code','finish_reason':'stop'}
        with (patch.object(packages,'describe',return_value=descriptor),patch.object(pipeline_jobs,'generate',side_effect=generated),
              patch.object(pipeline_jobs,'image_digest',side_effect=ValueError('sandbox unavailable'))):
            engine.start(job['id']);self.finish(engine,job['id'])
        stored=self.store.job(job['id']);self.assertEqual(len(prompts),2)
        self.assertNotIn('Source code:',prompts[0]);self.assertIn('def solve(data): return 7',prompts[1])
        snapshot=stored['result']['groups'][0]['source_snapshot']
        self.assertEqual(snapshot['origin'],'saved_candidate');self.assertEqual(snapshot['code_sha256'],sha('def solve(data): return 7'))

    def test_failed_public_contract_still_retains_generated_code_without_verdict(self):
        job=self.store.create_job('contract outage',validate_spec(self.spec,self.store));engine=Engine(self.store)
        with (patch.object(packages,'describe',side_effect=ValueError('unverified public serialization')),
              patch.object(pipeline_jobs,'generate',return_value={'code':'def solve(data): return 1','raw':'code','finish_reason':'stop'})):
            engine.start(job['id']);self.finish(engine,job['id'])
        stored=self.store.job(job['id']);self.assertEqual(stored['state'],'failed')
        candidate=stored['result']['groups'][0]['candidates'][0]
        self.assertEqual(candidate['generation_state'],'succeeded');self.assertIsNone(candidate.get('corpus_verdict'))

    def test_full_execution_wrong_answer_overrides_successful_validation(self):
        job=self.store.create_job('full WA',validate_spec(self.spec,self.store));engine=Engine(self.store)
        cases=[{'args':{'height':[i]},'expected':0} for i in range(5)]
        descriptor={'qid':42,'official':cases[:1],'comparison':{'mode':'ordered'},'kind':'algorithm','interface_note':'json'}
        package={'cases':cases,'comparison':{'mode':'ordered'},'evidence_level':'test','generated_count':4}
        def execute(qid,language,code,rows,comparison,plan=None,**kw):
            status='Collected' if kw.get('collect') else 'Wrong Answer' if kw.get('full') else 'Accepted'
            return {'state':'SUCCESS','ac_status':status,'total_testcases':len(rows),'total_correct':0 if status=='Wrong Answer' else len(rows),
                    'runtime':'1 ms','memory':'1 MB','version':grading.VERSION,'cases_sha256':sha(rows),'correctness_order':'frozen_corpus_order',
                    '_meta':{},'outputs':[0]*len(rows)}
        with (patch.object(packages,'describe',return_value=descriptor),patch.object(packages,'build',return_value=package),
              patch.object(pipeline_jobs,'image_digest',return_value='image'),patch.object(pipeline_jobs,'execute',side_effect=execute),
              patch.object(pipeline_jobs,'generate',return_value={'code':'def solve(data): return 0','raw':'code','finish_reason':'stop'})):
            engine.start(job['id']);self.finish(engine,job['id'])
        group=self.store.job(job['id'])['result']['groups'][0];candidate=group['candidates'][0]
        self.assertTrue(candidate['validation_passed']);self.assertFalse(candidate['corpus_passed'])
        self.assertEqual(group['local_pass_rate'],0)
        from local.lab.selection import exclusions
        self.assertIn('full_execution_failed',exclusions(candidate,group['probe_count'],group['validation_count']))

    def test_updating_saved_snapshot_after_parent_deletion_keeps_exact_code(self):
        source,_=self.source()
        spec=validate_spec({**self.spec,'task':'trans','source_mode':'candidate','source_language':'python3',
            'languages':['cpp'],'source_candidates':{'42':{'job_id':source['id'],'candidate_id':'source-candidate'}}},self.store)
        target=self.store.create_job('target',spec);self.store.delete_job(source['id'])
        updated=workflow.validate_update({**spec,'temperature':.3},self.store,target['id'])
        self.assertEqual(updated['source_snapshots'],spec['source_snapshots'])


class ProtocolTests(unittest.TestCase):
    def test_requested_probe_strategy_is_applied_and_answer_blind(self):
        cases=[{'args':{'values':list(range(n))},'expected':n} for n in range(1,15)]
        for strategy in ('balanced','hash'):
            selected,validation,meta=pipeline_jobs.partitions(cases,4,qid=42,strategy=strategy)
            self.assertEqual(meta['strategy'],strategy);self.assertFalse(meta['answers_used_for_selection'])
            self.assertGreaterEqual(len(validation),3)
            changed=[{**row,'expected':999} for row in cases]
            again,_,_=pipeline_jobs.partitions(changed,4,qid=42,strategy=strategy)
            self.assertEqual([r['args'] for r in selected],[r['args'] for r in again])
        _,_,small=pipeline_jobs.partitions(cases[:1],4,qid=42)
        self.assertEqual(small['validation_count'],0);self.assertTrue(small['warnings'])

    def test_reviewed_python_node_bridges_preserve_null_children_and_empty_results(self):
        from local.lab import native_python
        descriptor=packages.describe(94)
        plan=native_python.bridge(94,descriptor);self.assertIsNotNone(plan)
        code='class Solution:\n    def inorderTraversal(self,root):\n        def walk(n): return walk(n.left)+[n.val]+walk(n.right) if n else []\n        return walk(root)'
        space={};exec(plan['prefix']+'\n'+code+'\n'+plan['suffix'],space)
        for case in descriptor['official']:
            self.assertEqual(space['mci_adapter_solve'](deepcopy(case['args'])),case['expected'])
        self.assertEqual(space['_mci_native_encode']('Optional[TreeNode]',None),[])
        self.assertEqual(space['_mci_native_encode']('Optional[ListNode]',None),[])

    def test_python_sensitivity_mutates_returned_nodes_and_void_arguments(self):
        code='''class Node:
    def __init__(self,val): self.val=val
class Solution:
    def node(self,head): return head
    def inplace(self,nums): nums.sort()
'''
        mutated=native_adapters.python_sensitivity_source(code);space={};exec(mutated,space)
        node=space['Node'](2);returned=space['Solution']().node(node)
        self.assertIs(returned,node);self.assertNotEqual(node.val,2)
        nums=[2,1];space['Solution']().inplace(nums);self.assertNotEqual(nums,[1,2])

    def test_native_bridge_sensitivity_requires_completed_wrong_output(self):
        cases=[{'args':{'x':1},'expected':2}]
        for status,outputs,wanted in [('Runtime Error',[],False),('Compile Error',[],False),
            ('Time Limit Exceeded',[],False),('Collected',[2],False),('Collected',[],False),('Collected',[3],True)]:
            with self.subTest(status=status,outputs=outputs),patch.object(native_adapters,'execute',return_value={'ac_status':status,'outputs':outputs}):
                row=native_adapters.sensitivity_gate(42,'python3','source',cases,{'mode':'ordered'},{})
                self.assertEqual(row['passed'],wanted)

    def test_missing_duplicate_out_of_order_extra_type_error_and_first_failure(self):
        cases=[{'args':{'n':1},'expected':True},{'args':{'n':2},'expected':False}]
        def line(i,v):return 'MCIBENCH_OUTPUT_V1 '+json.dumps({'case':i,'op':0,'value':v})
        for lines in ([line(1,True)],[line(0,True),line(0,True)],[line(0,True),line(1,False),line(2,False)]):
            checker=grading.JSONVerifier(3,cases)
            for row in lines:checker.feed(row)
            self.assertNotEqual(checker.finish(0).status,'Accepted')
        checker=grading.JSONVerifier(3,cases);checker.feed(line(0,1))
        self.assertEqual(checker.finish(1,execution_failure='Time Limit Exceeded').status,'Wrong Answer')
        checker=grading.JSONVerifier(3,cases);checker.feed(line(0,True))
        self.assertNotEqual(checker.finish(0).status,'Accepted')

    def test_sql_tables_shell_and_design_traces_are_normalized(self):
        cases,rule,_=problem_io.official(175)
        self.assertEqual(cases[0]['args']['tables']['Person']['types'][0],'INTEGER')
        self.assertTrue(rule['unordered_rows']);self.assertIsNone(cases[0]['expected']['rows'][0][2])
        cases,_,_=problem_io.official(146);self.assertEqual(cases[0]['args']['ops'][0],'LRUCache')
        for qid in (192,193,194,195):
            cases,rule,_=problem_io.official(qid)
            actual=problem_io.shell_answer(qid,cases[0]['args'])
            self.assertTrue(grading.compare(qid,actual,cases[0],rule))
        cases,_,_=problem_io.official(2877)
        self.assertIsInstance(cases[0]['args']['student_data'],list)
        self.assertEqual(cases[0]['expected']['columns'],['student_id','age'])

    def test_numeric_table_cells_preserve_value_without_loosening_scalar_types(self):
        case={'args':{},'expected':{'columns':['value'],'rows':[[4],[9007199254740993]]}}
        self.assertTrue(grading.compare(175,{'columns':['value'],'rows':[[4.0],[9007199254740993]]},case,{'mode':'table'}))
        for wrong in ([[True],[9007199254740993]],[['4'],[9007199254740993]],[[4],[9007199254740992.0]]):
            self.assertFalse(grading.compare(175,{'columns':['value'],'rows':wrong},case,{'mode':'table'}))
        self.assertFalse(grading.equal(4.0,4))

    def test_input_only_drivers_do_not_embed_expected_answers(self):
        for lang in ('python3','javascript','cpp','c','rust','java','csharp','golang'):
            driver=portable_drivers.render(lang,'/* fixture */',[{'n':123}])
            self.assertIn('123',driver);self.assertNotIn('expected',driver)

    def test_proposals_cannot_supply_answers_or_change_table_schema(self):
        cases,comparison,_=problem_io.official(175)
        descriptor={'kind':'database','official':cases}
        answer={'code':json.dumps({'cases':[{'args':cases[0]['args'],'expected':True}]}),'finish_reason':'stop'}
        accepted,rejected=packages.parse_inputs(answer,descriptor,set())
        self.assertFalse(accepted);self.assertEqual(len(rejected),1)
        bad=deepcopy(cases[0]['args']);bad['tables']['Person']['columns']=['wrong']
        answer['code']=json.dumps({'cases':[{'args':bad}]})
        self.assertFalse(packages.parse_inputs(answer,descriptor,set())[0])


class PackageGateTests(unittest.TestCase):
    def test_source_guard_rejects_source_drift_in_a_running_worker(self):
        from local.lab import source_guard
        with tempfile.TemporaryDirectory() as folder,patch.object(source_guard,'_loaded',{}):
            path=Path(folder)/'module.py';path.write_text('version=1',encoding='utf8')
            source_guard.register(path);source_guard.check()
            path.write_text('version=2',encoding='utf8')
            with self.assertRaisesRegex(ValueError,'源码已改变'):source_guard.check()

    def test_oracle_repairs_use_public_execution_evidence_and_retain_attempts(self):
        descriptor={'official':[{'args':{'height':[1]},'expected':0}],
                    'comparison':{'mode':'ordered'},'interface_note':'json'}
        calls=[]
        def generate(profile,prompt,*args,**kwargs):
            calls.append(prompt);return {'code':f'def solve(data): return {len(calls)}','finish_reason':'stop'}
        def execute(qid,lang,code,rows,comparison,**kwargs):
            return {'ac_status':'Collected' if kwargs.get('collect') else 'Accepted' if 'return 2' in code else 'Wrong Answer',
                    '_meta':{'error':'host comparison failed'},'outputs':[1]}
        with tempfile.TemporaryDirectory() as folder,patch.object(packages,'generate',side_effect=generate),patch.object(grading,'execute',side_effect=execute):
            path=Path(folder)/'oracle.json'
            oracle=packages._oracle(42,'python3',descriptor,{},path,lambda:None,lambda record:None)
            self.assertIn('return 2',oracle['code']);self.assertEqual(len(calls),2)
            self.assertIn('Observed public outputs:\n[1]',calls[1])
            self.assertTrue(path.with_name('oracle.try1.gate.json').exists())

    def test_truncated_and_duplicate_key_proposals_use_remaining_attempts(self):
        descriptor={'qid':42,'kind':'algorithm','official':[{'args':{'height':[1]},'expected':1}],
                    'comparison':{'mode':'ordered'},'interface_note':'json'}
        proposals=[{'code':'def solve(data): return isinstance(data,dict)','finish_reason':'stop'},
                   {'code':'{"cases":','finish_reason':'length'},
                   {'code':'{"cases":[],"cases":[]}','finish_reason':'stop'},
                   {'code':'{"cases":[{"args":{"height":[2]}},{"args":{"height":[3]}}]}','finish_reason':'stop'}]
        def execute(qid,lang,code,rows,*args,**kwargs):
            return {'ac_status':'Collected' if kwargs.get('collect') else 'Accepted',
                    'outputs':[True if 'isinstance' in code else r['args']['height'][0] for r in rows],
                    '_meta':{'error':''}}
        with (tempfile.TemporaryDirectory() as folder,
              patch.object(packages,'generate',side_effect=proposals) as generated,
              patch.object(packages,'_oracle',side_effect=lambda q,l,*a,**k:{'language':l,'code':'oracle'}),
              patch.object(grading,'execute',side_effect=execute)):
            result=packages.build(42,descriptor,{},2,'image',directory=folder)
            self.assertEqual(result['generated_count'],2);self.assertEqual(generated.call_count,4)
            self.assertEqual([r['expected'] for r in result['cases']],[1,2,3])
            draft=json.loads((Path(folder)/'pending/42.json').read_text(encoding='utf8'))
            self.assertEqual(len(draft['rejected']),2)
            self.assertEqual(len(draft['input_batches']),1)

    def test_corrupted_package_digest_is_not_reused(self):
        with tempfile.TemporaryDirectory() as folder:
            row={'version':packages.VERSION,'binding':packages.binding(42,'image'),'cases':[{'args':{},'expected':1}],'gates_passed':True}
            row['package_sha256']=sha(row);row['cases'][0]['expected']=2
            (Path(folder)/'42.json').write_text(json.dumps(row),encoding='utf8')
            self.assertIsNone(packages.read(42,'image',directory=folder))


if __name__=='__main__':unittest.main()
