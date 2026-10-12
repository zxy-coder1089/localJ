"""Database mutations must be detected independently of the importing code."""
import json
import sqlite3
import unittest

from local.dashboard.scripts.import_local_results import SCHEMA
from local.tools.verify_dashboard import reconcile


class DashboardReconciliationTest(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(':memory:')
        self.addCleanup(self.db.close)
        self.db.executescript(SCHEMA)
        self.db.execute('INSERT INTO problems(qid,in_ft_test,corpus_cases) VALUES(1,1,2)')
        self.sources, self.raw = [], []
        for lang, lc, local, status in [('c', 'Accepted', 'Accepted', 'current'),
                                       ('cpp', 'Accepted', 'Wrong Answer', 'current'),
                                       ('java', '', 'Accepted', 'current'),
                                       ('python3', 'Accepted', 'Accepted', 'stale')]:
            key = dict(model='m', task='gen', qid=1, lang=lang, src_lang='', tgt_lang='', cand=1)
            self.sources.append(dict(key, leetcode=lc))
            r = dict(key, state='SUCCESS', ac_status=local, total_testcases=2, total_correct=2 if local=='Accepted' else 0,
                     runtime='2 ms', memory='1 MB', identity_status=status, _identity={'test': 'evidence'})
            self.raw.append(r)
            from local.tools.verify_dashboard import classify
            self.db.execute('INSERT INTO slots(model,task,qid,lang,src_lang,tgt_lang,cand,leetcode,local,klass,'
                            'has_corpus,lc_origin,local_origin,stale,identity_status) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)',
                            ('m','gen',1,lang,'','',1,lc,local,classify(lc,local,True),1,'submissions','all_models',int(status!='current'),status))
            row = {k:v for k,v in r.items() if k!='_identity'}
            row.update(run_name='m_local', identity_json=json.dumps(r['_identity']))
            columns = ','.join(row)
            self.db.execute(f'INSERT INTO local_results({columns}) VALUES({",".join("?" for _ in row)})', list(row.values()))

    def audit(self):
        return reconcile(self.db, self.sources, self.raw, {1}, {}, {1: 2})

    def test_exact_alignment_and_no_lc_denominator(self):
        errors, report = self.audit()
        self.assertEqual(errors, [])
        self.assertEqual(report['coverage']['current'], 3)
        self.assertEqual(report['metrics']['comparable_slots'], 2)
        self.assertEqual(report['metrics']['no_lc'], 1)
        self.assertEqual(report['metrics']['false_reject_rate'], .5)

    def test_detects_missing_and_duplicate_import_rows(self):
        self.db.execute("DELETE FROM local_results WHERE lang='c'")
        self.assertTrue(any('raw/local_results set differs' in e for e in self.audit()[0]))
        self.db.execute("INSERT INTO slots(model,task,qid,lang,src_lang,tgt_lang,cand,lc_origin) VALUES('m','gen',1,'cpp','','',1,'submissions')")
        self.assertTrue(any('duplicate slot' in e for e in self.audit()[0]))

    def test_detects_verdict_classification_identity_and_policy_tampering(self):
        changes = ["UPDATE slots SET leetcode='Wrong Answer' WHERE lang='c'",
                   "UPDATE slots SET klass='agrees' WHERE lang='cpp'",
                   "UPDATE slots SET identity_status='current' WHERE lang='python3'",
                   "UPDATE local_results SET identity_json='{}' WHERE lang='c'",
                   "INSERT INTO excluded_models VALUES('m','invented policy')"]
        for sql in changes:
            with self.subTest(sql=sql):
                self.db.execute('SAVEPOINT mutation')
                self.db.execute(sql)
                self.assertTrue(self.audit()[0])
                self.db.execute('ROLLBACK TO mutation')
                self.db.execute('RELEASE mutation')


if __name__ == '__main__':
    unittest.main()
