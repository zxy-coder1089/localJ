"""Verify the final reviewed native gate through a real generated task."""
import json
from pathlib import Path
from start_batch import request

HERE=Path(__file__).resolve().parent


def main():
    path=HERE/'jobs.json';record=json.loads(path.read_text(encoding='utf8'))
    if record.get('final_q1484_job_id'):job=request('jobs/'+record['final_q1484_job_id'])
    else:
        spec=json.loads((HERE/'request.json').read_text(encoding='utf8'))['spec'];spec['qids']=[1484]
        job=request('jobs',{'title':'q1484 完整判题验收：大小写敏感商品名与排序契约','spec':spec})
        record['final_q1484_job_id']=job['id'];path.write_text(json.dumps(record,ensure_ascii=False,indent=2),encoding='utf8')
        job=request('jobs/'+job['id']+'/run',{})
    print(json.dumps({k:job[k] for k in ('id','state','progress','stage')},ensure_ascii=False))


if __name__=='__main__':main()
