"""Start the next recorded SQL batch once and preserve its authoritative ID."""
import json
from pathlib import Path
import sys
from urllib.request import Request,urlopen

ROOT=Path(__file__).resolve().parents[4];sys.path.insert(0,str(ROOT))
from local.lab import problem_packages as packages,problem_io

HERE=Path(__file__).resolve().parent
QIDS=[1683,1693,1729,1731,1741,1757,1789,1795,1873,1890]
BASE='http://127.0.0.1:8090/api/v1/lab/'


def request(path,body=None):
    data=None if body is None else json.dumps(body,ensure_ascii=False).encode('utf8')
    with urlopen(Request(BASE+path,data=data,headers={'Content-Type':'application/json'}),timeout=180) as response:return json.load(response)


def main():
    path=HERE/'jobs.json'
    if path.exists():
        job=request('jobs/'+json.loads(path.read_text(encoding='utf8'))['job_id'])
    else:
        assert not any(j['state'] in ('queued','generating','evaluating','cancelling') for j in request('jobs')['data'])
        descriptors={str(q):packages.describe(q) for q in QIDS}
        assert all(problem_io.kind(q)=='database' and descriptors[str(q)]['official'] for q in QIDS)
        (HERE/'public-contracts.json').write_text(json.dumps(descriptors,ensure_ascii=False,indent=2),encoding='utf8')
        spec={'workflow_version':'generate-translate-local-v1','qids':QIDS,
              'model_ids':['99f2deec8d144833836ca4cd35394438'],'languages':['mysql'],'task':'gen',
              'source_language':'python3','num_candidates':1,'probe_count':4,'temperature':.7,
              'probe_strategy':'balanced','metamorphic_checks':False,'auto_testcases':True,'testcase_count':12}
        job=request('jobs',{'title':'全题库推进：SQL 第七批 10 题（原生 MySQL）','spec':spec})
        path.write_text(json.dumps({'job_id':job['id'],'qids':QIDS,'language':'mysql'},ensure_ascii=False,indent=2),encoding='utf8')
        (HERE/'request.json').write_text(json.dumps({'spec':spec},ensure_ascii=False,indent=2),encoding='utf8')
        job=request('jobs/'+job['id']+'/run',{})
    print(json.dumps({k:job[k] for k in ('id','state','progress','stage')},ensure_ascii=False))


if __name__=='__main__':main()
