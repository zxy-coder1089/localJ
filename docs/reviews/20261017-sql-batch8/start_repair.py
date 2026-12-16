"""Start the reviewed four-question repair task once; later runs only observe."""
import json
from pathlib import Path
from urllib.request import Request, urlopen

HERE = Path(__file__).resolve().parent
BASE = 'http://127.0.0.1:8090/api/v1/lab/'


def request(path, body=None):
    raw = None if body is None else json.dumps(body, ensure_ascii=False).encode('utf8')
    with urlopen(Request(BASE + path, data=raw, headers={'Content-Type': 'application/json'}), timeout=180) as response:
        return json.load(response)


if __name__ == '__main__':
    ids = json.loads((HERE / 'jobs.json').read_text(encoding='utf8'))
    if ids.get('repair_job_id'):
        job = request('jobs/' + ids['repair_job_id'])
    else:
        assert not any(j['state'] in ('queued', 'generating', 'evaluating', 'cancelling') for j in request('jobs')['data'])
        spec = {'workflow_version': 'generate-translate-local-v1', 'qids': [1934, 3374, 3436, 3451],
                'model_ids': ['99f2deec8d144833836ca4cd35394438'], 'languages': ['mysql'], 'task': 'gen',
                'source_language': 'python3', 'num_candidates': 1, 'probe_count': 4, 'temperature': .7,
                'probe_strategy': 'balanced', 'metamorphic_checks': False, 'auto_testcases': True, 'testcase_count': 12}
        job = request('jobs', {'title': 'SQL 第八批修复验收：精确舍入、官方词规则、邮箱与完整 IP 检查', 'spec': spec})
        ids['repair_job_id'] = job['id']
        (HERE / 'jobs.json').write_text(json.dumps(ids, ensure_ascii=False, indent=2) + '\n', encoding='utf8')
        (HERE / 'repair-request.json').write_text(json.dumps({'spec': spec}, ensure_ascii=False, indent=2) + '\n', encoding='utf8')
        job = request('jobs/' + job['id'] + '/run', {})
    print(json.dumps({k: job[k] for k in ('id', 'state', 'progress', 'stage')}, ensure_ascii=False))
