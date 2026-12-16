"""Native SQL result contracts and failure boundaries; real sandbox QA is separate."""
from copy import deepcopy
from datetime import date
from decimal import Decimal
import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from local.lab import mysql_runtime as mysql,problem_io,problem_packages,portable_judging


class MySQLContracts(unittest.TestCase):
    def test_native_schema_preserves_declared_text_dates_and_keys(self):
        cases,_,_=problem_io.official(601)
        ddl=mysql.schema(601,cases[0]['args'])[0]['ddl']
        self.assertIn('`visit_date` DATE',ddl)
        self.assertNotIn('PRIMARY KEY',ddl)  # q601 states a unique date, not a primary key.
        cases,_,_=problem_io.official(180)
        ddl=mysql.schema(180,cases[0]['args'])[0]['ddl']
        self.assertIn('`num` VARCHAR',ddl)
        self.assertNotIn('`num` INT',ddl)
        self.assertIn('PRIMARY KEY (`id`)',ddl)
        cases,_,_=problem_io.official(1484)
        self.assertIn('`sell_date` DATE',mysql.schema(1484,cases[0]['args'])[0]['ddl'])

    def test_enum_schema_uses_reviewed_values(self):
        cases,_,_=problem_io.official(627)
        self.assertIn("`sex` ENUM('m','f')",mysql.schema(627,cases[0]['args'])[0]['ddl'])

    def test_mysql_typed_results_do_not_guess_numeric_text(self):
        self.assertEqual(mysql.value('001'),'001')
        self.assertEqual(mysql.value(Decimal('12000000000000000001')),12000000000000000001)
        self.assertEqual(mysql.value(Decimal('4.125')),4.125)
        self.assertEqual(mysql.value(date(2020,1,2)),'2020-01-02')
        self.assertIsNone(mysql.value(None))
        for invalid in (Decimal('NaN'),float('inf')):
            with self.assertRaises(ValueError):mysql.value(invalid)

    def test_actual_command_excludes_comments_strings_and_nested_ctes(self):
        for code,expected in [
            ("/* DELETE FROM X */ SELECT 'UPDATE' AS value",'SELECT'),
            ("WITH t AS (SELECT 'DELETE') SELECT * FROM t",'SELECT'),
            ('WITH t AS (SELECT 1) DELETE p FROM Person p JOIN t','DELETE'),
            ('(SELECT name FROM Users ORDER BY name LIMIT 1) UNION ALL (SELECT title FROM Movies LIMIT 1)','SELECT'),
            ('((SELECT 1))','SELECT'),
            ('WITH t AS (SELECT 1) UPDATE Salary SET sex=sex','UPDATE'),
            ('-- SELECT\nUPDATE Salary SET sex=sex','UPDATE'),
            ('CREATE FUNCTION getNthHighestSalary(N INT) RETURNS INT RETURN 0','CREATE'),
            ('EXPLAIN SELECT 1','EXPLAIN')]:
            with self.subTest(code=code):self.assertEqual(mysql.command(code),expected)
        with self.assertRaises(ValueError):mysql.quote('x\0y')
        self.assertEqual(mysql.quote('a`b'),'`a``b`')

    def test_native_mysql_language_and_translation_contracts(self):
        self.assertIn('mysql',problem_io.languages(601))
        self.assertIn('sqlite',problem_io.languages(601))
        self.assertNotIn('mysql',problem_io.languages(1))
        descriptor=problem_packages.describe(177)
        self.assertEqual(problem_packages.code_interface(177,'mysql'),'mysql')
        text=problem_packages.prompt_for(177,'mysql',descriptor,interface='mysql')
        self.assertIn('CREATE FUNCTION getNthHighestSalary',text)

    def test_runtime_pins_a_fully_qualified_platform_reference(self):
        image='docker.io/library/mysql@sha256:'+'a'*64
        short=image.removeprefix('docker.io/library/')
        with tempfile.TemporaryDirectory() as folder:
            config=Path(folder)/'runtime.json';client=Path(folder)/'client.whl';client.write_bytes(b'fixture')
            config.write_text(json.dumps({'image':image,'mysql_version':'8.0.36'}),encoding='utf8')
            info=[{'Id':'sha256:test','RepoDigests':[short]}]
            with patch.object(mysql,'CONFIG',config),patch.object(mysql,'CLIENT',client),patch.object(mysql,'CLIENT_SHA256',hashlib.sha256(b'fixture').hexdigest()),patch.object(mysql.source_guard,'register'),patch.object(mysql,'_docker',return_value=json.dumps(info)) as docker:
                result=mysql.identity()
                docker.assert_called_once_with('image','inspect',image)
                self.assertEqual(result['image'],image)
                docker.return_value=json.dumps([{'Id':'sha256:test','RepoDigests':['mysql@sha256:'+'b'*64]}])
                with self.assertRaisesRegex(ValueError,'digest mismatch'):mysql.identity()
                config.write_text(json.dumps({'image':short,'mysql_version':'8.0.36'}),encoding='utf8')
                with self.assertRaisesRegex(ValueError,'official image digest'):mysql.identity()

    def fake_session(self,outputs):
        class Session:
            environment={'mysql_version':'8.0.36'}
            columns=[];schemas=[];runtime_ms=1
            def __init__(self,*args,**kwargs):pass
            def __enter__(self):return self
            def __exit__(self,*args):pass
            def run_case(self,code,args,comparison,index):
                item=outputs[index]
                if isinstance(item,Exception):raise item
                return deepcopy(item)
        return Session

    def test_first_wrong_answer_stops_full_judging(self):
        d=problem_packages.describe(180);case=d['official'][0]
        wrong={'columns':['ConsecutiveNums'],'rows':[[1]]}
        with patch.object(mysql,'Session',self.fake_session([wrong,RuntimeError('must not execute')])):
            result=portable_judging.execute(180,'mysql','SELECT 1',[case,case],d['comparison'])
        self.assertEqual(result['ac_status'],'Wrong Answer')
        self.assertEqual(result['total_correct'],0)
        self.assertEqual(result['version'],'full-corpus-mysql-v1')
        self.assertEqual(result['_meta']['comparison']['dialect'],'mysql')
        self.assertFalse(result['_meta']['expected_answers_entered_database'])

    def test_candidate_timeout_and_infrastructure_failure_are_separate(self):
        d=problem_packages.describe(180);cases=d['official']
        with patch.object(mysql,'Session',self.fake_session([mysql.SQLFailure('budget','Time Limit Exceeded')])):
            result=portable_judging.execute(180,'mysql','SELECT 1',cases,d['comparison'])
        self.assertEqual(result['ac_status'],'Time Limit Exceeded')
        with patch.object(mysql,'Session',self.fake_session([ValueError('transport incomplete')])):
            with self.assertRaisesRegex(ValueError,'transport incomplete'):
                portable_judging.execute(180,'mysql','SELECT 1',cases,d['comparison'])

    def test_invalid_input_never_reaches_mysql(self):
        d=problem_packages.describe(180);cases=deepcopy(d['official'])
        cases[0]['args']['tables']['Logs']['rows'][0][1]=1
        with patch.object(mysql,'Session') as runtime:
            with self.assertRaisesRegex(ValueError,'cell type'):
                portable_judging.execute(180,'mysql','SELECT 1',cases,d['comparison'])
            runtime.assert_not_called()


if __name__=='__main__':unittest.main()
