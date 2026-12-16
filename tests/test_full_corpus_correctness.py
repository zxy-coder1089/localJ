import unittest

from local.lab.correctness import probe_verdict, combine
from local.lab.metrics import analyze


class FullCorpusTests(unittest.TestCase):
    def test_wrong_on_probes_cannot_pass_even_if_validation_passed_and_u_is_zero(self):
        cases = [{'args': {'s':'(())'}, 'expected':True}, {'args':{'s':'((]'}, 'expected':False}]
        outcomes = [{'kind':'value','status':'Collected','value':False,'semantic_key':'false'} for _ in cases]
        metrics = analyze([{'id':str(i),'outcomes':outcomes} for i in range(2)])
        checked = probe_verdict(20, cases, outcomes)
        combined = combine({'state':'SUCCESS','ac_status':'Accepted','total_testcases':3,'total_correct':3}, checked)
        self.assertEqual(metrics['uncertainty'],0)
        self.assertEqual(combined['ac_status'],'Wrong Answer')
        self.assertEqual(combined['total_testcases'],5)
        self.assertEqual(combined['total_correct'],3)

    def test_probe_failure_is_preserved_and_missing_outputs_are_not_guessed(self):
        cases = [{'args':{'s':'(())'},'expected':True}]
        self.assertEqual(probe_verdict(20,cases,[{'kind':'timeout','status':'Time Limit Exceeded'}])['ac_status'],'Time Limit Exceeded')
        with self.assertRaises(ValueError):
            probe_verdict(20,cases,[])
        with self.assertRaises(ValueError):
            probe_verdict(20,cases,[{'kind':'value'}])

    def test_both_groups_are_required_for_acceptance(self):
        probes = probe_verdict(20,[{'args':{'s':'(())'},'expected':True}],
                               [{'kind':'value','status':'Collected','value':True}])
        full = combine({'state':'SUCCESS','ac_status':'Accepted','total_testcases':3,'total_correct':3},probes)
        self.assertEqual(full['ac_status'],'Accepted')
        self.assertEqual(full['total_correct'],4)


if __name__ == '__main__':
    unittest.main()
