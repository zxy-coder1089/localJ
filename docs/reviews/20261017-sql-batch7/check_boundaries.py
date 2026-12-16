"""Review one targeted legal input per question; retain failures without publication."""
from copy import deepcopy
import json
from pathlib import Path
import sys

ROOT=Path(__file__).resolve().parents[4];sys.path.insert(0,str(ROOT))
from local.harness import runner
from local.harness.identity import image_digest
from local.lab import problem_packages as packages,mysql_packages,portable_judging as judging
from local.lab.behavior import sha
from audit_manual import answer,QIDS

HERE=Path(__file__).resolve().parent


def fixture(qid,base):
    args=deepcopy(base);tables=args['tables']
    def setrows(name,rows):tables[name]['rows']=rows
    if qid==1683:setrows('Tweets',[[1,'A'*15],[2,'B'*16],[3,'!'*16],[4,'a '*8],[5,'']])
    elif qid==1693:setrows('DailySales',[
        ['2020-02-29','alpha',1,1],['2020-02-29','alpha',1,1],['2020-02-29','alpha',1,2],
        ['2020-02-29','alpha',2,2],['2020-03-01','alpha',1,1],['2020-02-29','beta',1,1]])
    elif qid==1729:setrows('Followers',[[9,1],[9,2],[9,3],[1,3],[1,2],[4,3]])
    elif qid==1731:setrows('Employees',[[10,'ManagerA',None,60],[2,'ReportA',10,30],[3,'ReportB',10,31],
        [20,'ManagerB',None,61],[4,'ReportC',20,34],[5,'ReportD',20,35]])
    elif qid==1741:setrows('Employees',[[1,'2020-02-29',1,30],[1,'2020-02-29',31,1440],
        [2,'2020-02-29',1,1440],[1,'2020-03-01',1,2]])
    elif qid==1757:setrows('Products',[[1,'Y','Y'],[2,'Y','N'],[3,'N','Y'],[4,'N','N']])
    elif qid==1789:setrows('Employee',[[1,10,'N'],[2,20,'Y'],[2,21,'N'],[3,30,'N'],[3,31,'Y']])
    elif qid==1795:setrows('Products',[[1,0,None,1],[2,None,0,None],[3,None,None,None],[4,7,0,7]])
    elif qid==1873:setrows('Employees',[[1,'mario',100],[2,'Alice',200],[3,'Mary',300],[5,'M',400],[7,'Bob',0],[9,'Zed',900]])
    elif qid==1890:setrows('Logins',[[1,'2019-12-31 23:59:59'],[1,'2020-01-01 00:00:00'],
        [1,'2020-12-31 23:59:59'],[1,'2021-01-01 00:00:00'],[2,'2019-12-31 23:59:59'],
        [3,'2020-02-29 12:34:56'],[3,'2020-12-31 18:00:00'],[4,'2021-01-01 00:00:00']])
    return {'args':args,'expected':answer(qid,args),'origin':'reviewed_boundary_not_published'}


def main():
    runner.DOCKER_IMAGE=image_digest();path=HERE/'boundary-checks.json'
    report=json.loads(path.read_text(encoding='utf8')) if path.exists() else {'scope':'legal_boundary_diagnosis_no_automatic_publication','checks':[]}
    seen={(r['qid'],r['role'],r['language'],r['source_sha256'],r['cases_sha256']) for r in report['checks']}
    for qid in QIDS:
        package_path=packages.DATA_DIR/f'{qid}.json'
        if not package_path.exists():continue
        package=json.loads(package_path.read_text(encoding='utf8'));case=fixture(qid,package['descriptor']['official'][0]['args'])
        programs=[(r['language'],r['code'],'published_answer_oracle') for r in package['oracles']]
        programs.append(('python3',package['validator']['code'],'published_constraint_validator'))
        gate_path=mysql_packages.DATA_DIR/f'{qid}.json'
        if gate_path.exists():
            gate=json.loads(gate_path.read_text(encoding='utf8'));programs.append(('mysql',gate['oracle']['code'],'published_native_reference'))
        for language,code,role in programs:
            cases=[{'args':case['args'],'expected':True}] if role=='published_constraint_validator' else [case]
            key=(qid,role,language,sha(code),sha(cases))
            if key in seen:continue
            verdict=judging.execute(0 if role=='published_constraint_validator' else qid,language,code,cases,
                {'mode':'ordered'} if role=='published_constraint_validator' else package['comparison'])
            row={'qid':qid,'role':role,'language':language,'source_sha256':sha(code),'cases_sha256':sha(cases),
                 'input':case['args'],'expected':cases[0]['expected'],'passed':verdict['ac_status']=='Accepted','verdict':verdict}
            if not row['passed']:
                observed=judging.execute(0 if role=='published_constraint_validator' else qid,language,code,cases,
                    {'mode':'ordered'} if role=='published_constraint_validator' else package['comparison'],collect=True)
                row['observed']=observed
            report['checks'].append(row);seen.add(key)
            path.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf8')
            print(qid,role,language,'PASS' if row['passed'] else 'REVIEW REQUIRED',flush=True)
    print('boundary checks',len(report['checks']),'issues',sum(not r['passed'] for r in report['checks']),flush=True)


if __name__=='__main__':main()
