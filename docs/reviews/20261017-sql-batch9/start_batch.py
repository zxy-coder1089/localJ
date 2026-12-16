"""Start batch 9 once; existing IDs are queried, never duplicated."""
import json
from pathlib import Path
import sys
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(ROOT))
from local.lab import problem_packages as packages

HERE = Path(__file__).resolve().parent
QIDS = [3465, 3475, 3482, 3497, 3521, 3554, 3564, 3570, 3580, 3586]
BASE = 'http://127.0.0.1:8090/api/v1/lab/'


def request(path, body=None):
    data = None if body is None else json.dumps(body, ensure_ascii=False).encode('utf8')
    with urlopen(Request(BASE + path, data=data, headers={'Content-Type': 'application/json'}), timeout=180) as response:
        return json.load(response)


def save(name, value):
    (HERE / name).write_text(json.dumps(value, ensure_ascii=False, indent=2) + '\n', encoding='utf8')


def main():
    path = HERE / 'jobs.json'
    if path.exists():
        job = request('jobs/' + json.loads(path.read_text(encoding='utf8'))['job_id'])
    else:
        previous = json.loads((HERE.parent / '20261017-sql-batch8/acceptance.json').read_text(encoding='utf8'))
        assert previous['status'] == 'progress_full_goal_not_complete'
        assert previous['formal_source_closure_unchanged'] and previous['regressions']['final_full_tests'] >= 414
        assert not any(j['state'] in ('queued', 'generating', 'evaluating', 'cancelling') for j in request('jobs')['data'])
        review = json.loads((HERE / 'public-answer-audit.json').read_text(encoding='utf8'))
        assert len(review['checks']) == len(QIDS) and all(c['passed'] for c in review['checks'])
        descriptors = {str(q): packages.describe(q) for q in QIDS}
        assert all(d['kind'] == 'database' and d['official'] for d in descriptors.values())
        save('public-contracts.json', descriptors)
        spec = {'workflow_version': 'generate-translate-local-v1', 'qids': QIDS,
                'model_ids': ['99f2deec8d144833836ca4cd35394438'], 'languages': ['mysql'], 'task': 'gen',
                'source_language': 'python3', 'num_candidates': 1, 'probe_count': 4, 'temperature': .7,
                'probe_strategy': 'balanced', 'metamorphic_checks': False, 'auto_testcases': True, 'testcase_count': 12}
        job = request('jobs', {'title': '全题库推进：SQL 第九批 10 题（原生 MySQL）', 'spec': spec})
        save('jobs.json', {'job_id': job['id'], 'qids': QIDS, 'language': 'mysql'})
        save('request.json', {'spec': spec})
        job = request('jobs/' + job['id'] + '/run', {})
    print(json.dumps({k: job[k] for k in ('id', 'state', 'progress', 'stage')}, ensure_ascii=False))


if __name__ == '__main__':
    main()
