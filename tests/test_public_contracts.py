"""Public anchors, pointer identity and source-bound translation contracts."""
from copy import deepcopy
import json
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import patch

from local.lab import problem_io as io,problem_packages as packages,workflow,native_python,portable_judging
from local.lab.behavior import sha
from local.lab.jobs import Engine,validate_spec
from local.lab.storage import Store,LabError
from local.lab import pipeline_jobs


class PublicContractTests(unittest.TestCase):
    def test_reviewed_controller_constraints_reject_invalid_graph_construction(self):
        for qid in (142,160,843):
            for case in io.official(qid)[0]:
                self.assertIs(io.controller_valid(qid,case['args']),True)
                available,answer=io.controller_answer(qid,case['args'])
                self.assertTrue(available);self.assertEqual(answer,case['expected'])
        self.assertFalse(io.controller_valid(142,{'head':[1],'pos':True}))
        self.assertFalse(io.controller_valid(142,{'head':[],'pos':0}))
        self.assertFalse(io.controller_valid(160,{'listA':[1,2],'listB':[2,3],'skipA':1,'skipB':0,'intersectVal':2}))
        self.assertFalse(io.controller_valid(843,{'secret':'abcdef','words':['abcdef','abcdef'],'allowedGuesses':10}))
        self.assertFalse(io.controller_valid(843,{'secret':'abcdef','words':['abcdef'],'allowedGuesses':True}))
        self.assertIsNone(io.controller_valid(42,{}))

    def test_dataframes_preserve_declared_parameter_names_nulls_and_types(self):
        for qid in range(2877,2892):
            with self.subTest(qid=qid):
                cases,_,warnings=io.official(qid)
                self.assertTrue(cases);self.assertFalse(warnings)
        cases,_,_=io.official(2888)
        self.assertEqual(set(cases[0]['args']),{'df1','df2'})
        cases,_,_=io.official(2883)
        self.assertIsNone(cases[0]['args']['students']['rows'][1][1])
        cases,comparison,_=io.official(2886);case=cases[0]
        unchanged=deepcopy(case['args']['students'])
        self.assertFalse(portable_judging.compare(2886,unchanged,case,comparison))
        changed=deepcopy(unchanged);column=changed['columns'].index('grade')
        for row in changed['rows']:row[column]=int(row[column])
        changed['types'][column]='INTEGER'
        self.assertTrue(portable_judging.compare(2886,changed,case,comparison))

    def test_generated_dataframe_inputs_cannot_change_columns_or_dtypes(self):
        descriptor=packages.describe(2886);original=descriptor['official'][0]['args'];valid=deepcopy(original)
        valid['students']['rows']=[[3,'Ada',12,88.5]]
        def parse(args):return packages.parse_inputs({'code':json.dumps({'cases':[{'args':args}]}),'finish_reason':'stop'},descriptor,set())
        self.assertEqual(len(parse(valid)[0]),1)
        for kind in ('column','dtype','row-width','cell-type'):
            bad=deepcopy(valid)
            if kind=='column':bad['students']['columns'][0]='invented'
            if kind=='dtype':bad['students']['types'][3]='INTEGER'
            if kind=='row-width':bad['students']['rows'][0].pop()
            if kind=='cell-type':bad['students']['rows'][0][0]=True
            with self.subTest(kind=kind):self.assertFalse(parse(bad)[0])

    def test_non_json_public_notation_and_statement_typos_are_parsed_without_code(self):
        value,tail=io.parse_json("{t: 12, inputs: ['null', true, null]}")
        self.assertEqual(value,{'t':12,'inputs':['null',True,None]});self.assertFalse(tail)
        for bad in ("[__import__('os').system('bad')]",'{x:1,x:2}','{"x":1,"x":2}',"[lambda: 1]",'[1,#,2]'):
            with self.subTest(bad=bad),self.assertRaises((ValueError,SyntaxError)):io.parse_json(bad)
        for qid,count in ((116,2),(117,2),(1202,3),(1410,2),(1998,3),(2227,1),(2659,3),(2711,2)):
            cases,_,warnings=io.official(qid)
            self.assertEqual(len(cases),count);self.assertFalse(warnings)

    def run_native(self,qid,code,args):
        descriptor=packages.describe(qid);plan=native_python.bridge(qid,descriptor)
        self.assertIsNotNone(plan);space={};exec(plan['prefix']+'\n'+code+'\n'+plan['suffix'],space)
        return space['mci_adapter_solve'](deepcopy(args))

    def test_cycle_entry_is_a_node_identity_not_a_value(self):
        good='''class Solution:
    def detectCycle(self,head):
        seen=set()
        while head:
            if id(head) in seen:return head
            seen.add(id(head));head=head.next
        return None
'''
        for case in io.official(142)[0]:self.assertEqual(self.run_native(142,good,case['args']),case['expected'])
        args={'head':[2,2],'pos':1}
        self.assertEqual(self.run_native(142,good,args),{'node_index':1})
        bad='class Solution:\n    def detectCycle(self,head): return ListNode(2)'
        with self.assertRaisesRegex(ValueError,'does not belong'):self.run_native(142,bad,args)

    def test_adapter_gate_does_not_mistake_value_mutation_for_changed_identity(self):
        from local.lab import native_adapters
        code='''class Solution:
    def detectCycle(self,head: Optional[ListNode]) -> Optional[ListNode]:
        seen=set()
        while head:
            if id(head) in seen:return head
            seen.add(id(head));head=head.next
        return None
'''
        args={'head':[2,2],'pos':1}
        self.assertEqual(self.run_native(142,native_adapters.python_sensitivity_source(code),args),{'node_index':1})
        self.assertEqual(self.run_native(142,native_adapters.python_null_node_source(code),args),{'node_index':None})
        plain=code.replace('head: Optional[ListNode]) -> Optional[ListNode]','head)')
        self.assertEqual(self.run_native(142,native_adapters.python_null_node_source(plain,qid=142),args),{'node_index':None})

    def test_intersection_rejects_equal_values_from_distinct_nodes(self):
        good='''class Solution:
    def getIntersectionNode(self,a,b):
        seen=set()
        while a:seen.add(id(a));a=a.next
        while b:
            if id(b) in seen:return b
            b=b.next
        return None
'''
        for case in io.official(160)[0]:self.assertEqual(self.run_native(160,good,case['args']),case['expected'])
        args={'listA':[8,8],'listB':[8,8],'skipA':1,'skipB':1,'intersectVal':8}
        bad='class Solution:\n    def getIntersectionNode(self,a,b): return a'
        self.assertNotEqual(self.run_native(160,bad,args),{'a_index':1,'b_index':1})
        args['intersectVal']=0
        self.assertIsNone(self.run_native(160,good,args))

    def test_next_pointers_require_exact_level_membership(self):
        good='''class Solution:
    def connect(self,root):
        level=[root] if root else []
        while level:
            for i,node in enumerate(level):node.next=level[i+1] if i+1<len(level) else None
            level=[child for node in level for child in (node.left,node.right) if child]
        return root
'''
        for qid in (116,117):
            for case in io.official(qid)[0]:self.assertEqual(self.run_native(qid,good,case['args']),case['expected'])
            with self.assertRaises(ValueError):self.run_native(qid,'class Solution:\n    def connect(self,root): return root',{'root':[1,2,2]})

    def test_master_success_depends_on_actual_calls_and_budget(self):
        good='''class Solution:
    def findSecretWord(self,words,master):
        for word in words:
            if master.guess(word)==6:return
'''
        case=io.official(843)[0][0]
        self.assertEqual(self.run_native(843,good,case['args']),{'guessed':True})
        self.assertEqual(self.run_native(843,'class Solution:\n    def findSecretWord(self,words,master): pass',case['args']),{'guessed':False})
        bad='class Solution:\n    def findSecretWord(self,words,master):\n        for i in range(11):master.guess(words[0])'
        with self.assertRaisesRegex(RuntimeError,'budget'):self.run_native(843,bad,case['args'])

    def test_unannotated_native_void_method_still_has_an_observability_gate(self):
        from local.lab import native_adapters
        code='class Solution:\n    def findSecretWord(self,words,master):\n        for word in words:\n            if master.guess(word)==6:return'
        case=io.official(843)[0][0]
        self.assertEqual(self.run_native(843,code,case['args']),{'guessed':True})
        no_op=native_adapters.python_void_source(code,qid=843)
        self.assertIsNotNone(no_op)
        self.assertEqual(self.run_native(843,no_op,case['args']),{'guessed':False})


