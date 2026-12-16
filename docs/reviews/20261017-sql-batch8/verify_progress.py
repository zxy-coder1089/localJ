"""Read-only verification of this finite stage; the full catalog goal stays open."""
from copy import deepcopy
from datetime import datetime, timezone
import json
from pathlib import Path
import re
import sqlite3
import sys
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[4]
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(HERE))
from local.harness.identity import image_digest, judge_source_closure
from local.lab import problem_packages as packages, mysql_packages, sql_answers, problem_io
from local.lab.behavior import sha
from local.tools.build_dashboard import current_build_id
from check_boundaries import fixture, QIDS


def load(path):
    return json.loads(Path(path).read_text(encoding='utf8'))


def save(name, value):
    (HERE / name).write_text(json.dumps(value, ensure_ascii=False, indent=2) + '\n', encoding='utf8')


def api(path):
    with urlopen('http://127.0.0.1:8090/api/v1/' + path, timeout=180) as response:
        return json.load(response)


def boundary_summary():
    records = load(HERE / 'boundary-checks.json')['checks']
    expected = set()
    for qid in QIDS:
        package = load(packages.DATA_DIR / f'{qid}.json')
        case = fixture(qid, package['descriptor']['official'][0]['args'])
        programs = [(o['language'], o['code'], 'published_answer_oracle') for o in package['oracles']]
        programs.append(('python3', package['validator']['code'], 'published_constraint_validator'))
        gate = load(mysql_packages.DATA_DIR / f'{qid}.json')
        programs.append(('mysql', gate['oracle']['code'], 'published_native_reference'))
        for language, code, role in programs:
            cases = [{'args': case['args'], 'expected': True}] if role == 'published_constraint_validator' else [case]
            expected.add((qid, role, language, sha(code), sha(cases)))
    key = lambda r: (r['qid'], r['role'], r['language'], r['source_sha256'], r['cases_sha256'])
    current = [r for r in records if key(r) in expected]
    retired = [r for r in records if key(r) not in expected]
    assert {key(r) for r in current} == expected
    assert all(r['passed'] for r in current)
    out = {'scope': 'one_reviewed_boundary_input_per_problem_not_exhaustive',
           'current_checks': len(current), 'current_failures': 0,
           'retired_checks': len(retired), 'retired_failures': sum(not r['passed'] for r in retired),
           'retired_failure_sources': [{k: r[k] for k in ('qid', 'role', 'language', 'source_sha256')}
                                      for r in retired if not r['passed']]}
    save('boundary-current-summary.json', out)
    return out


