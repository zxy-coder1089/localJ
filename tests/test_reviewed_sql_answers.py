"""Counterexamples found by native SQL admission; no functional-rate claims."""
from copy import deepcopy
import unittest

from local.lab import sql_answers as sql,problem_io,problem_packages,mysql_runtime


class ReviewedSQLAnswers(unittest.TestCase):
    def test_public_pivot_ellipsis_expands_from_explicit_statement_evidence(self):
        cases,_,warnings=problem_io.official(1179)
        self.assertFalse(warnings)
        case=cases[0]
        self.assertEqual(len(case['expected']['columns']),13)
        self.assertNotIn('...',case['expected']['columns'])
        self.assertEqual(case['expected']['rows'][0],[1,8000,7000,6000]+[None]*9)
        self.assertTrue(case['normalization_evidence'])
        self.assertEqual(case['origin'],'official_example_reviewed_ellipsis_expansion')
        self.assertEqual(sql.answer(1179,case['args']),case['expected'])

    def test_pivot_has_null_for_missing_months_and_preserves_negative_revenue(self):
        case=deepcopy(problem_io.official(1179)[0][0]['args'])
        case['tables']['Department']['rows']=[[8,-9,'Dec'],[8,0,'Jan'],[2,None,'May']]
        out=sql.answer(1179,case)
        self.assertEqual(out['rows'][1],[8,0]+[None]*10+[-9])
        case['tables']['Department']['rows'].append([8,4,'Dec'])
        self.assertFalse(sql.valid(1179,case))

    def queries(self,rows):
        value=deepcopy(problem_io.official(1211)[0][0]['args'])
        value['tables']['Queries']['rows']=rows
        return value

    def test_native_decimal_ties_are_not_binary_python_round(self):
        args=self.queries([['A','r1',2,3],['A','r2',3,2],['B','r3',4,3],['B','r4',5,1]])
        self.assertEqual(sql.answer(1211,args)['rows'],[['A',1.08,50.0],['B',.48,50.0]])
        # Native INT division rounds to scale 4 before AVG and final rounding.
        self.assertEqual(sql.answer(1211,self.queries([['A','r',201,1]]))['rows'],[['A',.01,100.]])
        self.assertEqual(problem_io.official(1211)[1]['numeric_profile'],sql.NUMERIC_PROFILE)

    def test_integer_and_decimal_implementations_agree_on_varied_inputs(self):
        namespace={};exec(sql.DECIMAL_PY,namespace)
        for seed in range(1,101):
            rows=[['Q'+str(i%3),'r'+str(i),1+(seed*(i+7))%500,1+(seed+i*3)%5] for i in range(1+seed%35)]
            args=self.queries(rows)
            self.assertEqual(sql.answer(1211,args),namespace['solve'](args))

    def test_scope_exclusions_are_not_claimed_statement_constraints(self):
        for rows in ([['Dog','x',0,3]],[['Dog','x',1,True]]):
            self.assertFalse(sql.valid(1211,self.queries(rows)))
        for rows in ([['Dog','x',1,3],['dog','y',1,4]],[['中文','x',1,3]]):
            with self.assertRaisesRegex(ValueError,'scope'):sql.answer(1211,self.queries(rows))
        with self.assertRaisesRegex(ValueError,'remain unverified'):
            sql.answer(1211,self.queries([['A','x',1,3]]*2001))

    def test_date_conversion_is_typed_scoped_and_does_not_rewrite_frozen_inputs(self):
        table={'columns':['hire_date','name'],'rows':[['4/1/2006','001'],['12/25/2008','2010/01/02']]}
        before=deepcopy(table)
        out,count=mysql_runtime.input_rows(607,table,{'column_types':['DATE','VARCHAR(255)']})
        self.assertEqual(out,[['2006-04-01','001'],['2008-12-25','2010/01/02']])
        self.assertEqual(count,2);self.assertEqual(table,before)
        with self.assertRaisesRegex(ValueError,'outside the reviewed ISO'):
            mysql_runtime.input_rows(601,table,{'column_types':['DATE','VARCHAR(255)']})
        with self.assertRaises(ValueError):
            mysql_runtime.input_rows(607,{'rows':[['2/30/2014']]},{'column_types':['DATE']})

    def test_mysql_prompt_cannot_inherit_an_absolute_sqlite_dialect_note(self):
        descriptor=problem_packages.describe(177)
        prompt=problem_packages.prompt_for(177,'mysql',descriptor,interface='mysql')
        self.assertIn('Target SQL dialect contract (overrides',prompt)
        self.assertNotIn('rather than a MySQL stored-function',descriptor['interface_note'])


if __name__=='__main__':unittest.main()
