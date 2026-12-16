"""Expose numeric contract differences without changing published corpora."""
from copy import deepcopy
import json
from pathlib import Path
import sys

ROOT=Path(__file__).resolve().parents[4];sys.path.insert(0,str(ROOT))
from local.harness import runner
from local.harness.identity import image_digest
from local.lab import problem_packages as packages,portable_judging as grading
from local.lab.behavior import sha
from audit_manual import answer

HERE=Path(__file__).resolve().parent
QUERIES={1633:'SELECT contest_id,ROUND(COUNT(*)*100.0/(SELECT COUNT(*) FROM Users),2) AS percentage FROM Register GROUP BY contest_id ORDER BY percentage DESC,contest_id',
         1661:"SELECT a.machine_id,ROUND(AVG(b.timestamp-a.timestamp),3) AS processing_time FROM Activity a JOIN Activity b ON a.machine_id=b.machine_id AND a.process_id=b.process_id AND a.activity_type='start' AND b.activity_type='end' GROUP BY a.machine_id"}


def main():
    runner.DOCKER_IMAGE=image_digest();report={'scope':'numeric_boundary_diagnosis_not_published_tests','checks':[]}
    for qid in (1633,1661):
        descriptor=packages.describe(qid);base=descriptor['official'][0]['args'];cases=[]
        if qid==1633:
            for n in (3,6,7,16,32,64,128,201,512,800,1600,2000):
                args=deepcopy(base)
                args['tables']['Users']['rows']=[[i,'User'+str(i)] for i in range(1,n+1)]
                args['tables']['Register']['rows']=[[contest,i] for contest,count in enumerate(sorted({1,max(1,n//2),n-1,n}),1) for i in range(1,count+1)]
                cases.append({'args':args,'expected':answer(qid,args),'origin':'reviewed_exact_decimal_boundary_fixture'})
        else:
            for start,end in ((1,1.0005),(0,.0045),(1,1.0015),(0,.0005),(10,10.0045),(0,.0001),(0,.001),(1,2)):
                args=deepcopy(base);args['tables']['Activity']['rows']=[[0,0,'start',start],[0,0,'end',end]]
                cases.append({'args':args,'expected':answer(qid,args),'origin':'reviewed_exact_decimal_boundary_fixture'})
        programs=[('mysql',QUERIES[qid],'reviewed_native_query')]
        path=packages.DATA_DIR/f'{qid}.json'
        if path.exists():
            package=json.loads(path.read_text(encoding='utf8'))
            programs.extend((r['language'],r['code'],'retained_published_oracle') for r in package['oracles'])
        for language,code,origin in programs:
            verdict=grading.execute(qid,language,code,cases,descriptor['comparison'],collect=True)
            mismatches=[]
            for i,(case,value) in enumerate(zip(cases,verdict.get('outputs',[]))):
                if not grading.compare(qid,value,case,descriptor['comparison']):mismatches.append({'case_index':i,'args':case['args'],'exact_decimal_expected':case['expected'],'observed':value})
            check={'qid':qid,'language':language,'origin':origin,'source_sha256':sha(code),
                   'case_count':len(cases),'completed':verdict['ac_status']=='Collected' and len(verdict.get('outputs',[]))==len(cases),
                   'mismatches':mismatches,'execution':verdict}
            report['checks'].append(check)
            (HERE/'numeric-boundary-diagnosis.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf8')
            print(qid,language,'completed',check['completed'],'numeric contract differences',len(mismatches),flush=True)


if __name__=='__main__':main()
