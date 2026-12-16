"""Run reviewed-contract regression tasks once, retaining the original task."""
import json
from pathlib import Path
from start_batch import request

HERE=Path(__file__).resolve().parent


def main():
    path=HERE/'jobs.json';record=json.loads(path.read_text(encoding='utf8'))
    if record.get('repair_job_id'):
        job=request('jobs/'+record['repair_job_id'])
    else:
        spec=json.loads((HERE/'request.json').read_text(encoding='utf8'))['spec']
        spec['qids']=[1484,1517,1633,1661]
        job=request('jobs',{'title':'SQL 第六批修复验收：公开拼写、邮箱规则与数值精度','spec':spec})
        record['repair_job_id']=job['id'];path.write_text(json.dumps(record,ensure_ascii=False,indent=2),encoding='utf8')
        job=request('jobs/'+job['id']+'/run',{})
    print(json.dumps({k:job[k] for k in ('id','state','progress','stage')},ensure_ascii=False))


if __name__=='__main__':main()
