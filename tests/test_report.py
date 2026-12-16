"""Report rendering: derived tasks, counterexample honesty, advisories, escaping."""
import unittest

from local.lab import report


def job(**overrides):
    base = {'id': 'j1', 'title': 'task', 'state': 'completed', 'created_at': '2026-10-18T00:00:00Z',
            'spec': {'qids': [1934], 'model_ids': ['m1'], 'languages': ['mysql']},
            'result': {'groups': []}}
    base.update(overrides)
    return base


def rejudge_result(**overrides):
    base = {'kind': 'rejudge', 'parent_job_id': 'p1', 'model_calls': 0,
            'corpus': {'mode': 'frozen', 'cases': 18, 'sha256': 'a' * 64},
            'executor': {'path': 'native_deterministic', 'adapter_sha256': 'b' * 16},
            'verdict': {'ac_status': 'Wrong Answer', 'total_correct': 7, 'total_testcases': 18, 'version': 'v'},
            'first_failure': {'case': 8, 'args': {'x': 1}, 'expected': 2, 'actual': 99,
                              'actual_source': 'collected'},
            'note': 'zero model calls'}
    base.update(overrides)
    return base


class RejudgeReportTest(unittest.TestCase):
    def setUp(self):
        spec = {'kind': 'rejudge', 'qid': 1934, 'language': 'mysql',
                'code': 'SELECT 1', 'frozen': {'execution_path': 'native_deterministic'}}
        self.html = report.render(job(spec=spec, result=rejudge_result()), lang='zh')

    def test_shows_saved_source_and_execution_config(self):
        self.assertIn('SELECT 1', self.html)
        self.assertIn('native_deterministic', self.html)
        self.assertIn('执行配置', self.html)

    def test_shows_the_real_actual_value(self):
        self.assertIn('实际值', self.html)
        self.assertIn('99', self.html)
        self.assertIn('actual_source=collected', self.html)

    def test_marks_missing_actual_value(self):
        result = rejudge_result(first_failure={'case': 8, 'args': {'x': 1}, 'expected': 2,
                                               'actual': None, 'actual_source': 'not_collected'})
        spec = {'kind': 'rejudge', 'qid': 1934, 'language': 'mysql', 'code': 'SELECT 1'}
        html = report.render(job(spec=spec, result=result), lang='zh')
        self.assertIn('未采集', html)
        self.assertIn('actual_source=not_collected', html)

    def test_no_counterexample_claims_when_absent(self):
        spec = {'kind': 'rejudge', 'qid': 1934, 'language': 'mysql', 'code': 'SELECT 1'}
        result = rejudge_result(first_failure=None)
        html = report.render(job(spec=spec, result=result), lang='zh')
        self.assertNotIn('首个失败用例', html)


class ResumeReportTest(unittest.TestCase):
    def test_shows_parent_reuse_and_zero_model(self):
        spec = {'kind': 'resume', 'resume_parent_job_id': 'p9', 'resume_reused_candidates': 3,
                'model_budget': {'state': 'zero_model', 'policy': 'generation_and_corpus_rebuild_are_not_resumed'}}
        result = {'kind': 'resume', 'resumed_from': 'p9', 'model_calls': 0, 'groups': [], 'inputs': []}
        html = report.render(job(spec=spec, result=result), lang='zh')
        self.assertIn('p9', html)
        self.assertIn('复用父任务', html)
        self.assertIn('3', html)
        self.assertIn('派生任务', html)


class AdvisoriesAndFootersTest(unittest.TestCase):
    def test_advisories_render_fields_not_a_dict_blob(self):
        advisory = {'qid': 602, 'status': 'invalidated_corpus', 'reason_code': 'reviewed_input_error',
                    'cases_sha256': 'c' * 64}
        html = report.render(job(), lang='zh', advisories=[advisory])
        self.assertIn('语料提示', html)
        self.assertIn('qid=602', html)
        self.assertNotIn("{&#x27;qid&#x27;", html)

    def test_footer_distinguishes_live_from_legacy(self):
        live = report.render(job(result=rejudge_result()), lang='zh')
        legacy = report.render(job(result={}), lang='zh')
        self.assertIn('本任务产生的执行记录', live)
        self.assertIn('历史记录', legacy)

    def test_translation_report_keeps_source_and_per_input(self):
        spec = {'qids': [1], 'languages': ['java'], 'task': 'trans', 'model_ids': ['m']}
        result = {'groups': [{'qid': 1, 'language': 'java', 'source_language': 'python3',
                              'source_code': 'def solve(x):\n    return x', 'source_sha256': 'd' * 64,
                              'source_outcomes': [{'kind': 'value', 'value': 1, 'semantic_key': '1'}],
                              'candidates': [{'code': 'class S{}', 'code_sha256': 'e' * 64,
                                              'outcomes': [{'kind': 'value', 'value': 2, 'semantic_key': '2'}],
                                              'translation_preservation': 0.0,
                                              'corpus_verdict': {'ac_status': 'Wrong Answer',
                                                                 'total_correct': 0, 'total_testcases': 1}}]}],
                  'cross_language': []}
        html = report.render(job(spec=spec, result=result), lang='zh')
        self.assertIn('def solve(x)', html)
        self.assertIn('0.0000', html)
        self.assertIn('逐输入对比', html)

    def test_no_scripts_or_external_resources(self):
        html = report.render(job(result=rejudge_result()), lang='zh', children=['c1'])
        self.assertNotIn('<script', html.lower())
        self.assertNotIn('src="http', html)
        self.assertNotIn('href="http', html)


class AnswerEvidenceReportTest(unittest.TestCase):
    def _job(self, evidence):
        spec = {'qids': [1], 'languages': ['python3'], 'model_ids': ['m']}
        result = {'groups': [{'qid': 1, 'language': 'python3', 'answer_evidence': evidence,
                              'candidates': [{'code': 'x', 'code_sha256': 'a' * 64,
                                              'corpus_verdict': {'ac_status': 'Accepted',
                                                                 'total_correct': 1, 'total_testcases': 1}}]}]}
        return report.render(job(spec=spec, result=result), lang='zh')

    def test_new_evidence_shows_source_sha_and_gates(self):
        html = self._job({'evidence_level': 'official_examples_only',
                          'answer_source': 'statement official examples',
                          'cases_sha256': 'abcdef1234567890',
                          'reference_languages': ['python3'],
                          'limitations': ['finite_tests_not_proof'],
                          'language_gates': {'cpp': {'gate': 'Compile Error', 'correct': 0, 'total': 2}}})
        self.assertIn('答案依据', html)
        self.assertIn('official_examples_only', html)
        self.assertIn('statement official examples', html)
        self.assertIn('abcdef1234567890', html)
        self.assertIn('Compile Error', html)
        self.assertIn('finite_tests_not_proof', html)
        # Languages with no gate must be named, not implied to pass.
        self.assertIn('csharp', html)

    def test_legacy_evidence_still_renders(self):
        html = self._job({'evidence_level': 'executed_oracle_agreement',
                          'reference_languages': ['python3', 'cpp'],
                          'limitations': []})
        self.assertIn('答案依据', html)
        self.assertIn('cpp, python3', html)  # rendered sorted, not in input order

    def test_absent_evidence_renders_nothing(self):
        html = self._job(None)
        self.assertNotIn('答案依据', html)


if __name__ == '__main__':
    unittest.main()
