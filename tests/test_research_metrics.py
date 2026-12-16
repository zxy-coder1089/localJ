import unittest
from local.tools.study_metrics import risk_metrics, clustered_interval


class ResearchMetricTests(unittest.TestCase):
    def test_known_rank_and_precision(self):
        m = risk_metrics([.9,.8,.7,.6],[1,0,1,0])
        self.assertEqual(m['auroc'],.75)
        self.assertAlmostEqual(m['auprc_ap'],5/6)
        self.assertAlmostEqual(m['aurc'],1/3)

    def test_ties_do_not_leak_label_order(self):
        a = risk_metrics([0,0,0,0],[1,1,0,0])
        b = risk_metrics([0,0,0,0],[0,0,1,1])
        self.assertEqual(a,b)
        self.assertEqual(a['auroc'],.5)
        self.assertEqual(a['auprc_ap'],.5)
        self.assertEqual(a['aurc'],.5)

    def test_one_class_is_unavailable(self):
        m = risk_metrics([0,1],[0,0])
        self.assertIsNone(m['auroc'])
        self.assertIsNone(m['auprc_ap'])
        self.assertEqual(m['aurc'],0)

    def test_bootstrap_clusters_languages_by_question(self):
        rows = [{'qid':i,'correct':i%2} for i in range(4) for _ in range(2)]
        def verify(s):
            self.assertTrue(all(sum(r['qid']==qid for r in s)%2==0 for qid in range(4)))
            return sum(r['correct'] for r in s)/len(s)
        a = clustered_interval(rows,verify,repeats=20)
        self.assertEqual(a,clustered_interval(rows,verify,repeats=20))
