from pathlib import Path
import unittest

from local.judge import load_cases
from local.lab.probes import digest, inputs
from local.lab.study_inputs import cases_for
from local.tools.selection_study import TOPICS, summarize
from local.tools.code_mue_study import PILOT_QIDS


class ProspectiveStudyTests(unittest.TestCase):
    def test_new_question_cohort_and_no_screening_leakage(self):
        self.assertEqual(len(TOPICS),10)
        self.assertFalse(set(TOPICS)&set(PILOT_QIDS))
        for qid in TOPICS:
            corpus=load_cases(qid)
            audit=cases_for(qid,20261015,[inputs(c) for c in corpus])
            self.assertGreaterEqual(len(audit),10)
            self.assertFalse({digest(inputs(c)) for c in audit}&{digest(inputs(c)) for c in corpus})

    def test_abstention_stays_in_all_group_denominator(self):
        rows=[{'qid':1,'language':'python3','audit_correct':[True,False],
               'advice_index':0,'advice_correct':1,'center_correct':0,'first_screened_correct':1},
              {'qid':2,'language':'python3','audit_correct':[False,False],
               'advice_index':None,'advice_correct':0,'center_correct':0,'first_screened_correct':0}]
        s=summarize(rows)
        self.assertEqual(s['advice_coverage'],.5)
        self.assertEqual(s['advice_correct_among_selected'],1)
        self.assertEqual(s['advice_correct_all_groups'],.5)
        self.assertEqual(s['random_expected_correct'],.25)

    def test_all_abstain_is_not_reported_as_perfect_accuracy(self):
        rows=[{'qid':1,'language':'python3','audit_correct':[False,False],
               'advice_index':None,'advice_correct':0,'center_correct':0,'first_screened_correct':0}]
        s=summarize(rows)
        self.assertEqual(s['advice_correct_all_groups'],0)
        self.assertIsNone(s['advice_correct_among_selected'])
