import copy
import unittest
from local.gen_testcases.constraints import check,unparsed


class RoutedConstraintsTests(unittest.TestCase):
    def test_small_oracles_use_problem_definitions(self):
        from local.gen_testcases.small_oracles import evaluate
        examples=[(2070,{'items':[[1,2],[1,4]],'queries':[1,2]},[4,4]),
                  (2187,{'time':[1,2,3],'totalTrips':5},3),
                  (2200,{'nums':[1,2,1],'key':2,'k':1},[0,1,2]),
                  (2332,{'buses':[10,20],'passengers':[2,17,18,19],'capacity':2},16),
                  (2398,{'chargeTimes':[3,6,1,3,4],'runningCosts':[2,1,3,4,5],'budget':25},3),
                  (2580,{'ranges':[[1,3],[3,5],[8,8]]},4),
                  (2597,{'nums':[2,4,6],'k':2},4)]
        for q,args,expected in examples:
            with self.subTest(q=q):
                self.assertEqual(evaluate(q,{'args':args,'expected':expected})['status'],'verified')
                self.assertEqual(evaluate(q,{'args':args,'expected':'wrong'})['status'],'disagrees')
    def test_constructed_small_boundary_and_large_inputs_are_legal(self):
        import random
        from local.gen_testcases.routed_inputs import SUPPORTED,generate
        rng=random.Random(17)
        for q in SUPPORTED:
            for mode in ('small','boundary','large'):
                for _ in range(8 if mode!='large' else 1):
                    with self.subTest(q=q,mode=mode):self.assertEqual(check(q,{'args':generate(q,rng,mode)}),[])
    def test_documented_boundaries_and_relations(self):
        cases={
            2070:{'items':[[1,1000000000]],'queries':[1]},
            2187:{'time':[10000000],'totalTrips':10000000},
            2200:{'nums':[1,1000],'key':1000,'k':2},
            2332:{'buses':[2,1000000000],'passengers':[2,3],'capacity':100000},
            2398:{'chargeTimes':[1,100000],'runningCosts':[100000,1],'budget':1000000000000000},
            2580:{'ranges':[[0,1000000000],[1,1]]},
            2597:{'nums':[1,1000],'k':1000}}
        cases[2610]={'nums':[1,2]}
        for q,args in cases.items():
            with self.subTest(q=q):
                self.assertEqual(unparsed(q),[])
                self.assertEqual(check(q,{'args':args}),[])
        # 每条负例都断言**具体错误类别**，而不是"非空即通过"：
        # 只断言非空无法区分"报错原因不对"与"目标关系被漏检"，
        # 也让\"什么都拒绝\"的退化检查器照样通过（规范 7.1）。
        invalid=[(2070,'items',[[0,1]],'items[i][0]'),
                 (2070,'queries',[1000000001],'queries[i]'),
                 (2187,'time',[0],'time[i]'),
                 (2187,'totalTrips',10000001,'totalTrips'),
                 (2200,'key',2,'not an element of nums'),
                 (2200,'k',3,'nums.length'),
                 (2332,'passengers',[1],'passengers[i]'),
                 (2332,'buses',[2,2],'有重复元素'),
                 (2398,'runningCosts',[0,1],'runningCosts[i]'),
                 (2398,'runningCosts',[1],'chargeTimes.length'),
                 (2580,'ranges',[[2,1]],'start must not exceed end'),
                 (2580,'ranges',[[0,1000000001]],'ranges[i]'),
                 (2597,'nums',[0],'nums[i]'),
                 (2597,'k',1001,'k=1001'),
                 (2610,'nums',[3,1],'nums[i]=3')]
        for q,key,value,reason in invalid:
            args=copy.deepcopy(cases[q]);args[key]=value
            with self.subTest(q=q,key=key,value=value,reason=reason):
                self.assertTrue(any(reason in r for r in check(q,{'args':args})),
                                f'expected a reason containing {reason!r}: {check(q,{"args":args})}')

    def test_box_ownership_and_relative_indices(self):
        base={'status':[0,1],'candies':[1,1],'keys':[[],[0]],
              'containedBoxes':[[],[]],'initialBoxes':[0,1]}
        self.assertEqual(unparsed(1298),[])
        self.assertEqual(check(1298,{'args':base}),[])
        for name,value in [('status',[2,1]),('keys',[[],[2]]),('candies',[1]),
                           ('containedBoxes',[[1],[1]]),('initialBoxes',[-1]),
                           ('initialBoxes',[0,0,1])]:
            args=copy.deepcopy(base);args[name]=value
            with self.subTest(name=name,value=value):self.assertTrue(check(1298,{'args':args}))
        # Neither acyclicity nor distinct initial boxes is in the text.
        args=copy.deepcopy(base);args['containedBoxes']=[[1],[0]];args['initialBoxes']=[0,0]
        self.assertEqual(check(1298,{'args':args}),[])

    def test_derived_power_indices_and_shared_bounds(self):
        for q,args in [(2145,{'differences':[100000],'lower':-100000,'upper':100000}),
                       (2438,{'n':15,'queries':[[0,3]]}),
                       (2537,{'nums':[1000000000],'k':1000000000})]:
            self.assertEqual(unparsed(q),[])
            self.assertEqual(check(q,{'args':args}),[])
        for q,args in [(2145,{'differences':[0],'lower':1,'upper':0}),
                       (2145,{'differences':[0],'lower':-100001,'upper':0}),
                       (2438,{'n':8,'queries':[[0,1]]}),
                       (2438,{'n':15,'queries':[[3,0]]}),
                       (2537,{'nums':[1000000001],'k':1})]:
            self.assertTrue(check(q,{'args':args}))

    def test_independent_oracles_cover_reviewed_counterexamples(self):
        from local.gen_testcases.small_oracles import evaluate
        examples=[(1298,{'status':[0,1],'candies':[1,1],'keys':[[],[0]],
                         'containedBoxes':[[],[]],'initialBoxes':[0,1]},2),
                  (2145,{'differences':[100000]*21475,'lower':100000,'upper':100000},0),
                  (2187,{'time':[10000000],'totalTrips':10000000},100000000000000),
                  (2438,{'n':15,'queries':[[0,3],[1,2]]},[64,8]),
                  (2537,{'nums':[1,1,1],'k':2},1),
                  (2588,{'nums':[1000000,1]},0),
                  (2616,{'nums':[0],'p':0},0),
                  (2616,{'nums':[10,1,2,7,1,3],'p':2},1),
                  (1014,{'values':[8,1,5,2,6]},11),
                  (1014,{'values':[1000]*50000},1999),
                  (1673,{'nums':[3,5,2,6],'k':2},[2,6]),
                  (1673,{'nums':list(range(100000)),'k':50000},list(range(50000))),
                  (1957,{'s':'leeetcode'},'leetcode'),
                  (2009,{'nums':[1,10,100,1000]},3),
                  (2009,{'nums':list(range(1,100001))},0),
                  (2200,{'nums':[1]*300,'key':1,'k':1},list(range(300)))]
        for q,args,expected in examples:
            with self.subTest(q=q):
                self.assertEqual(evaluate(q,{'args':args,'expected':expected})['status'],'verified')
                self.assertEqual(evaluate(q,{'args':args,'expected':'wrong'})['status'],'disagrees')

    def test_new_unknown_guarantee_still_blocks(self):
        from unittest.mock import patch
        from local.gen_testcases.constraints import _desc_text
        text=_desc_text(1298)+'\nThe boxes must satisfy an unreviewed relationship.\n'
        with patch('local.gen_testcases.constraints._desc_text',return_value=text):
            self.assertTrue(unparsed(1298))


if __name__=='__main__':unittest.main()
