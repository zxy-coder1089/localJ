"""Independent finite review, written before batch 9 candidates were requested.

These review algorithms do not expand the production input domain. Ambiguous
SQL collation, NULL, tied review dates and tied season winners remain explicit
unverified cases rather than being assigned an invented expected answer.
"""
from collections import Counter, defaultdict
from datetime import date
from decimal import Decimal, ROUND_HALF_UP
from itertools import combinations
import json
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(ROOT))
from local.lab import problem_packages as packages, problem_io, portable_judging as judging
from local.lab.behavior import sha
from start_batch import QIDS, save

HERE = Path(__file__).resolve().parent


def answer(qid, args):
    def rows(name):
        t = args['tables'][name]
        return [dict(zip(t['columns'], r)) for r in t['rows']]
    def table(columns, values):
        return {'columns': columns, 'rows': values}
    def nonnull(records):
        if any(v is None for r in records for v in r.values()):
            raise ValueError('NULL family outside this finite review, not forbidden by this review')
    def mean2(values):
        if not values or any(type(v) is not int or v < 0 for v in values):
            raise ValueError('duration outside reviewed nonnegative integer scope')
        return float((Decimal(sum(values)) / Decimal(len(values))).quantize(Decimal('.01'), rounding=ROUND_HALF_UP))
    if qid == 3465:
        result = []
        for r in rows('products'):
            text = r['description']
            if type(text) is not str or not text.isascii():
                raise ValueError('NULL/non-ASCII serial description needs review')
            # Example 3 explicitly excludes a fifth digit after the hyphen.
            matches = list(re.finditer(r'SN[0-9]{4}-[0-9]{4}(?![0-9])', text))
            if any((m.start() and text[m.start()-1].isalnum()) or
                   (m.end() < len(text) and text[m.end()].isalpha()) for m in matches):
                raise ValueError('adjacent-letter serial boundary is not explicitly resolved by the statement')
            if matches:
                result.append([r['product_id'], r['product_name'], text])
        return table(['product_id', 'product_name', 'description'], sorted(result))
    if qid == 3475:
        result = []
        for r in rows('Samples'):
            text = r['dna_sequence']
            if type(text) is not str or not set(text) <= set('ATGC'):
                raise ValueError('declared DNA alphabet violated')
            result.append([r['sample_id'], text, r['species'], int(text.startswith('ATG')),
                           int(text.endswith(('TAA', 'TAG', 'TGA'))), int('ATAT' in text), int('GGG' in text)])
        return table(['sample_id', 'dna_sequence', 'species', 'has_start', 'has_stop', 'has_atat', 'has_ggg'], sorted(result))
    if qid == 3482:
        employees = rows('Employees')
        data = {r['employee_id']: r for r in employees}
        roots = [r['employee_id'] for r in employees if r['manager_id'] is None]
        if len(roots) != 1 or len(data) != len(employees):
            raise ValueError('finite hierarchy review requires one CEO and unique employee IDs')
        children = defaultdict(list)
        for r in employees:
            if r['manager_id'] is not None:
                if r['manager_id'] not in data:
                    raise ValueError('dangling manager is outside reviewed organizational tree')
                children[r['manager_id']].append(r['employee_id'])
        levels = {}; budgets = {}; sizes = {}; visiting = set()
        def visit(eid, level):
            if eid in visiting or eid in levels:
                raise ValueError('organization cycle/shared child')
            visiting.add(eid); levels[eid] = level
            budgets[eid] = data[eid]['salary']; sizes[eid] = 0
            if type(budgets[eid]) is not int:
                raise ValueError('noninteger/NULL salary needs review')
            for child in children[eid]:
                visit(child, level + 1)
                sizes[eid] += 1 + sizes[child]; budgets[eid] += budgets[child]
            visiting.remove(eid)
        visit(roots[0], 1)
        if len(levels) != len(data):
            raise ValueError('disconnected hierarchy')
        return table(['employee_id', 'employee_name', 'level', 'team_size', 'budget'],
                     [[eid, data[eid]['employee_name'], levels[eid], sizes[eid], budgets[eid]]
                      for eid in sorted(data, key=lambda x: (levels[x], -budgets[x], data[x]['employee_name']))])
    if qid == 3497:
        grouped = defaultdict(lambda: defaultdict(list))
        for r in rows('UserActivity'):
            date.fromisoformat(r['activity_date'])
            if r['activity_type'] not in ('free_trial', 'paid', 'cancelled'):
                raise ValueError('activity enum violated')
            grouped[r['user_id']][r['activity_type']].append(r['activity_duration'])
        return table(['user_id', 'trial_avg_duration', 'paid_avg_duration'],
                     [[u, mean2(g['free_trial']), mean2(g['paid'])] for u, g in sorted(grouped.items())
                      if g['free_trial'] and g['paid']])
    if qid in (3521, 3554):
        products = {r['product_id']: r for r in rows('ProductInfo')}
        bought = defaultdict(set)
        for r in rows('ProductPurchases'):
            if r['product_id'] not in products:
                raise ValueError('purchase with no product requires explicit foreign-key contract review')
            bought[r['user_id']].add(r['product_id'] if qid == 3521 else products[r['product_id']]['category'])
        if any(v is None for values in bought.values() for v in values):
            raise ValueError('NULL category requires SQL NULL comparison review')
        counts = Counter(pair for values in bought.values() for pair in combinations(sorted(values), 2))
        selected = sorted(((a, b, n) for (a, b), n in counts.items() if n >= 3), key=lambda r: (-r[2], r[0], r[1]))
        if qid == 3554:
            return table(['category1', 'category2', 'customer_count'], [list(r) for r in selected])
        return table(['product1_id', 'product2_id', 'product1_category', 'product2_category', 'customer_count'],
                     [[a, b, products[a]['category'], products[b]['category'], n] for a, b, n in selected])
    if qid == 3564:
        products = {r['product_id']: r for r in rows('products')}
        quantities = Counter(); revenues = defaultdict(Decimal)
        for r in rows('sales'):
            if r['product_id'] not in products:
                raise ValueError('sale with no product needs explicit foreign-key contract review')
            category = products[r['product_id']]['category']
            month = date.fromisoformat(r['sale_date']).month
            season = 'Winter' if month in (12, 1, 2) else 'Spring' if month <= 5 else 'Summer' if month <= 8 else 'Fall'
            key = (season, category)
            quantities[key] += r['quantity']; revenues[key] += r['quantity'] * Decimal(str(r['price']))
        result = []
        for season in sorted({k[0] for k in quantities}):
            choices = sorted((k for k in quantities if k[0] == season), key=lambda k: (-quantities[k], -revenues[k]))
            best = choices[0]
            if len(choices) > 1 and quantities[best] == quantities[choices[1]] and revenues[best] == revenues[choices[1]]:
                raise ValueError('both quantity and revenue tie: no final tie rule in local statement')
            result.append([season, best[1], quantities[best], float(revenues[best])])
        return table(['season', 'category', 'total_quantity', 'total_revenue'], result)
    if qid == 3570:
        counts = Counter(r['book_id'] for r in rows('borrowing_records') if r['return_date'] is None)
        result = []
        for r in rows('library_books'):
            count = counts[r['book_id']]
            if count > r['total_copies']:
                raise ValueError('over-borrowed inventory needs a separately reviewed legal-input interpretation')
            if count > 0 and count == r['total_copies']:
                result.append([r['book_id'], r['title'], r['author'], r['genre'], r['publication_year'], count])
        return table(['book_id', 'title', 'author', 'genre', 'publication_year', 'current_borrowers'],
                     sorted(result, key=lambda r: (-r[-1], r[1])))
    if qid == 3580:
        grouped = defaultdict(list)
        for r in rows('performance_reviews'):
            if type(r['rating']) is not int or not 1 <= r['rating'] <= 5:
                raise ValueError('rating outside stated 1..5')
            grouped[r['employee_id']].append((date.fromisoformat(r['review_date']), r['rating']))
        result = []
        for r in rows('employees'):
            reviews = sorted(grouped[r['employee_id']])
            if len({v[0] for v in reviews}) != len(reviews):
                raise ValueError('tied review dates: local statement supplies no tiebreaker')
            if len(reviews) >= 3:
                a, b, c = [v[1] for v in reviews[-3:]]
                if a < b < c:
                    result.append([r['employee_id'], r['name'], c-a])
        return table(['employee_id', 'name', 'improvement_score'], sorted(result, key=lambda r: (-r[-1], r[1])))
    if qid == 3586:
        grouped = defaultdict(list)
        for r in rows('covid_tests'):
            if r['result'] not in ('Positive', 'Negative', 'Inconclusive'):
                raise ValueError('declared test result enum violated')
            grouped[r['patient_id']].append((date.fromisoformat(r['test_date']), r['result']))
        result = []
        for r in rows('patients'):
            tests = grouped[r['patient_id']]
            positives = [day for day, outcome in tests if outcome == 'Positive']
            if not positives:
                continue
            first = min(positives)
            negatives = [day for day, outcome in tests if outcome == 'Negative' and day > first]
            if negatives:
                result.append([r['patient_id'], r['patient_name'], r['age'], (min(negatives)-first).days])
        return table(['patient_id', 'patient_name', 'age', 'recovery_time'], sorted(result, key=lambda r: (r[-1], r[1])))
    raise ValueError('unreviewed problem')


