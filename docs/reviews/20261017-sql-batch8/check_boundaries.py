"""Diagnose legal boundary inputs; keep failures without publishing cases."""
from copy import deepcopy
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(ROOT))
from local.harness import runner
from local.harness.identity import image_digest
from local.lab import problem_packages as packages, mysql_packages, portable_judging as judging
from local.lab.behavior import sha
from audit_manual import answer
from start_batch import QIDS

HERE = Path(__file__).resolve().parent


def fixture(qid, base):
    args = deepcopy(base)
    tables = args['tables']
    def setrows(name, rows):
        tables[name]['rows'] = rows
    if qid == 1907:
        setrows('Accounts', [[1, 0], [2, 19999], [3, 20000], [4, 50000], [5, 50001]])
    elif qid == 1934:
        setrows('Signups', [[i, '2020-01-01 00:00:00'] for i in range(1, 7)])
        requests = []
        for user, confirmed, total in ((1, 1, 8), (2, 1, 40), (3, 1, 200), (4, 0, 0), (5, 0, 1), (6, 1, 1)):
            for i in range(total):
                stamp = f'2021-01-{i // 86400 + 1:02} {i // 3600 % 24:02}:{i // 60 % 60:02}:{i % 60:02}'
                requests.append([user, stamp, 'confirmed' if i < confirmed else 'timeout'])
        setrows('Confirmations', requests)
    elif qid == 1965:
        setrows('Employees', [[7, 'Alice'], [2, 'Bob'], [4, 'Carol']])
        setrows('Salaries', [[4, 0], [9, 30000], [2, 1]])
    elif qid == 1978:
        setrows('Employees', [[10, 'Manager', None, 40000], [1, 'NoManager', None, 0],
            [2, 'PresentManager', 10, 1], [3, 'MissingManager', 90, 29999],
            [4, 'AtThreshold', 90, 30000], [5, 'AboveThreshold', 90, 30001]])
    elif qid == 2356:
        setrows('Teacher', [[1, 1, 1], [1, 1, 2], [1, 2, 1], [2, 1, 3], [2, 3, 1]])
    elif qid == 3220:
        setrows('transactions', [[1, 2, '2024-03-01'], [2, 3, '2024-02-29'],
            [3, 0, '2024-03-01'], [4, 5, '2024-03-01'], [5, 4, '2024-02-29']])
    elif qid == 3374:
        setrows('user_content', [[1, '  hELLO   wORLD  '], [2, 'a--b-C'], [3, '-mIXED-CASE-'], [4, ''], [5, ' - '],
            [6, '@MiXeD-Case'], [7, 'a/b-C'], [8, 'FOO\\BAR'], [9, 'FR-ONT-end'], [10, 'foo@BAR'], [11, 'foo-@BAR']])
    elif qid == 3421:
        setrows('Scores', [[1, 'Math', 90, '2023-02-01'], [1, 'Math', 40, '2023-01-01'],
            [1, 'Math', 30, '2023-03-01'], [2, 'Math', 0, '2023-01-01'],
            [2, 'Math', 100, '2023-03-01'], [2, 'Math', 90, '2023-02-01'],
            [3, 'Math', 50, '2023-01-01'], [3, 'Math', 50, '2023-02-01'],
            [4, 'Physics', 70, '2023-01-01']])
    elif qid == 3436:
        setrows('Users', [[1, 'A_9@ABC.com'], [2, '1@domain.com'], [3, 'a@site.COM'],
            [4, 'a@site.com\n'], [5, 'a-b@site.com'], [6, 'a@si2te.com'],
            [7, 'a@si.te.com'], [8, 'a@@site.com'], [9, 'a@site.com '], [10, '_@a.com']])
    elif qid == 3451:
        setrows('logs', [[1, '0.0.0.0', 200], [2, '255.255.255.255', 200],
            [3, '256.1.2.3', 400], [4, '256.1.2.3', 200], [5, '01.2.3.4', 200],
            [6, '1.2.3', 200], [7, '1.2.3.4.5', 200], [8, '1.2.3', 500]])
    return {'args': args, 'expected': answer(qid, args), 'origin': 'reviewed_boundary_not_published'}


def main():
    runner.DOCKER_IMAGE = image_digest()
    path = HERE / 'boundary-checks.json'
    report = json.loads(path.read_text(encoding='utf8')) if path.exists() else {
        'scope': 'legal_boundary_diagnosis_no_automatic_publication', 'checks': []}
    seen = {(r['qid'], r['role'], r['language'], r['source_sha256'], r['cases_sha256']) for r in report['checks']}
    for qid in QIDS:
        source = packages.DATA_DIR / f'{qid}.json'
        if not source.exists():
            continue
        package = json.loads(source.read_text(encoding='utf8'))
        case = fixture(qid, package['descriptor']['official'][0]['args'])
        programs = [(o['language'], o['code'], 'published_answer_oracle') for o in package['oracles']]
        programs.append(('python3', package['validator']['code'], 'published_constraint_validator'))
        gate_path = mysql_packages.DATA_DIR / f'{qid}.json'
        if gate_path.exists():
            gate = json.loads(gate_path.read_text(encoding='utf8'))
            programs.append(('mysql', gate['oracle']['code'], 'published_native_reference'))
        for language, code, role in programs:
            cases = [{'args': case['args'], 'expected': True}] if role == 'published_constraint_validator' else [case]
            key = (qid, role, language, sha(code), sha(cases))
            if key in seen:
                continue
            verdict = judging.execute(0 if role == 'published_constraint_validator' else qid, language, code, cases,
                {'mode': 'ordered'} if role == 'published_constraint_validator' else package['comparison'])
            check = {'qid': qid, 'role': role, 'language': language, 'source_sha256': sha(code),
                     'cases_sha256': sha(cases), 'input': case['args'], 'expected': cases[0]['expected'],
                     'passed': verdict['ac_status'] == 'Accepted', 'verdict': verdict}
            if qid == 3374:
                check['answer_basis'] = 'current_official_20261017_statement'
                check['scope_note'] = 'Old corpus uses an older ambiguous statement; explicit source-contract migration required.'
            if not check['passed']:
                check['observed'] = judging.execute(0 if role == 'published_constraint_validator' else qid, language, code, cases,
                    {'mode': 'ordered'} if role == 'published_constraint_validator' else package['comparison'], collect=True)
            report['checks'].append(check)
            seen.add(key)
            path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf8')
            print(qid, role, language, 'PASS' if check['passed'] else 'REVIEW REQUIRED', flush=True)
    print('Boundary checks', len(report['checks']), 'retained issues', sum(not c['passed'] for c in report['checks']), flush=True)


if __name__ == '__main__':
    main()
