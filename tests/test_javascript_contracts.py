"""Protocol boundary/provenance checks; runtime semantics are sandbox-verified."""
from copy import deepcopy
import json
import unittest
import tempfile
from pathlib import Path
from unittest.mock import patch

from local.lab import javascript_protocol as sync,javascript_async as asynchronous,problem_io as io,native_javascript as native
from local.lab.public_literals import decode
from local.lab import javascript_answers as answers


class JavaScriptContracts(unittest.TestCase):
    def test_all_public_examples_are_complete_and_bound_to_statement(self):
        counts={2618:4,2620:2,2622:2,2626:3,2627:3,2629:3,2630:3,2631:3,2634:3,2635:3,2637:4,
                2650:6,2666:2,2693:2,2704:3,2715:3,2721:3,2723:2,2724:3,2725:3}
        for qid,count in counts.items():
            with self.subTest(qid=qid):
                cases,_,warnings=io.official(qid)
                self.assertEqual(warnings,[]);self.assertEqual(len(cases),count)
                for c in cases:
                    self.assertIn(c['input_excerpt'],io.description(qid));self.assertIn(c['output_excerpt'],io.description(qid))
                    self.assertIs(io.controller_valid(qid,c['args']),True)
                self.assertIsNotNone(native.bridge(qid,{'official':cases}))

    def test_callback_source_cannot_execute(self):
        for text in ('x => process.exit(0)','x => __import__("os").system("echo unsafe")','x => x.constructor("return process")()',
                     'x => [n for n in x]','x => (lambda: 1)()','x => x + unknown'):
            with self.subTest(text=text),self.assertRaises((SyntaxError,ValueError)):sync.callback(text)
        self.assertFalse(sync.valid_fn({'kind':'eval','source':'return 1'}))
        self.assertFalse(sync.valid_fn({'kind':'expression','expr':{'op':'call','args':[]}}))

    def test_memoize_identity_is_explicit(self):
        cases,_,_=io.official(2630)
        self.assertEqual(cases[1]['args']['objects'],{})
        self.assertEqual(cases[1]['expected'][-1]['calls'],3)
        self.assertEqual(cases[2]['args']['objects'],{'o':{}})
        self.assertEqual(cases[2]['expected'][-1]['calls'],1)
        bad=deepcopy(cases[2]['args']);bad['inputs'][0][0]={'$ref':'missing'}
        self.assertFalse(io.controller_valid(2630,bad))
        self.assertFalse(io.controller_valid(2630,{**bad,'objects':{'o':7}}))

    def test_generated_inputs_keep_references_instead_of_expanding_them(self):
        from local.lab import problem_packages as packages
        descriptor=packages.describe(2630)
        args=deepcopy(descriptor['official'][2]['args']);args['objects']['o']={'changed':True}
        accepted,rejected=packages.parse_inputs({'finish_reason':'stop','code':json.dumps({'cases':[{'args':args}]})},descriptor,set())
        self.assertEqual(rejected,[]);self.assertEqual(accepted[0]['args']['inputs'][0][0],{'$ref':'o'})

    def test_cancel_time_requires_same_example_evidence(self):
        for qid,expected in ((2715,[50,50,100]),(2725,[190,165,180])):
            cases,_,_=io.official(qid)
            self.assertEqual([c['args']['cancelTimeMs'] for c in cases],expected)
            for c in cases:self.assertIn(c['construction_evidence']['cancelTimeMs'],io.description(qid))
        text='fn = (x) => x * 2, args = [4], t = 35'
        with self.assertRaises(ValueError):asynchronous.official_input(2725,text,'Output: [{"time":0,"returned":8}]',decode,io.assignments)

    def test_generator_keeps_catch_and_subsequent_yields(self):
        cases,_,_=io.official(2650)
        partial=cases[4]['args']['program'][1]
        self.assertEqual(partial['op'],'try');self.assertEqual(partial['catch'],[{'op':'return','value':{'local':'result'}}])
        recovery=cases[5]['args']['program'][0]
        self.assertEqual(recovery['body'][0]['promise']['outcome'],'reject')
        self.assertEqual([s['op'] for s in recovery['catch']],['yield','yield','return'])

    def test_async_protocol_rejects_source_and_broken_traces(self):
        for qid in sync.QIDS|asynchronous.QIDS:
            for data in (None,[],{}, {'fn':'function() {return 1}'}, {'classes':{},'object':{},'class':[]}):
                self.assertIs(io.controller_valid(qid,data),False,(qid,data))
        cases,_,_=io.official(2622);bad=deepcopy(cases[0]['args']);bad['timeDelays'].pop()
        self.assertFalse(io.controller_valid(2622,bad))
        cases,_,_=io.official(2650);bad=deepcopy(cases[0]['args']);bad['program']=[{'op':'execute','source':'process.exit()'}]
        self.assertFalse(io.controller_valid(2650,bad))

    def test_unknown_problems_and_legacy_contracts_are_not_reinterpreted(self):
        self.assertIsNone(sync.valid(42,{}));self.assertIsNone(asynchronous.valid(42,{}))
        self.assertIsNone(native.bridge(2630,{'official':[{'args':{'getInputs':'literal old source'}}]}))
        self.assertEqual(io.controller_answer(2620,{'n':1,'calls':['call']}),(False,None))
        self.assertIn('not arbitrary',io.serialization_note(2630))
        self.assertIn('not a claim of LeetCode',io.serialization_note(2637))

    def test_independent_python_answers_match_every_public_result(self):
        from local.lab.portable_judging import equal
        for qid in sync.QIDS|asynchronous.QIDS:
            for case in io.official(qid)[0]:
                self.assertTrue(equal(answers.answer(qid,case['args']),case['expected']),(qid,case))

    def test_independent_answers_follow_js_type_and_identity_rules(self):
        self.assertFalse(answers.equal(0,False));self.assertTrue(answers.equal(1,1.0))
        self.assertFalse(answers.equal({},{}));self.assertTrue(answers.truth([]));self.assertTrue(answers.truth({}))
        self.assertEqual(answers.string(11.0),'11');self.assertEqual(answers.string(1e-7),'1e-7')
        self.assertEqual(answers.string(1e20),'100000000000000000000')
        self.assertEqual(answers.add('2',3),'23');self.assertEqual(answers.number(None),0)
        fn=sync.callback('x => x')
        with self.assertRaisesRegex(ValueError,'distinct'):
            answers.answer(2724,{'arr':[1,1],'fn':fn})
        with self.assertRaisesRegex(ValueError,'integer'):
            answers.answer(2629,{'functions':[sync.callback('x => String(x)')],'x':1})
        self.assertEqual(answers.answer(2666,{'fn':{'kind':'expression','expr':{'arg':3}},'calls':[[1],[2]]}),[{'calls':1,'value':{'$undefined':True}}])

    def test_equal_deadline_is_retained_as_pending_not_invented_answer(self):
        case=deepcopy(io.official(2637)[0][0]['args']);case['t']=case['fn']['delay']
        with self.assertRaisesRegex(ValueError,'awaits verified interpretation'):answers.answer(2637,case)

    def test_generator_independent_algorithm_keeps_rejection_recovery(self):
        program=[{'op':'try','error':'e','body':[{'op':'yield','promise':{'delay':100,'outcome':'resolve'}}],
                  'catch':[{'op':'yield','promise':{'delay':None,'outcome':'resolve','value':2}},{'op':'return','value':{'literal':99}}]}]
        self.assertEqual(answers.answer(2650,{'program':program,'cancelledAt':20}),{'resolved':2})

    def test_protocol_publication_requires_both_answers_and_keeps_checkpoint(self):
        from local.lab import problem_packages as packages,native_adapters
        descriptor=packages.describe(2620)
        response={'finish_reason':'stop','code':json.dumps({'cases':[{'args':{'n':n,'calls':['call','call']}} for n in range(12)]})}
        def execute(q,l,code,cases,comparison,plan,**kw):
            return {'ac_status':'Collected' if kw.get('collect') else 'Accepted','outputs':[answers.answer(q,c['args']) for c in cases],
                    'total_correct':len(cases),'total_testcases':len(cases)}
        with tempfile.TemporaryDirectory() as folder,patch('local.lab.javascript_packages.generate',return_value=response),patch.object(native_adapters,'execute',side_effect=execute):
            row=packages.build(2620,descriptor,{},12,'fixture-image',directory=folder)
            self.assertEqual(row['generated_count'],12);self.assertEqual(row['reference_languages'],['python3','javascript'])
            self.assertEqual(row['evidence_level'],'reviewed_protocol_oracles')
            self.assertIsNotNone(packages.read(2620,'fixture-image',directory=folder,descriptor=descriptor))
            saved=Path(folder)/'2620.json';before=saved.read_bytes()
            with patch('local.lab.javascript_packages.generate',return_value={'finish_reason':'length','code':'{'}):
                with self.assertRaisesRegex(ValueError,'未发布'):packages.build(2620,descriptor,{},13,'fixture-image',directory=folder)
            self.assertEqual(saved.read_bytes(),before)
            state=json.loads((Path(folder)/'protocol_pending/2620.json').read_text(encoding='utf8'))
            self.assertEqual(len(state['accepted']),12)
        with tempfile.TemporaryDirectory() as folder,patch('local.lab.javascript_packages.generate',return_value=response),patch.object(native_adapters,'execute',return_value={'ac_status':'Runtime Error','outputs':[]}):
            with self.assertRaisesRegex(ValueError,'未发布'):packages.build(2620,descriptor,{},12,'fixture-image',directory=folder)
            self.assertFalse((Path(folder)/'2620.json').exists())


if __name__=='__main__':unittest.main()