def main():
    version = api('version')
    assert version['build_id'] == current_build_id()
    assert api('lab/health')['status'] == 'ready'
    catalog = api('lab/catalog')
    assert catalog['counts']['total'] == 2944
    assert catalog['counts']['independent_package_ready'] == 82
    assert catalog['counts']['protocol_ready'] == 20
    closure = dict(judge_source_closure())
    assert closure == load(HERE.parent / '20261015-correctness-15/baseline.json')['judge_closure']
    metrics = api('stats/overview')['metrics']
    assert (metrics['comparable_slots'], metrics['fp'], metrics['fn']) == (7148, 70, 43)
    image = image_digest()
    rows, native = [], []
    for problem in catalog['problems']:
        if problem.get('problem_kind') != 'database' or not problem.get('lab_evidence'):
            continue
        qid = problem['qid']
        descriptor = packages.describe(qid)
        package = packages.read(qid, image, descriptor=descriptor)
        assert package
        rows.append({'qid': qid, 'generated_count': package['generated_count'],
                     'reviewed_added_count': package.get('reviewed_added_case_count', 0),
                     'case_count': len(package['cases']), 'cases_sha256': sha(package['cases']),
                     'package_sha256': package['package_sha256']})
        path = mysql_packages.DATA_DIR / f'{qid}.json'
        if path.exists():
            gate = load(path)
            signed = deepcopy(gate)
            digest = signed.pop('sha256')
            assert digest == sha(signed)
            assert gate['binding'] == mysql_packages.binding(qid, descriptor, package)
            assert mysql_packages.completed_gate(gate['verdict'], len(package['cases']))
            native.append({'qid': qid, 'case_count': len(package['cases']), 'gate_sha256': digest})
    counts = {'packages': len(rows), 'model_generated_inputs': sum(r['generated_count'] for r in rows),
              'reviewed_added_inputs': sum(r['reviewed_added_count'] for r in rows),
              'inputs_including_public': sum(r['case_count'] for r in rows)}
    assert counts == {'packages': 82, 'model_generated_inputs': 984, 'reviewed_added_inputs': 61, 'inputs_including_public': 1132}
    assert len(native) == 43
    for name, count in (('sql-revalidation.json', 78), ('protocol-revalidation.json', 20),
                        ('native-revalidation.json', 39)):
        checks = load(HERE / name)['checks']
        assert len(checks) == count and all(c.get('passed') is True for c in checks)
    assert re.search(r'Ran 414 tests.*?\n\s*OK\s*$', (HERE / 'regressions-final.log').read_text(encoding='utf8'), re.S)
    assert re.search(r'Ran 64 tests.*?\n\s*OK\s*$', (HERE / 'targeted-final.log').read_text(encoding='utf8'), re.S)
    resume = load(packages.DATA_DIR / '3451.json')['reviewed_migration']
    assert resume['needs_model_input_resume'] is False and resume['completed_model_input_count'] == 12
    assert len(resume['retained_model_input_sha256']) == 9 and len(resume['new_model_input_sha256_after_resume']) == 3
    pending = load(packages.DATA_DIR / 'pending/3451.json')
    old_pending = load(HERE / 'before/3451.pending.json')
    assert pending['attempts'][:len(old_pending['attempts'])] == old_pending['attempts']
    new_calls = pending['attempts'][len(old_pending['attempts']):]
    assert len(new_calls) == 1 and new_calls[0]['purpose'] == 'test_inputs' and new_calls[0]['finish_reason'] == 'stop'
    for qid in (1934, 3374, 3436, 3451):
        package = packages.read(qid, image, descriptor=packages.describe(qid))
        assert package and package['reviewed_migration']['version'] == sql_answers.VERSION
        assert package['generated_count'] == 12
        assert {o['language'] for o in package['oracles']} == {'python3', 'sqlite', 'mysql'}
        for oracle in package['oracles']:
            assert sha(oracle['code']) == oracle['code_sha256'] == sha(sql_answers.reference(qid, oracle['language']))
            gate = next(g['verdict'] for g in package['gates'] if g['language'] == oracle['language'])
            assert mysql_packages.completed_gate(gate, len(package['cases']))
        if qid in (3374, 3451):
            revision = problem_io.statement_revision(qid)
            fetched = load(HERE / f'q{qid}-current-official-statement.json')['response']['data']['question']
            assert fetched['questionFrontendId'] == str(qid)
            assert sha(fetched['content']) == revision['source']['official_html_sha256']
            assert package['statement_revision'] == revision
        if qid == 3374:
            assert len(package['reviewed_migration']['answer_corrections']) == 3
            assert package['comparison']['unordered_rows'] is True
    audit = load(HERE / 'manual-answer-audit.json')
    assert len(audit['checks']) == 10 and audit['mismatches'] == audit['unverified'] == 0 and not audit['missing_packages']
    boundary = boundary_summary()
    ids = load(HERE / 'jobs.json')
    preserved = {}
    db = ROOT / 'local/dashboard/packages/server/data/lab.sqlite3'
    with sqlite3.connect(db.resolve().as_uri() + '?mode=ro', uri=True) as connection:
        for name, file in (('job_id', 'original.json'), ('repair_job_id', 'repair.json')):
            snapshot = load(HERE / file)
            current = api('lab/jobs/' + ids[name])
            assert current['result'] == snapshot['result']
            raw = json.loads(connection.execute('SELECT result FROM jobs WHERE id=?', (ids[name],)).fetchone()[0])
            expected = deepcopy(snapshot['result'])
            for group in expected['groups']:
                if group.get('selection_advice', {}).get('provenance') == 'derived_from_saved_evidence':
                    group.pop('selection_advice')
            assert raw == expected
            preserved[name] = {'stored_result_sha256': sha(raw), 'api_result_sha256': sha(current['result']), 'unchanged': True}
    assert load(HERE / 'repair-ui-export.json') == api('lab/jobs/' + ids['repair_job_id'])
    advisories = api('lab/jobs/' + ids['job_id']).get('evidence_advisories', [])
    assert {3374} <= {a['qid'] for a in advisories}
    replay = load(HERE / 'current-replay-final.json')
    assert len(replay['checks']) == 12 and all(c['passed'] for c in replay['checks'])
    source_checks = load(HERE / 'original-sources-rejudged.json')
    expected_status = {1934: 'Accepted', 3374: 'Wrong Answer', 3436: 'Wrong Answer', 3451: 'Accepted'}
    assert len(source_checks['checks']) == 4 and not source_checks['pending_qids']
    assert all(c['source_unchanged'] and c['verdict']['ac_status'] == expected_status[c['qid']] for c in source_checks['checks'])
    pairs = {(p['qid'], p['language']) for p in load(HERE.parent / '20261017-sql-batch7/runtime-coverage.json')['pairs']}
    pairs.update((c['qid'], c['language']) for c in replay['checks'])
    pairs.update((c['qid'], 'mysql') for c in source_checks['checks'])
    assert len(pairs) == 126
    coverage = {'scope': 'inspected_finite_runtime_evidence_not_global_correctness',
                'inspected_problem_language_pairs': len(pairs),
                'total_generation_language_pairs': sum(len(p['generation_languages']) for p in catalog['problems']),
                'pairs': [{'qid': qid, 'language': lang} for qid, lang in sorted(pairs)],
                'notice': 'Includes real WA and read-only unchanged-source rejudging; reference-only gates and ungraded groups are not counted as candidate execution.'}
    save('runtime-coverage.json', coverage)
    active = [j['id'] for j in api('lab/jobs')['data'] if j['state'] in ('queued', 'generating', 'evaluating', 'cancelling')]
    report = {'checked_at': datetime.now(timezone.utc).isoformat(), 'status': 'progress_full_goal_not_complete',
              'served_build': version, 'service': 'http://127.0.0.1:8090/lab', 'active_lab_jobs': active,
              'catalog_counts': catalog['counts'], 'sql_counts': counts, 'sql_packages': rows, 'native_gates': native,
              'historical_metrics': metrics, 'formal_closure_files': len(closure), 'formal_source_closure_unchanged': True,
              'original_task_result_fingerprints': preserved, 'ui_export_matches_api': True,
              'frozen_replay_candidates': len(replay['checks']), 'replay_failures': 0,
              'replay_excluded_invalidated_groups': len(replay.get('invalidated_groups', [])),
              'replay_excluded_incomplete_groups': len(replay.get('ungraded_groups', [])),
              'inspected_problem_language_pairs': len(pairs),
              'total_generation_language_pairs': coverage['total_generation_language_pairs'],
              'regressions': {'final_full_tests': 414, 'related_targeted_tests': 64,
                              'earlier_runs': 'Initial run intentionally stopped to add the unordered SQL-result regression; its partial logs are retained.'},
              'model_resume': {'qid': 3451, 'retained_inputs': 9, 'new_model_inputs': 3,
                               'new_test_input_calls': len(new_calls), 'old_attempt_records_preserved': True},
              'manual_review': {'packages': 10, 'mismatches': 0, 'unverified': 0}, 'boundary_review': boundary,
              'limitations': ['not_all_2944_problems_or_23752_language_pairs_runtime_verified',
                              'finite_corpus_does_not_prove_all_legal_inputs',
                              'q1484_and_q1873_case_sensitive_contract_not_verified_against_lc_collation',
                              'q1661_larger_or_other_numeric_families_unverified',
                              'q3374_max_1000_characters_per_row_and_20000_total',
                              'q3436_non_ascii_and_empty_segments_unverified',
                              'q1934_other_datetime_representations_unverified',
                              'full_pandas_arbitrary_callbacks_and_source_contract_migration_pending',
                              'original_candidate_resume_frontend_pending',
                              'no_enterprise_grade_or_complete_lc_equivalence_claim']}
    save('acceptance.json', report)
    print(json.dumps({'status': report['status'], 'sql_counts': counts, 'runtime_pairs': len(pairs),
                      'frozen_replays': len(replay['checks']), 'formal_25_and_historical_7148_70_43_unchanged': True,
                      'active_lab_jobs': active}, ensure_ascii=False))


if __name__ == '__main__':
    main()
