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
from local.lab import problem_packages as packages, mysql_packages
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
    assert catalog['counts']['independent_package_ready'] == 72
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
    assert counts == {'packages': 72, 'model_generated_inputs': 864, 'reviewed_added_inputs': 53, 'inputs_including_public': 994}
    assert len(native) == 33
    for name, count in (('sql-revalidation-final.json', 72), ('protocol-revalidation-final.json', 20),
                        ('native-revalidation-final.json', 33)):
        checks = load(HERE / name)['checks']
        assert len(checks) == count and all(c.get('passed') is True for c in checks)
    assert re.search(r'Ran 403 tests.*?\n\s*OK\s*$', (HERE / 'regressions-final.log').read_text(encoding='utf8'), re.S)
    assert re.search(r'Ran 53 tests.*?\n\s*OK\s*$', (HERE / 'catalog-targeted.log').read_text(encoding='utf8'), re.S)
    resume = load(packages.DATA_DIR / '1789.json')['reviewed_migration']
    assert resume['needs_model_input_resume'] is False and resume['completed_model_input_count'] == 12
    assert len(resume['retained_model_input_sha256']) == 11 and len(resume['new_model_input_sha256_after_resume']) == 1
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
    assert {1693, 1789} <= {a['qid'] for a in advisories}
    replay = load(HERE / 'current-replay-final.json')
    assert len(replay['checks']) == 11 and all(c['passed'] for c in replay['checks'])
    source_checks = load(HERE / 'original-sources-rejudged.json')
    expected_status = {1693: 'Accepted', 1789: 'Accepted', 1873: 'Wrong Answer'}
    assert len(source_checks['checks']) == 3
    assert all(c['source_unchanged'] and c['verdict']['ac_status'] == expected_status[c['qid']] for c in source_checks['checks'])
    assert all(c['source_unchanged'] and c['passed'] for c in source_checks['retained_DATE_oracles'])
    pairs = {(p['qid'], p['language']) for p in load(HERE.parent / '20261017-sql-batch6/runtime-coverage.json')['pairs']}
    pairs.update((c['qid'], c['language']) for c in replay['checks'])
    pairs.update((c['qid'], 'mysql') for c in source_checks['checks'])
    assert len(pairs) == 116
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
              'regressions': {'final_full_tests': 403, 'catalog_targeted_tests': 53,
                              'first_full_run': '398 tests, 397 passed and one catalog HTTP timeout; original log retained'},
              'manual_review': {'packages': 10, 'mismatches': 0, 'unverified': 0}, 'boundary_review': boundary,
              'catalog_performance': load(HERE / 'catalog-performance.json'),
              'limitations': ['not_all_2944_problems_or_23752_language_pairs_runtime_verified',
                              'finite_corpus_does_not_prove_all_legal_inputs',
                              'q1484_and_q1873_case_sensitive_contract_not_verified_against_lc_collation',
                              'q1661_larger_or_other_numeric_families_unverified',
                              'full_pandas_arbitrary_callbacks_and_source_contract_migration_pending',
                              'original_candidate_resume_frontend_pending',
                              'no_enterprise_grade_or_complete_lc_equivalence_claim']}
    save('acceptance.json', report)
    print(json.dumps({'status': report['status'], 'sql_counts': counts, 'runtime_pairs': len(pairs),
                      'frozen_replays': len(replay['checks']), 'formal_25_and_historical_7148_70_43_unchanged': True,
                      'active_lab_jobs': active}, ensure_ascii=False))


if __name__ == '__main__':
    main()
