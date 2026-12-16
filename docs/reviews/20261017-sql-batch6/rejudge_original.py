"""Judge the original generated sources against migrated evidence, read-only."""
import json
from pathlib import Path
import sys

ROOT=Path(__file__).resolve().parents[4];sys.path.insert(0,str(ROOT))
from local.harness import runner
from local.harness.identity import image_digest
from local.lab import problem_packages as packages,portable_judging as grading
from local.lab.behavior import sha

HERE=Path(__file__).resolve().parent


def main():
    job=json.loads((HERE/'original.json').read_text(encoding='utf8'));runner.DOCKER_IMAGE=image_digest()
    report={'original_job_id':job['id'],'scope':'same_original_source_new_frozen_corpus_not_historical_rewrite','checks':[]}
    for qid in (1484,1517,1633,1661):
        group=next(g for g in job['result']['groups'] if g['qid']==qid);candidate=group['candidates'][0]
        assert candidate['code_sha256']==sha(candidate['code'])
        descriptor=packages.describe(qid);package=packages.read(qid,runner.DOCKER_IMAGE,descriptor=descriptor)
        if package is None:raise ValueError(f'q{qid} current package not published yet')
        result=grading.execute(qid,'mysql',candidate['code'],package['cases'],package['comparison'])
        record={'qid':qid,'source_sha256':candidate['code_sha256'],'source_unchanged':True,
                'new_cases_sha256':sha(package['cases']),'case_count':len(package['cases']),'verdict':result}
        if result['ac_status']!='Accepted':
            observed=grading.execute(qid,'mysql',candidate['code'],package['cases'],package['comparison'],collect=True)
            differences=[]
            for i,(case,output) in enumerate(zip(package['cases'],observed.get('outputs',[]))):
                if not grading.compare(qid,output,case,package['comparison']):differences.append({'case_index':i,'args':case['args'],'expected':case['expected'],'actual':output})
            record['counterexamples']=differences
        report['checks'].append(record)
        (HERE/'original-sources-rejudged.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf8')
        print(qid,result['ac_status'],result['total_correct'],'/',len(package['cases']),flush=True)


if __name__=='__main__':main()
