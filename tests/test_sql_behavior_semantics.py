"""Behavioral equality follows the same finite table contract as local grading."""
from copy import deepcopy
import unittest
from local.lab.pipeline_jobs import semantic


class SQLBehaviorSemantics(unittest.TestCase):
    def key(self,value,*,qid=1211,**comparison):
        return semantic(qid,{'args':{}},value,{'mode':'table',**comparison})

    def test_case_insensitive_headings_and_exact_integral_numeric_values(self):
        left={'columns':['quality','poor_query_percentage'],'rows':[[1,100]]}
        right={'columns':['QUALITY','POOR_QUERY_PERCENTAGE'],'rows':[[1.0,100.0]]}
        before=deepcopy(right)
        self.assertEqual(self.key(left),self.key(right))
        self.assertEqual(right,before)
        for cell in ('100',True,None,99.99):
            wrong=deepcopy(right);wrong['rows'][0][1]=cell
            self.assertNotEqual(self.key(left),self.key(wrong))

    def test_scalar_heading_exception_is_specific_and_versioned(self):
        left={'columns':['result'],'rows':[[200]]};right={'columns':['getNthHighestSalary'],'rows':[[200]]}
        self.assertEqual(self.key(left,qid=177,scalar_function_return=True),self.key(right,qid=177,scalar_function_return=True))
        self.assertNotEqual(self.key(left,qid=177),self.key(right,qid=177))
        self.assertNotEqual(self.key(left),self.key(right))
        wrong=deepcopy(right);wrong['rows'][0][0]=201
        self.assertNotEqual(self.key(left,qid=177,scalar_function_return=True),self.key(wrong,qid=177,scalar_function_return=True))

    def test_order_dtypes_and_real_mismatches_remain_observable(self):
        left={'columns':['id'],'rows':[[1],[2]]};right={'columns':['id'],'rows':[[2],[1]]}
        self.assertNotEqual(self.key(left),self.key(right))
        self.assertEqual(self.key(left,unordered_rows=True),self.key(right,unordered_rows=True))
        self.assertNotEqual(self.key({**left,'types':['INTEGER']}),self.key({**left,'types':['REAL']}))
        # Malformed candidate tables remain observable values. Full judging,
        # rather than the behavior collector, rejects their output shape.
        malformed={'columns':['id'],'rows':'not a table'}
        self.assertNotEqual(self.key(left,unordered_rows=True),self.key(malformed,unordered_rows=True))


if __name__=='__main__':unittest.main()
