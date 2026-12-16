"""Start this recorded batch once; subsequent observations use the saved ID."""
import json
from pathlib import Path
from urllib.request import Request,urlopen

HERE=Path(__file__).resolve().parent
BASE='http://127.0.0.1:8090/api/v1/lab/'
QIDS=[1393,1407,1484,1517,1527,1581,1587,1633,1661,1667]


def request(path,body=None):
    data=None if body is None else json.dumps(body,ensure_ascii=False).encode('utf8')
    with urlopen(Request(BASE+path,data=data,headers={'Content-Type':'application/json'}),timeout=60) as response:
        return json.load(response)


def main():
    path=HERE/'jobs.json'
    if path.exists():
        job=request('jobs/'+json.loads(path.read_text(encoding='utf8'))['job_id'])
        print(json.dumps({k:job[k] for k in ('id','state','progress','stage')},ensure_ascii=False))
        return
    assert not any(j['state'] in ('queued','generating','evaluating','cancelling') for j in request('jobs')['data'])
    spec={'workflow_version':'generate-translate-local-v1','qids':QIDS,
          'model_ids':['99f2deec8d144833836ca4cd35394438'],'languages':['mysql'],'task':'gen',
          'source_language':'python3','num_candidates':1,'probe_count':4,'temperature':.7,
          'probe_strategy':'balanced','metamorphic_checks':False,'auto_testcases':True,'testcase_count':12}
    job=request('jobs',{'title':'全题库推进：SQL 第六批 10 题（原生 MySQL）','spec':spec})
    path.write_text(json.dumps({'job_id':job['id'],'qids':QIDS,'language':'mysql'},ensure_ascii=False,indent=2),encoding='utf8')
    (HERE/'request.json').write_text(json.dumps({'spec':spec},ensure_ascii=False,indent=2),encoding='utf8')
    job=request('jobs/'+job['id']+'/run',{})
    print(json.dumps({k:job[k] for k in ('id','state','progress','stage')},ensure_ascii=False))


if __name__=='__main__':main()
