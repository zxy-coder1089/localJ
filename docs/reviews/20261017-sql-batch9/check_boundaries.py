"""Diagnose independent boundary inputs without auto-publishing them."""
from copy import deepcopy
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(ROOT))
from local.harness import runner
from local.harness.identity import image_digest
from local.lab import problem_packages as packages, mysql_packages, portable_judging as judging, problem_io
from local.lab.behavior import sha
from audit_manual import answer
from start_batch import HERE, QIDS, save


def fixture(qid, base):
    args = deepcopy(base)
    def setrows(name, values):
        args['tables'][name]['rows'] = values
    if qid == 3465:
        texts = ['SN1234-5678', 'sn1234-5678', 'SN1234-56789', 'SN12345-5678',
                 'SN123-5678', 'SN1234-567', 'valid (SN0000-0000).',
                 'SN1234-56789 then SN9876-5432', 'SN1234-5678\n', 'SN1234-5678 SN9999-0000']
        setrows('products', [[i+1, f'Product {i+1}', text] for i, text in enumerate(texts)])
    elif qid == 3475:
        setrows('Samples', [[i+1, text, 'Human'] for i, text in enumerate(
            ['ATG', 'TAA', 'TAG', 'TGA', 'ATAT', 'GGG', 'GG', 'ATGGGGTAA', 'CATGAAA', 'TAAATG', 'ATATAT'])])
    elif qid == 3482:
        setrows('Employees', [[4, 'Leaf', 3, 0, 'D'], [2, 'Zed', 1, 10, 'D'],
                              [1, 'Root', None, 100, 'D'], [3, 'Alice', 1, 10, 'D'], [5, 'Child', 4, 2, 'D']])
    elif qid == 3497:
        values = [[1, '2024-01-01', 'free_trial', 2], [1, '2024-01-20', 'cancelled', 0],
                  [2, '2024-02-01', 'free_trial', 10], [2, '2024-02-10', 'cancelled', 0],
                  [3, '2024-03-10', 'paid', 8]]
        values += [[1, f'2024-01-{day:02}', 'paid', int(day == 10)] for day in range(10, 18)]
        setrows('UserActivity', values)
    elif qid in (3521, 3554):
        setrows('ProductInfo', [[1, 'Books', 10], [2, 'Books', 20], [3, 'Toys', 30], [4, 'Sports', 40]])
        setrows('ProductPurchases', [[u, product, 5 if product == 1 else 1]
            for u, products in ((1, [1, 2, 3, 4]), (2, [1, 2, 3]), (3, [1, 2, 3]), (4, [3, 4])) for product in products])
    elif qid == 3564:
        setrows('products', [[1, 'P1', 'Apparel'], [2, 'P2', 'Tech'], [3, 'P3', 'Kitchen']])
        setrows('sales', [[1, 1, '2023-12-01', 2, 1.25], [2, 1, '2024-02-01', 3, 1.25],
                          [3, 2, '2024-01-01', 5, 2.0], [4, 3, '2024-03-01', 1, .1],
                          [5, 1, '2024-08-31', 4, .2], [6, 2, '2024-09-01', 2, .5]])
    elif qid == 3570:
        setrows('library_books', [[1, 'Zed', 'Author', 'Genre', 2000, 2],
            [2, 'Alice', 'Author', 'Genre', 2000, 2], [3, 'Empty', 'Author', 'Genre', 2000, 1]])
        setrows('borrowing_records', [[1, 1, 'A', '2024-01-01', None], [2, 1, 'B', '2024-01-02', None],
            [3, 1, 'C', '2023-12-01', '2023-12-02'], [4, 2, 'D', '2024-01-01', None],
            [5, 2, 'E', '2024-01-02', None], [6, 3, 'F', '2024-01-01', '2024-01-02']])
    elif qid == 3580:
        setrows('employees', [[1, 'Alice'], [2, 'Bob'], [3, 'Carol'], [4, 'David']])
        values = [(1, [5, 1, 3, 4]), (2, [1, 2, 4, 3]), (3, [1, 2, 2, 4]), (4, [1, 5])]
        reviews = []
        for employee, ratings in values:
            for i, rating in enumerate(ratings):
                reviews.append([len(reviews)+1, employee, f'2024-01-{i+1:02}', rating])
        setrows('performance_reviews', list(reversed(reviews)))
    elif qid == 3586:
        setrows('patients', [[1, 'Alice', 20], [2, 'Bob', 30], [3, 'Carol', 40], [4, 'David', 50]])
        setrows('covid_tests', [[1, 1, '2024-01-01', 'Negative'], [2, 1, '2024-01-10', 'Positive'],
            [3, 1, '2024-01-12', 'Positive'], [4, 1, '2024-01-20', 'Negative'], [5, 1, '2024-01-30', 'Negative'],
            [6, 2, '2024-01-10', 'Positive'], [7, 2, '2024-01-10', 'Negative'],
            [8, 2, '2024-01-15', 'Inconclusive'], [9, 2, '2024-01-21', 'Negative'],
            [10, 3, '2024-01-01', 'Negative'], [11, 3, '2024-01-10', 'Positive'],
            [12, 4, '2024-01-01', 'Positive']])
    else:
        raise ValueError(qid)
    return {'args': args, 'expected': answer(qid, args), 'origin': 'reviewed_boundary_not_published'}


def main():
    runner.DOCKER_IMAGE = image_digest()
    path = HERE / 'boundary-checks.json'
    report = json.loads(path.read_text(encoding='utf8')) if path.exists() else {
        'scope': 'boundary_diagnosis_not_automatic_publication', 'checks': []}
    seen = {(r['qid'], r['role'], r['language'], r['source_sha256'], r['cases_sha256']) for r in report['checks']}
    for qid in QIDS:
        source = packages.DATA_DIR / f'{qid}.json'
        if not source.exists():
            continue
        package = json.loads(source.read_text(encoding='utf8'))
        case = fixture(qid, package['descriptor']['official'][0]['args'])
        problem_io.check_database_input(qid, case['args'], package['descriptor']['official'][0]['args'])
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
            if not check['passed']:
                check['observed'] = judging.execute(0 if role == 'published_constraint_validator' else qid, language, code, cases,
                    {'mode': 'ordered'} if role == 'published_constraint_validator' else package['comparison'], collect=True)
            report['checks'].append(check); seen.add(key); save('boundary-checks.json', report)
            print(qid, role, language, 'PASS' if check['passed'] else 'REVIEW REQUIRED', flush=True)
    print('Boundary checks', len(report['checks']), 'issues', sum(not c['passed'] for c in report['checks']), flush=True)


if __name__ == '__main__':
    main()
