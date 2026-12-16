"""Regression witnesses for rates, official word revisions and complete IP checks."""
from copy import deepcopy
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from local.lab import problem_io as io, problem_packages as packages, sql_answers as sql, pipeline_jobs
from local.lab import sql_review_batch8 as reviewed


def database(qid, name, rows):
    args = deepcopy(io.official(qid)[0][0]['args'])
    args['tables'][name]['rows'] = rows
    return args


class ReviewedSQLBatch8(unittest.TestCase):
    def test_independent_controller_reproduces_public_examples(self):
        from local.lab.portable_judging import compare
        for qid in reviewed.QIDS:
            cases, comparison, warnings = io.official(qid)
            self.assertFalse(warnings)
            for case in cases:
                with self.subTest(qid=qid):
                    self.assertTrue(compare(qid, sql.answer(qid, case['args']), case, comparison))

    def test_confirmation_exact_half_up_and_near_boundary_values(self):
        args = database(1934, 'Signups', [[i, '2020-01-01 00:00:00'] for i in range(1, 6)])
        rows = []
        for user, yes, n in ((1, 1, 8), (2, 29, 200), (3, 51, 101), (4, 1, 201)):
            rows.extend([[user, f'2021-01-01 00:{i//60:02}:{i%60:02}', 'confirmed' if i < yes else 'timeout'] for i in range(n)])
        args['tables']['Confirmations']['rows'] = rows
        self.assertEqual(sql.answer(1934, args)['rows'], [[1, .13], [2, .15], [3, .5], [4, 0.0], [5, 0.0]])

    def test_confirmation_foreign_keys_duplicates_and_no_invented_chronology(self):
        args = database(1934, 'Signups', [[1, '2022-01-01 00:00:00']])
        args['tables']['Confirmations']['rows'] = [[1, '2021-01-01 00:00:00', 'confirmed']]
        self.assertTrue(sql.valid(1934, args))  # No main-statement temporal ordering guarantee.
        args['tables']['Confirmations']['rows'].append([1, '2021-01-01 00:00:00', 'timeout'])
        self.assertFalse(sql.valid(1934, args))
        args['tables']['Confirmations']['rows'] = [[2, '2021-01-01 00:00:00', 'confirmed']]
        with self.assertRaisesRegex(ValueError, 'rules rejected'):
            io.check_database_input(1934, args, io.official(1934)[0][0]['args'])

    def test_official_words_preserve_nonletters_and_require_complete_hyphen_grammar(self):
        cases = {'@MiXeD-Case': '@MiXeD-Case', '-MiXeD': '-MiXeD', 'x--Y': 'X--y',
                 'a/b-C': 'A/b-c', 'FR-ONT-end': 'Fr-Ont-End', 'FOO\\BAR': 'Foo\\bar', '': ''}
        args = database(3374, 'user_content', [[i, text] for i, text in enumerate(cases)])
        self.assertEqual([r[2] for r in sql.answer(3374, args)['rows']], list(cases.values()))
        args['tables']['user_content']['rows'] = [[1, '  heLLo   woRLD  ']]
        self.assertEqual(sql.answer(3374, args)['rows'][0][2], '  Hello   World  ')

    def test_word_query_has_no_required_result_row_order(self):
        from local.lab.portable_judging import compare
        args = database(3374, 'user_content', [[9, 'hELLO'], [1, 'wORLD']])
        expected = sql.answer(3374, args)
        reordered = {**expected, 'rows': deepcopy(list(reversed(expected['rows'])))}
        comparison = io.official(3374)[1]
        self.assertTrue(comparison['unordered_rows'])
        self.assertTrue(compare(3374, reordered, {'args': args, 'expected': expected}, comparison))
        reordered['rows'][0][2] = 'incorrect'
        self.assertFalse(compare(3374, reordered, {'args': args, 'expected': expected}, comparison))

    def test_all_four_octets_and_explicit_digit_guarantee(self):
        ips = ['0.0.0.0', '255.255.255.255', '999.1.1.1', '1.999.1.1', '1.1.999.1',
               '1.1.1.999', '1.2.3.01', '1.2.3', '1.2.3.4.5']
        args = database(3451, 'logs', [[i, ip, 200] for i, ip in enumerate(ips)])
        self.assertEqual({r[0] for r in sql.answer(3451, args)['rows']}, set(ips[2:]))
        for value in ('a.b.c.d', '1..2.3', '1.2.3.0001', ''):
            args['tables']['logs']['rows'] = [[1, value, 200]]
            self.assertFalse(sql.valid(3451, args))

    def test_email_suffix_is_literal_and_newline_cannot_match_end_anchor(self):
        rows = [[1, 'A_9@ABC.com'], [2, 'a@site.COM'], [3, 'a@site.com\n'],
                [4, 'a@si2te.com'], [5, '_@a.com']]
        args = database(3436, 'Users', rows)
        self.assertEqual(sql.answer(3436, args)['rows'], [rows[0], rows[4]])
        for mail in ('a@é.com', '@site.com'):
            args['tables']['Users']['rows'] = [[1, mail]]
            with self.assertRaisesRegex(ValueError, 'unverified'):
                sql.valid(3436, args)

    def test_scope_limits_are_explicit_and_revision_baseline_is_checked(self):
        args = database(3374, 'user_content', [[1, 'a' * 1001]])
        with self.assertRaisesRegex(ValueError, 'unverified'):
            sql.valid(3374, args)
        revision = io.statement_revision(3374)
        self.assertEqual(revision['source']['questionFrontendId'], '3374')
        self.assertIn('leave the entire word unchanged', io.description(3374))
        with self.assertRaisesRegex(ValueError, 'baseline'):
            io.statement_revision(3374, base='modified problem statement')
        self.assertIsNone(io.statement_revision(1693))

    def test_old_profiles_require_explicit_source_contract_migration(self):
        for qid, field in ((1934, 'numeric_profile'), (3374, 'text_case_profile'), (3451, 'input_rule_profile')):
            descriptor = packages.describe(qid)
            pipeline_jobs.review_source_contract(qid, descriptor)
            descriptor['comparison'].pop(field)
            with self.assertRaises(pipeline_jobs.SourceContractReviewError):
                pipeline_jobs.review_source_contract(qid, descriptor)

    def seeded_package(self, folder, *, wrong_extra=False):
        from local.lab.behavior import sha
        descriptor = packages.describe(3451)
        inputs = []
        for ip in ('1.2.3.4', '1.2.3.999'):
            args = database(3451, 'logs', [[1, ip, 200]])
            inputs.append({'args': args, 'expected': sql.answer(3451, args),
                           'origin': 'model_input_independent_execution' if not inputs else 'reviewed_batch8_boundary'})
        if wrong_extra:
            inputs[1]['expected'] = {'columns': ['ip', 'invalid_count'], 'rows': []}
        draft = {'version': packages.VERSION, 'qid': 3451, 'binding': packages.binding(3451, 'fixture', descriptor),
                 'descriptor': descriptor, 'accepted': inputs[:1], 'reviewed_extras': inputs[1:],
                 'oracles': [{'language': lang, 'code': 'fixture', 'code_sha256': sha('fixture')} for lang in ('python3', 'sqlite')],
                 'validator': {'code': 'fixture'}, 'attempts': [], 'rejected': []}
        path = Path(folder) / 'pending/3451.json'
        path.parent.mkdir()
        path.write_text(json.dumps(draft), encoding='utf8')
        return descriptor

    def test_reviewed_extra_cannot_supply_a_wrong_answer_before_publication(self):
        from local.lab import portable_judging
        with tempfile.TemporaryDirectory() as folder:
            descriptor = self.seeded_package(folder, wrong_extra=True)
            with patch.object(portable_judging, 'execute', side_effect=AssertionError('must reject before execution')):
                with self.assertRaisesRegex(ValueError, 'independent answer evidence'):
                    packages.build(3451, descriptor, {}, 1, 'fixture', directory=folder, auto=False)
            self.assertFalse((Path(folder) / '3451.json').exists())

    def test_reviewed_extra_is_in_all_gates_without_inflating_model_input_count(self):
        from local.lab import portable_judging
        executed = []
        def gate(qid, lang, code, cases, comparison, **kwargs):
            executed.append(deepcopy(cases))
            return {'ac_status': 'Accepted'}
        with tempfile.TemporaryDirectory() as folder:
            descriptor = self.seeded_package(folder)
            with patch.object(portable_judging, 'execute', side_effect=gate), patch.object(packages, 'generate', side_effect=AssertionError('no model calls')):
                row = packages.build(3451, descriptor, {}, 1, 'fixture', directory=folder, auto=False)
            self.assertEqual(row['generated_count'], 1)
            self.assertEqual(row['reviewed_added_case_count'], 1)
            self.assertEqual(len(row['cases']), len(descriptor['official']) + 2)
            self.assertEqual(len(executed), 2)
            self.assertTrue(all(rows == row['cases'] for rows in executed))


if __name__ == '__main__':
    unittest.main()
