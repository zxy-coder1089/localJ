"""Compare exact rounding to native expression profiles without publishing."""
from copy import deepcopy
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(ROOT))
from local.harness import runner
from local.harness.identity import image_digest
from local.lab import problem_packages as packages, portable_judging as judging
from local.lab.behavior import sha

HERE = Path(__file__).resolve().parent


def main():
    runner.DOCKER_IMAGE = image_digest()
    descriptor = packages.describe(1934)
    ratios = [(1, 8), (1, 40), (29, 200), (51, 101), (1, 201), (101, 2000)]
    cases = []
    for confirmed, total in ratios:
        args = deepcopy(descriptor['official'][0]['args'])
        args['tables']['Signups']['rows'] = [[1, '2020-01-01 00:00:00']]
        args['tables']['Confirmations']['rows'] = [[1, f'2021-01-01 {i//3600:02}:{i//60%60:02}:{i%60:02}',
            'confirmed' if i < confirmed else 'timeout'] for i in range(total)]
        exact = ((200 * confirmed + total) // (2 * total)) / 100
        cases.append({'args': args, 'expected': {'columns': ['user_id', 'confirmation_rate'], 'rows': [[1, exact]]}})
    programs = {
        'mysql_avg_boolean': ('mysql', "SELECT s.user_id,ROUND(COALESCE(AVG(c.action='confirmed'),0),2) AS confirmation_rate FROM Signups s LEFT JOIN Confirmations c ON s.user_id=c.user_id GROUP BY s.user_id"),
        'mysql_count_div4': ('mysql', "SELECT s.user_id,ROUND(COALESCE(SUM(c.action='confirmed')/COUNT(c.action),0),2) AS confirmation_rate FROM Signups s LEFT JOIN Confirmations c ON s.user_id=c.user_id GROUP BY s.user_id"),
        'mysql_decimal_div30': ('mysql', "SELECT s.user_id,ROUND(COALESCE(CAST(SUM(c.action='confirmed') AS DECIMAL(40,26))/NULLIF(COUNT(c.action),0),0),2) AS confirmation_rate FROM Signups s LEFT JOIN Confirmations c ON s.user_id=c.user_id GROUP BY s.user_id"),
        'sqlite_double_div': ('sqlite', "SELECT s.user_id,ROUND(COALESCE(SUM(CASE WHEN c.action='confirmed' THEN 1 ELSE 0 END)*1.0/NULLIF(COUNT(c.action),0),0),2) AS confirmation_rate FROM Signups s LEFT JOIN Confirmations c ON s.user_id=c.user_id GROUP BY s.user_id")}
    report = {'scope': 'exact_rational_vs_native_expression_diagnosis_no_publication', 'ratios': ratios,
              'exact_expected': [c['expected'] for c in cases], 'cases_sha256': sha(cases), 'checks': []}
    package = json.loads((packages.DATA_DIR/'1934.json').read_text(encoding='utf8'))
    for o in package['oracles']:
        programs['saved_'+o['language']] = (o['language'], o['code'])
    for name, (language, code) in programs.items():
        observed = judging.execute(1934, language, code, cases, descriptor['comparison'], collect=True)
        agrees = [judging.compare(1934, value, case, descriptor['comparison'])
                  for value, case in zip(observed.get('outputs', []), cases)]
        report['checks'].append({'name': name, 'language': language, 'source_sha256': sha(code),
                                'code': code, 'observed': observed, 'agrees_with_exact': agrees})
        (HERE/'q1934-numeric-profiles.json').write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf8')
        print(name, observed['ac_status'], 'exact agreements', agrees, flush=True)


if __name__ == '__main__':
    main()
