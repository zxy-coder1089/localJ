"""Native SQL boundaries discovered during real model-driven batch 6."""
from copy import deepcopy
import unittest

from local.lab import sql_answers as sql,problem_io as io,problem_packages as packages,pipeline_jobs


class SQLNumericProfiles(unittest.TestCase):
    def percent(self,n,count):
        args=deepcopy(io.official(1633)[0][0]['args'])
        args['tables']['Users']['rows']=[[i,'U'+str(i)] for i in range(n)]
        args['tables']['Register']['rows']=[[7,i] for i in range(count)]
        return args

    def activity(self,pairs):
        args=deepcopy(io.official(1661)[0][0]['args'])
        args['tables']['Activity']['rows']=[[0,i,k,v] for i,(start,end) in enumerate(pairs) for k,v in (('start',start),('end',end))]
        return args

    def test_percentage_uses_half_up_and_frozen_native_division_profile(self):
        self.assertEqual(sql.answer(1633,self.percent(32,1))['rows'],[[7,3.13]])
        self.assertEqual(sql.answer(1633,self.percent(64,1))['rows'],[[7,1.56]])
        self.assertEqual(io.official(1633)[1]['numeric_profile'],sql.PERCENT_PROFILE)
        self.assertEqual(sql.answer(1633,self.percent(0,0))['rows'],[])

    def test_percentage_integer_and_decimal_implementations_agree(self):
        space={};exec(sql.reference(1633,'python3'),space)
        for n,count in [(n,k) for n in (3,7,16,32,64,101,1001,1999,2000) for k in (1,n//2,n)]:
            args=self.percent(n,count)
            self.assertEqual(sql.answer(1633,args),space['solve'](args))

    def test_float32_conversion_precedes_duration_and_rounding(self):
        for pair,wanted in (((1,1.0005),0.),((0,.0045),.004),((0,.0005),.001),((1,2),1.)):
            args=self.activity([pair]);self.assertEqual(sql.answer(1661,args)['rows'],[[0,wanted]])
        self.assertEqual(io.official(1661)[1]['numeric_profile'],sql.ACTIVITY_PROFILE)

    def test_float32_exact_fraction_and_binary_implementations_agree(self):
        space={};exec(sql.reference(1661,'python3'),space)
        for seed in range(1,51):
            args=self.activity([(i/1000,(i+seed)/1000) for i in range(seed)])
            self.assertEqual(sql.answer(1661,args),space['solve'](args))

    def test_unproved_native_numeric_families_remain_explicitly_unverified(self):
        with self.assertRaisesRegex(ValueError,'collapse'):
            sql.answer(1661,self.activity([(100000000,100000000.1)]))
        with self.assertRaisesRegex(ValueError,'not proved exact'):
            sql.answer(1661,self.activity([(0,1e-40),(0,1e30)]))
        args=self.activity([(1,2)]);args['tables']['Activity']['rows'].pop()
        self.assertFalse(sql.valid(1661,args))

    def test_email_requires_exact_ascii_prefix_and_domain_including_line_endings(self):
        args=deepcopy(io.official(1517)[0][0]['args'])
        mails=['A.z_-9@leetcode.com','a@LeetCode.com','a@leetcode.com\n','a@leetcode.com\r\n','é@leetcode.com','a@leetcode.com',None]
        args['tables']['Users']['rows']=[[i,'User',mail] for i,mail in enumerate(mails)]
        expected=sql.answer(1517,args)
        self.assertEqual([r[0] for r in expected['rows']],[0,5])
        space={};exec(sql.reference(1517,'python3'),space)
        self.assertEqual(expected,space['solve'](args))

    def test_public_product_spelling_is_preserved_with_original_evidence(self):
        cases,_,warnings=io.official(1484);self.assertFalse(warnings)
        case=cases[0]
        self.assertEqual(case['expected']['rows'][0][2],'Basketball,Headphone,T-Shirt')
        evidence=case['normalization_evidence'][0]
        self.assertEqual(evidence['original_expected']['rows'][0][2],'Basketball,Headphone,T-shirt')
        self.assertIn(evidence['statement_excerpt'],io.description(1484))
        self.assertEqual(case['origin'],'official_example_reviewed_spelling_correction')

    def test_public_typo_correction_cannot_rewrite_other_strings_without_evidence(self):
        case=io.official(1484)[0][0];old=case['normalization_evidence'][0]['original_expected'];args=deepcopy(case['args'])
        args['tables']['Activities']['rows'][-1][1]='T-shirt'
        with self.assertRaisesRegex(ValueError,'evidence'):io.reviewed_products_public(args,old,io.description(1484))
        fixed,evidence=io.reviewed_products_public(case['args'],case['expected'],io.description(1484))
        self.assertEqual(fixed,case['expected']);self.assertFalse(evidence)

    def test_old_numeric_and_typo_contracts_do_not_issue_new_verdicts(self):
        for qid in (1633,1661,1484):
            descriptor=deepcopy(packages.describe(qid));pipeline_jobs.review_source_contract(qid,descriptor)
            if qid==1484:descriptor['official'][0]['expected']=descriptor['official'][0]['normalization_evidence'][0]['original_expected']
            else:descriptor['comparison'].pop('numeric_profile')
            with self.assertRaises(pipeline_jobs.SourceContractReviewError):pipeline_jobs.review_source_contract(qid,descriptor)


if __name__=='__main__':unittest.main()
