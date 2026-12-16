"""Rejudge unchanged candidates and verify DATE migration kept old oracle algorithms."""
import json
from pathlib import Path
import sys

ROOT=Path(__file__).resolve().parents[4];sys.path.insert(0,str(ROOT))
from local.harness import runner
from local.harness.identity import image_digest
from local.lab import problem_packages as packages,portable_judging as judging
from local.lab.behavior import sha

HERE=Path(__file__).resolve().parent


def main():
    runner.DOCKER_IMAGE=image_digest();original=json.loads((HERE/'original.json').read_text(encoding='utf8'))
    report={'original_job_id':original['id'],'scope':'unchanged_sources_with_new_versioned_evidence_not_historical_rewrites','checks':[],'retained_DATE_oracles':[]}
    def save():
        (HERE/'original-sources-rejudged.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf8')
    for qid in (1693,1789,1873):
        group=next(g for g in original['result']['groups'] if g['qid']==qid);candidate=group['candidates'][0]
        assert sha(candidate['code'])==candidate['code_sha256']
        descriptor=packages.describe(qid);package=packages.read(qid,runner.DOCKER_IMAGE,descriptor=descriptor);assert package
        if qid==1789:assert package['generated_count']==12,'model replacement has not yet completed'
        result=judging.execute(qid,'mysql',candidate['code'],package['cases'],package['comparison'])
        row={'qid':qid,'source_sha256':candidate['code_sha256'],'source_unchanged':True,
             'cases_sha256':sha(package['cases']),'case_count':len(package['cases']),'verdict':result}
        if result['ac_status']!='Accepted':
            observed=judging.execute(qid,'mysql',candidate['code'],package['cases'],package['comparison'],collect=True)
            row['counterexamples']=[{'case_index':i,'args':case['args'],'expected':case['expected'],'actual':output}
                for i,(case,output) in enumerate(zip(package['cases'],observed.get('outputs',[]))) if not judging.compare(qid,output,case,package['comparison'])]
        report['checks'].append(row);save();print(qid,result['ac_status'],result['total_correct'],'/',len(package['cases']),flush=True)
        if qid==1693:
            old=json.loads((HERE/'before/1693.json').read_text(encoding='utf8'))
            for oracle in old['oracles']:
                gate=judging.execute(qid,oracle['language'],oracle['code'],package['cases'],package['comparison'])
                report['retained_DATE_oracles'].append({'language':oracle['language'],'source_sha256':sha(oracle['code']),
                    'source_unchanged':True,'gate':gate,'passed':gate['ac_status']=='Accepted'})
                save();assert gate['ac_status']=='Accepted'
    print('Original source and DATE algorithm evidence saved without modifying old tasks',flush=True)


if __name__=='__main__':main()
