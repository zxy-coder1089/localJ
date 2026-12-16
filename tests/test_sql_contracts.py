"""SQL type, scalar header and mutation contracts; no generic coercion."""
from copy import deepcopy
import json
import unittest
from local.lab import problem_io as io,problem_packages as packages,portable_judging as judging
from pathlib import Path
from unittest.mock import patch


class SQLContracts(unittest.TestCase):
    def test_declared_text_is_parsed_before_numbers(self):
        text='''+----+------+\n| id | num  |\n+----+------+\n| 1  | 001  |\n| 2  | 1    |\n| 3  | null |\n+----+------+'''
        row=io.table(text,{'id':'INTEGER','num':'TEXT'})
        self.assertEqual(row['rows'],[[1,'001'],[2,'1'],[3,None]])
        descriptor=packages.describe(180)
        self.assertEqual(descriptor['official'][0]['expected']['rows'],[['1']])
        self.assertTrue(all(type(row[1]) is str for row in descriptor['official'][0]['args']['tables']['Logs']['rows']))
        hybrid='| id | value |\n| --- | :---: |\n| 1 | --- |\n'
        self.assertEqual(io.table(hybrid,{'id':'INTEGER','value':'TEXT'})['rows'],[[1,'---']])

    def test_scalar_alias_exception_is_versioned_and_specific(self):
        d=packages.describe(177);c=d['official'][0]
        self.assertTrue(judging.compare(177,{'columns':['arbitrary scalar expression'],'rows':[[200]]},c,d['comparison']))
        for value in ({'columns':['x'],'rows':[]},{'columns':['x'],'rows':[[300]]},{'columns':['x'],'rows':[['200']]},
                      {'columns':['x','y'],'rows':[[200,200]]},{'columns':['x'],'rows':[[200],[200]]}):
            self.assertFalse(judging.compare(177,value,c,d['comparison']))
        legacy=deepcopy(d['comparison']);legacy.pop('scalar_function_return')
        self.assertFalse(judging.compare(177,{'columns':['wrong name'],'rows':[[200]]},c,legacy))
        self.assertFalse(judging.compare(176,{'columns':['wrong name'],'rows':[[200]]},c,d['comparison']))

    def test_sql_text_numbers_are_not_accepted_as_integers(self):
        d=packages.describe(180);c=d['official'][0]
        self.assertFalse(judging.compare(180,{'columns':['ConsecutiveNums'],'rows':[[1]]},c,d['comparison']))
        d=packages.describe(196)
        self.assertTrue(d['comparison']['mutation']);self.assertTrue(d['comparison']['unordered_rows'])
        self.assertTrue(judging.compare(196,{'columns':['id','email'],'rows':list(reversed(d['official'][0]['expected']['rows']))},d['official'][0],d['comparison']))

    def test_model_input_types_cannot_override_database_schema(self):
        d=packages.describe(180);args=deepcopy(d['official'][0]['args'])
        args['tables']['Logs']['rows'][0][1]=1
        parsed,rejected=packages.parse_inputs({'finish_reason':'stop','code':json.dumps({'cases':[{'args':args}]})},d,set())
        self.assertFalse(parsed);self.assertIn('cell type',rejected[0]['reason'])
        args['tables']['Logs']['rows'][0][1]='001';args['tables']['Logs']['rows'][0][0]=True
        parsed,rejected=packages.parse_inputs({'finish_reason':'stop','code':json.dumps({'cases':[{'args':args}]})},d,set())
        self.assertFalse(parsed)
        args['tables']['Logs']['rows'][0][0]=1
        parsed,rejected=packages.parse_inputs({'finish_reason':'stop','code':json.dumps({'cases':[{'args':args}]})},d,set())
        self.assertFalse(rejected);self.assertEqual(parsed[0]['args']['tables']['Logs']['rows'][0],[1,'001'])

    def test_explicit_primary_keys_are_independent_of_model_validator(self):
        d=packages.describe(180);args=deepcopy(d['official'][0]['args'])
        args['tables']['Logs']['rows'][1][0]=args['tables']['Logs']['rows'][0][0]
        with self.assertRaisesRegex(ValueError,'primary-key'):io.check_database_input(180,args,d['official'][0]['args'])
        args['tables']['Logs']['rows'][1][0]=None
        with self.assertRaisesRegex(ValueError,'primary-key'):io.check_database_input(180,args,d['official'][0]['args'])
        source='Table: T\n(a, b) is the primary key for this table.\nTable: U\nid is the primary key for this table.'
        with patch.object(io,'description',return_value=source):
            keys=io.sql_primary_keys(0)
        self.assertEqual([(x['table'],x['columns']) for x in keys],[('T',['a','b']),('U',['id'])])

    def test_all_database_public_inputs_pass_structural_rules(self):
        rows=json.loads(Path('local/lab/data/problem_index.json').read_text(encoding='utf8'))
        for row in rows:
            qid=row['qid']
            if io.kind(qid)!='database':continue
            cases,_,_=io.official(qid)
            for case in cases:
                with self.subTest(qid=qid):self.assertTrue(io.check_database_input(qid,case['args'],cases[0]['args']))

    def test_update_task_is_explicit_and_invalid_enum_is_rejected(self):
        d=packages.describe(627)
        self.assertTrue(d['comparison']['mutation']);self.assertEqual(d['comparison']['mutation_operation'],'update')
        self.assertEqual(d['comparison']['result_table'],'Salary');self.assertTrue(d['comparison']['unordered_rows'])
        bad=deepcopy(d['official'][0]['args']);bad['tables']['Salary']['rows'][0][2]='unknown'
        with self.assertRaisesRegex(ValueError,'ENUM'):io.check_database_input(627,bad,d['official'][0]['args'])

    def test_friend_followup_ties_cannot_enter_the_main_task_corpus(self):
        d=packages.describe(602);args=deepcopy(d['official'][0]['args'])
        self.assertTrue(io.check_database_input(602,args,args))
        self.assertEqual(io.controller_answer(602,args),(True,{'columns':['id','num'],'rows':[[3,3]]}))
        for rows in ([],[[1,2,'2020/01/01']],[[1,2,'2020/01/01'],[2,3,'2020/01/02'],[3,1,'2020/01/03']]):
            bad=deepcopy(args);bad['tables']['RequestAccepted']['rows']=rows
            with self.assertRaisesRegex(ValueError,'exactly one'):io.check_database_input(602,bad,args)
        bad=deepcopy(args);bad['tables']['RequestAccepted']['rows']=[[1,2,'2020/01/01'],[2,1,'2020/01/02']]
        with self.assertRaisesRegex(ValueError,'unverified'):io.check_database_input(602,bad,args)
        self.assertIn('MAIN task',packages.prompt_for(602,'sqlite',d))
        self.assertIn('Follow up:',io.description(602))
        self.assertNotIn('Follow up:',io.main_statement(602))
        self.assertNotIn('In the real world',packages.prompt_for(602,'python3',d,main_only=True))


if __name__=='__main__':unittest.main()