def public_audit():
    checks = []
    for qid in QIDS:
        descriptor = packages.describe(qid)
        for case in descriptor['official']:
            expected = answer(qid, case['args'])
            checks.append({'qid': qid, 'input_sha256': sha(case['args']),
                           'passed': judging.compare(qid, expected, case, descriptor['comparison'])})
    save('public-answer-audit.json', {'scope': 'public_examples_only', 'checks': checks})
    assert len(checks) == 10 and all(c['passed'] for c in checks), checks


def main():
    public_audit()
    report = {'scope': 'finite_independent_review_not_global_certification', 'checks': [], 'missing_packages': []}
    for qid in QIDS:
        path = packages.DATA_DIR / f'{qid}.json'
        if not path.exists():
            report['missing_packages'].append(qid)
            continue
        package = json.loads(path.read_text(encoding='utf8'))
        results = []
        for index, case in enumerate(package['cases']):
            check = {'case_index': index, 'input_sha256': sha(case['args'])}
            try:
                problem_io.check_database_input(qid, case['args'], package['descriptor']['official'][0]['args'])
                expected = answer(qid, case['args'])
                check['passed'] = judging.compare(qid, expected, case, package['comparison'])
                if not check['passed']:
                    check.update(args=case['args'], saved_expected=case['expected'], reviewed_expected=expected)
            except (ValueError, TypeError, KeyError) as error:
                check.update(passed=None, scope_or_contract_issue=str(error), args=case['args'])
            results.append(check)
        report['checks'].append({'qid': qid, 'package_sha256': package['package_sha256'], 'cases': results})
    report['mismatches'] = sum(c['passed'] is False for r in report['checks'] for c in r['cases'])
    report['unverified'] = sum(c['passed'] is None for r in report['checks'] for c in r['cases'])
    save('manual-answer-audit.json', report)
    print(json.dumps({k: report[k] for k in ('mismatches', 'unverified', 'missing_packages')}, ensure_ascii=False))


if __name__ == '__main__':
    main()
