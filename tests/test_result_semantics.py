import unittest
from local.lab.result_semantics import valid
from local.lab.portable_judging import compare


class ResultSemanticsTests(unittest.TestCase):
    def test_nonunique_palindrome_and_topological_orders(self):
        self.assertTrue(valid(5,'bab',{'s':'babad'}));self.assertTrue(valid(5,'aba',{'s':'babad'}))
        self.assertFalse(valid(5,'a',{'s':'babad'}));self.assertFalse(valid(5,'abba',{'s':'babad'}))
        args={'numCourses':4,'prerequisites':[[1,0],[2,0],[3,1],[3,2]]}
        self.assertTrue(valid(210,[0,1,2,3],args));self.assertTrue(valid(210,[0,2,1,3],args))
        self.assertFalse(valid(210,[1,0,2,3],args));self.assertFalse(valid(210,[0,1,1,3],args))

    def test_rearrangements_preserve_counts_and_optimal_length(self):
        self.assertTrue(valid(451,'aabb',{'s':'abab'}));self.assertTrue(valid(451,'bbaa',{'s':'abab'}))
        self.assertFalse(valid(451,'abab',{'s':'abab'}))
        self.assertTrue(valid(767,'aba',{'s':'aab'}));self.assertFalse(valid(767,'aab',{'s':'aab'}))
        self.assertTrue(valid(767,'',{'s':'aaab'}));self.assertFalse(valid(767,'',{'s':'aab'}))
        args={'a':1,'b':1,'c':7}
        self.assertTrue(valid(1405,'ccaccbcc',args));self.assertFalse(valid(1405,'ccac',args))
        self.assertFalse(valid(1405,'cccaccbc',args))
        self.assertTrue(valid(1092,'cabac',{'str1':'abac','str2':'cab'}))
        self.assertFalse(valid(1092,'abaccab',{'str1':'abac','str2':'cab'}))

    def test_order_is_not_relaxed_for_ordered_results(self):
        for q,args,expected,wrong in ((645,{'nums':[1,2,2,4]},[2,3],[3,2]),(658,{'arr':[1,2,3,4,5],'k':4,'x':3},[1,2,3,4],[4,3,2,1]),(692,{'words':['a','a','b'],'k':2},['a','b'],['b','a'])):
            self.assertFalse(compare(q,wrong,{'args':args,'expected':expected},{'mode':'ordered'}))
        self.assertTrue(valid(1,[1,0],{'nums':[2,7],'target':9}))
        self.assertFalse(valid(167,[2,1],{'numbers':[2,7],'target':9}))
        self.assertTrue(valid(167,[1,2],{'numbers':[2,7],'target':9}))

    def test_unknown_predicate_is_not_implicit_acceptance_and_bools_are_not_indices(self):
        self.assertIsNone(valid(3,999,{'s':'abc'}))
        self.assertFalse(valid(1,[True,0],{'nums':[2,7],'target':9}))
        self.assertFalse(valid(1304,[True,-1],{'n':2}))
        self.assertTrue(valid(1304,[2,-2],{'n':2}))


if __name__=='__main__':unittest.main()
