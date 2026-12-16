"""Independent finite review algorithms, prepared before seeing candidates."""
from collections import Counter, defaultdict
from datetime import date
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(ROOT))
from local.lab import problem_packages as packages, problem_io, portable_judging as judging
from local.lab.behavior import sha
from start_batch import QIDS

HERE = Path(__file__).resolve().parent


def answer(qid, args):
    tables = args['tables']
    def rows(name):
        t = tables[name]
        return [dict(zip(t['columns'], r)) for r in t['rows']]
    def table(columns, values):
        return {'columns': columns, 'rows': values}
    if qid == 1907:
        values = [r['income'] for r in rows('Accounts')]
        if any(type(v) is not int for v in values):
            raise ValueError('NULL/noninteger income interpretation needs review')
        return table(['category', 'accounts_count'], [[label, count] for label, count in (
            ('Low Salary', sum(x < 20000 for x in values)),
            ('Average Salary', sum(20000 <= x <= 50000 for x in values)),
            ('High Salary', sum(x > 50000 for x in values)))])
    if qid == 1934:
        users = rows('Signups')
        requests = defaultdict(list)
        ids = {r['user_id'] for r in users}
        for r in rows('Confirmations'):
            if r['user_id'] not in ids or r['action'] not in ('confirmed', 'timeout'):
                raise ValueError('foreign key or declared action enum violated')
            requests[r['user_id']].append(r['action'])
        result = []
        for user in users:
            actions = requests[user['user_id']]
            n = len(actions)
            confirmed = actions.count('confirmed')
            # Exact rational rounding, independent of Python round or SQL AVG.
            hundredths = (200 * confirmed + n) // (2 * n) if n else 0
            result.append([user['user_id'], hundredths / 100])
        return table(['user_id', 'confirmation_rate'], result)
    if qid == 1965:
        employees, salaries = rows('Employees'), rows('Salaries')
        if any(r['name'] is None for r in employees) or any(r['salary'] is None for r in salaries):
            raise ValueError('present rows with NULL values need a separate missing-information contract review')
        ids = {r['employee_id'] for r in employees} ^ {r['employee_id'] for r in salaries}
        return table(['employee_id'], [[x] for x in sorted(ids)])
    if qid == 1978:
        employees = rows('Employees')
        present = {r['employee_id'] for r in employees}
        selected = [r['employee_id'] for r in employees if r['salary'] is not None and r['salary'] < 30000
                    and r['manager_id'] is not None and r['manager_id'] not in present]
        return table(['employee_id'], [[x] for x in sorted(selected)])
    if qid == 2356:
        subjects = defaultdict(set)
        for r in rows('Teacher'):
            subjects[r['teacher_id']]
            if r['subject_id'] is not None:
                subjects[r['teacher_id']].add(r['subject_id'])
        return table(['teacher_id', 'cnt'], [[teacher, len(values)] for teacher, values in subjects.items()])
    if qid == 3220:
        days = defaultdict(lambda: [0, 0])
        for r in rows('transactions'):
            day = r['transaction_date']
            date.fromisoformat(day)
            amount = r['amount']
            if type(amount) is not int:
                raise ValueError('NULL/noninteger amount remains outside finite reviewer scope')
            days[day][0 if amount % 2 else 1] += amount
        return table(['transaction_date', 'odd_sum', 'even_sum'], [[day, *days[day]] for day in sorted(days)])
    if qid == 3374:
        result = []
        letters = set('abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ')
        allowed = letters | set(' \\@-/^,')
        for r in rows('user_content'):
            text = r['content_text']
            if type(text) is not str or not set(text) <= allowed:
                raise ValueError('content violates the current official English-letter/allowed-character domain')
            words = []
            for word in text.split(' '):
                if not word or word[0] not in letters:
                    words.append(word)
                else:
                    parts = word.split('-')
                    if len(parts) > 1 and all(part and set(part) <= letters for part in parts):
                        words.append('-'.join(part[0].upper() + part[1:].lower() for part in parts))
                    else:
                        words.append(word[0].upper() + word[1:].lower())
            result.append([r['content_id'], text, ' '.join(words)])
        return table(['content_id', 'original_text', 'converted_text'], result)
    if qid == 3421:
        grouped = defaultdict(list)
        for r in rows('Scores'):
            if type(r['score']) is not int or not 0 <= r['score'] <= 100:
                raise ValueError('score violates explicit 0..100 constraint')
            parsed = date.fromisoformat(r['exam_date'])
            grouped[(r['student_id'], r['subject'])].append((parsed, r['score']))
        result = []
        for (student, subject), values in sorted(grouped.items()):
            values.sort()
            if len(values) > 1 and values[-1][1] > values[0][1]:
                result.append([student, subject, values[0][1], values[-1][1]])
        return table(['student_id', 'subject', 'first_score', 'latest_score'], result)
    if qid == 3436:
        valid = []
        letters = set('abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ')
        usernames = letters | set('0123456789_')
        for r in rows('Users'):
            email = r['email']
            if type(email) is not str or not email.isascii():
                raise ValueError('NULL/non-ASCII character families need explicit contract review')
            if email.count('@') != 1 or not email.endswith('.com'):
                continue
            local, domain = email[:-4].split('@')
            if not local or not domain:
                raise ValueError('empty local/domain segments require explicit contract review')
            if set(local) <= usernames and set(domain) <= letters:
                valid.append([r['user_id'], email])
        return table(['user_id', 'email'], sorted(valid))
    if qid == 3451:
        counts = Counter()
        for r in rows('logs'):
            ip = r['ip']
            if type(ip) is not str or any(c not in '0123456789.' for c in ip):
                raise ValueError('nonnumeric/NULL address families need explicit contract review')
            parts = ip.split('.')
            if len(parts) == 4 and any(not p for p in parts):
                raise ValueError('empty-octet family needs explicit contract review')
            invalid = len(parts) != 4 or any(int(p) > 255 or len(p) > 1 and p[0] == '0' for p in parts)
            if invalid:
                counts[ip] += 1
        return table(['ip', 'invalid_count'], [[ip, n] for ip, n in sorted(counts.items(), key=lambda r: (r[1], r[0]), reverse=True)])
    raise ValueError('unreviewed problem')


def main():
    report = {'scope': 'finite_inputs_checked_with_independent_algorithms_not_global_certification',
              'q3374_basis': 'current_official_20261017_statement_revision_comparison_before_explicit_migration',
              'checks': [], 'missing_packages': []}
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
    (HERE / 'manual-answer-audit.json').write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf8')
    print(json.dumps({k: report[k] for k in ('mismatches', 'unverified', 'missing_packages')}, ensure_ascii=False))


if __name__ == '__main__':
    main()
