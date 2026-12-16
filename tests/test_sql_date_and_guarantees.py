"""Declared DATE codecs, explicit main-task guarantees and literal prefixes."""
from copy import deepcopy
import json
import unittest
from local.lab import problem_io as io,problem_packages as packages,sql_answers as sql,pipeline_jobs


class SQLDateAndGuarantees(unittest.TestCase):
    def test_public_date_codec_preserves_original_calendar_evidence(self):
        cases,comparison,warnings=io.official(1693);self.assertFalse(warnings)
        self.assertEqual(comparison['date_profile'],sql.DATE_PROFILE)
        case=cases[0];evidence=case['normalization_evidence'][0]
        self.assertEqual(case['args']['tables']['DailySales']['rows'][0][0],'2020-12-08')
        self.assertEqual(evidence['original_args']['tables']['DailySales']['rows'][0][0],'2020-12-8')
        self.assertEqual(case['expected']['rows'][0][0],'2020-12-08')
        self.assertIn(evidence['statement_excerpt'],io.description(1693))

    def test_date_codec_does_not_rewrite_ordinary_text_or_input_snapshots(self):
        case=deepcopy(io.official(1693)[0][0]);case.pop('normalization_evidence');case.pop('origin')
        case['args']['tables']['DailySales']['rows'][0][0]='2020-12-8'
        case['args']['tables']['DailySales']['rows'][0][1]='2020-12-8'
        before=deepcopy(case);result=io.reviewed_daily_date_case(case,io.description(1693))
        self.assertEqual(case,before);self.assertEqual(result['args']['tables']['DailySales']['rows'][0][1],'2020-12-8')
        self.assertEqual(result['args']['tables']['DailySales']['rows'][0][0],'2020-12-08')

    def test_date_calendar_and_canonical_admission_are_independent_of_model_validator(self):
        self.assertEqual(sql.canonical_day('2020-2-29'),'2020-02-29')
        self.assertIsNone(sql.canonical_day(None))
        with self.assertRaises(ValueError):sql.canonical_day('2019-2-29')
        with self.assertRaisesRegex(ValueError,'unverified'):sql.canonical_day('0001-1-1')
        descriptor=packages.describe(1693);args=deepcopy(descriptor['official'][0]['args'])
        args['tables']['DailySales']['rows'][0][0]='2020-12-8'
        accepted,rejected=packages.parse_inputs({'finish_reason':'stop','code':json.dumps({'cases':[{'args':args}]})},descriptor,set())
        self.assertFalse(accepted);self.assertIn('normalization',rejected[0]['reason'])

    def test_daily_sales_duplicates_and_null_ids_follow_distinct_semantics(self):
        args=deepcopy(io.official(1693)[0][0]['args'])
        args['tables']['DailySales']['rows']=[[None,'alpha',None,1],[None,'alpha',None,1],['2020-01-01','alpha',2,None],['2020-01-01','alpha',3,None]]
        self.assertEqual(sql.answer(1693,args)['rows'],[[None,'alpha',0,1],['2020-01-01','alpha',2,0]])

    def test_single_department_Y_is_rejected_and_only_valid_primary_choices_are_graded(self):
        descriptor=packages.describe(1789);args=deepcopy(descriptor['official'][0]['args'])
        args['tables']['Employee']['rows']=[[5,7,'Y']]
        self.assertFalse(sql.valid(1789,args))
        with self.assertRaisesRegex(ValueError,'rules rejected'):io.check_database_input(1789,args,descriptor['official'][0]['args'])
        args['tables']['Employee']['rows']=[[1,10,'N'],[2,20,'Y'],[2,21,'N']]
        self.assertEqual(sql.answer(1789,args)['rows'],[[1,10],[2,20]])
        args['tables']['Employee']['rows'][1][2]='N';self.assertFalse(sql.valid(1789,args))

    def test_bonus_literal_prefix_and_signed_odd_semantics(self):
        args=deepcopy(io.official(1873)[0][0]['args'])
        args['tables']['Employees']['rows']=[[1,'mike',100],[3,'Mike',300],[5,'M',500],[2,'Alice',200],[-3,'Bob',30],[7,'Bob',None],[9,None,900]]
        expected=sql.answer(1873,args)
        self.assertEqual(expected['rows'],[[-3,30],[1,100],[2,0],[3,0],[5,0],[7,None],[9,0]])
        namespace={};exec(sql.reference(1873,'python3'),namespace)
        self.assertEqual(namespace['solve'](args),expected)

    def test_old_date_source_contract_requires_explicit_migration(self):
        descriptor=deepcopy(packages.describe(1693));pipeline_jobs.review_source_contract(1693,descriptor)
        descriptor['comparison'].pop('date_profile')
        with self.assertRaises(pipeline_jobs.SourceContractReviewError):pipeline_jobs.review_source_contract(1693,descriptor)


if __name__=='__main__':unittest.main()