class TranslationContractTests(unittest.TestCase):
    def test_contract_tamper_and_problem_drift_are_rejected(self):
        descriptor=packages.describe(42);contract=workflow.contract_snapshot(42,descriptor)
        self.assertEqual(workflow.checked_contract(contract,42),contract)
        bad=deepcopy(contract);bad['descriptor']['official'][0]['expected']=-1
        with self.assertRaises(LabError):workflow.checked_contract(bad,42)
        with patch.object(io,'description',return_value='different problem'):
            with self.assertRaises(LabError):workflow.checked_contract(contract,42)

    def test_legacy_candidate_translation_keeps_its_original_table_contract(self):
        descriptor=packages.describe(2877);old=deepcopy(descriptor)
        old['official'][0]['args']['student_data']={'columns':['student_id','age'],'types':['INTEGER','INTEGER'],'rows':[[1,15],[2,11],[3,11],[4,20]]}
        code="def solve(data): return {'columns':['student_id','age'],'rows':data['student_data']['rows']}"
        with tempfile.TemporaryDirectory() as folder:
            store=Store(Path(folder)/'lab.db');profile=store.save_profile({'name':'test','model_name':'test','api_url':'http://localhost:1'})
            base={'workflow_version':workflow.VERSION,'qids':[2877],'model_ids':[profile['id']],'languages':['python3'],'num_candidates':1,'auto_testcases':False}
            source=store.create_job('old table interface',base)
            group={'qid':2877,'language':'python3','model_id':profile['id'],'model_name':'test','interface':packages.drivers.VERSION,
                   'prompt':packages.prompt_for(2877,'python3',old),'candidates':[{'id':'source','index':1,'code':code,'code_sha256':sha(code),'generation_state':'succeeded','finish_reason':'stop'}]}
            store.write_job(source['id'],state='completed',result={'groups':[group],'inputs':[{'qid':2877,'comparison':old['comparison']}]})
            spec=validate_spec({**base,'task':'trans','source_mode':'candidate','source_language':'python3','languages':['cpp'],
                'source_candidates':{'2877':{'job_id':source['id'],'candidate_id':'source'}}},store)
            self.assertIsInstance(spec['source_snapshots']['2877']['input_contract']['descriptor']['official'][0]['args']['student_data'],dict)
            legacy=deepcopy(spec)
            old_snapshot=legacy['source_snapshots']['2877'];old_snapshot.pop('input_contract');old_snapshot.pop('snapshot_sha256')
            old_snapshot['snapshot_sha256']=sha(old_snapshot);legacy_digest=old_snapshot['snapshot_sha256']
            store.delete_job(source['id'])
            upgraded=validate_spec(legacy,store,trusted_snapshots=True)['source_snapshots']['2877']
            self.assertEqual(upgraded['legacy_snapshot_sha256'],legacy_digest)
            self.assertIsInstance(upgraded['input_contract']['descriptor']['official'][0]['args']['student_data'],dict)
            target=store.create_job('translation keeps schema',spec);engine=Engine(store);prompts=[]
            def generated(profile,prompt,*a,**k):
                prompts.append(prompt);return {'code':'Mci solve(Mci data){return Mci(nullptr);}','raw':'code','finish_reason':'stop'}
            with (patch.object(packages,'describe',side_effect=AssertionError('must reuse original source contract')),
                  patch.object(pipeline_jobs,'generate',side_effect=generated),patch.object(pipeline_jobs,'image_digest',side_effect=ValueError('sandbox offline'))):
                engine.start(target['id']);deadline=time.monotonic()+5
                while store.job(target['id'])['state'] in ('queued','generating','evaluating') and time.monotonic()<deadline:time.sleep(.01)
                engine.close()
            public=json.JSONDecoder().raw_decode(prompts[0].split('\nPublic serialized examples:\n',1)[1])[0]
            self.assertIsInstance(public[0]['args']['student_data'],dict)
            self.assertEqual(store.job(target['id'])['result']['groups'][0]['candidates'][0]['generation_state'],'succeeded')

    def test_cache_cannot_cross_input_contracts_with_identical_question_and_image(self):
        one=packages.describe(42);two=deepcopy(one);two['interface_note']='different schema'
        row={'version':packages.VERSION,'binding':packages.binding(42,'image',one),'descriptor':one,
            'cases':one['official'],'gates_passed':True};row['package_sha256']=sha(row)
        with tempfile.TemporaryDirectory() as folder:
            (Path(folder)/'42.json').write_text(json.dumps(row),encoding='utf8')
            self.assertIsNotNone(packages.read(42,'image',directory=folder,descriptor=one))
            self.assertIsNone(packages.read(42,'image',directory=folder,descriptor=two))


if __name__=='__main__':unittest.main()
