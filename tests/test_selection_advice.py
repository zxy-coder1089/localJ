from copy import deepcopy
import hashlib
import json
from pathlib import Path
import tempfile
import unittest

from local.lab.metrics import analyze
from local.lab.selection import recommend
from local.lab.storage import Store


def candidate(index, outputs, *, passed=True):
    code=f'# candidate {index}'
    return {'id':str(index),'index':index,'code':code,'code_sha256':hashlib.sha256(code.encode()).hexdigest(),
            'generation_state':'succeeded','outcomes':[{'kind':'value','value':v,'semantic_key':str(v)} for v in outputs],
            'validation_passed':passed,'verdict':{'state':'SUCCESS','ac_status':'Accepted' if passed else 'Wrong Answer',
                                                  'total_testcases':3,'total_correct':3 if passed else 0}}


def group(candidates):
    return {'candidates':candidates,'metrics':analyze(candidates),'validation_count':3,'probe_count':2}


class SelectionTests(unittest.TestCase):
    def test_common_wrong_center_is_not_recommended(self):
        g=group([candidate(i,[0,0],passed=False) for i in range(1,4)]+[candidate(i,[1,1]) for i in range(4,6)])
        before=deepcopy(g)
        advice=recommend(g,expected_count=5)
        self.assertEqual(advice['candidate_index'],4)
        self.assertFalse(advice['same_as_behavior_center'])
        self.assertEqual(g,before)
        self.assertEqual(g['metrics'],analyze(deepcopy(g['candidates'])))

    def test_all_fail_abstains_even_at_zero_uncertainty(self):
        g=group([candidate(i,[0,0],passed=False) for i in (1,2)])
        self.assertEqual(g['metrics']['uncertainty'],0)
        advice=recommend(g)
        self.assertEqual(advice['state'],'abstained')
        self.assertIsNone(advice['candidate_id'])

    def test_each_risk_blocks_recommendation(self):
        modifications=[lambda c:c.update(code='edited source'),
                       lambda c:c.update(generation_state='failed'),
                       lambda c:c.update(finish_reason='length'),
                       lambda c:c['verdict'].update(total_testcases=0,total_correct=0),
                       lambda c:c['verdict'].update(total_testcases=1,total_correct=1),
                       lambda c:c['verdict'].update(state='FAILED'),
                       lambda c:c['verdict'].update(total_correct=2),
                       lambda c:c.update(validation_passed=False),
                       lambda c:c['outcomes'][0].update(kind='timeout'),
                       lambda c:c['outcomes'].pop(),
                       lambda c:c.update(metamorphic=[{'state':'violated'}]),
                       lambda c:c.update(metamorphic=[{'state':'execution_failure'}])]
        for modify in modifications:
            g=group([candidate(1,[1,1]),candidate(2,[1,1])])
            for c in g['candidates']:modify(c)
            with self.subTest(modify=modify):self.assertEqual(recommend(g)['state'],'abstained')

    def test_incomplete_group_and_stable_ties(self):
        g=group([candidate(1,[1,1]),candidate(2,[1,1])])
        self.assertEqual(recommend(g,expected_count=3)['state'],'incomplete')
        for c in g['candidates']:c['centrality']=.5
        self.assertEqual(recommend(g)['candidate_index'],1)

    def test_legacy_get_does_not_rewrite_database(self):
        with tempfile.TemporaryDirectory() as tmp:
            store=Store(Path(tmp)/'test.sqlite3')
            job=store.create_job('legacy',{'num_candidates':2})
            data={'groups':[group([candidate(1,[1,1]),candidate(2,[1,1])])]}
            store.write_job(job['id'],result=data,state='completed')
            with store.connect() as con:before=con.execute('select result from jobs where id=?',(job['id'],)).fetchone()[0]
            view=store.job(job['id'])
            advice=view['result']['groups'][0]['selection_advice']
            self.assertEqual(advice['provenance'],'derived_from_saved_evidence')
            with store.connect() as con:after=con.execute('select result from jobs where id=?',(job['id'],)).fetchone()[0]
            self.assertEqual(before,after)
            self.assertNotIn('selection_advice',json.loads(after)['groups'][0])
