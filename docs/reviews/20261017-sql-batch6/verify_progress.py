"""Read-only acceptance of this finite stage; never claim the full goal done."""
from copy import deepcopy
from datetime import datetime,timezone
import json
from pathlib import Path
import re
import sqlite3
import sys
from urllib.request import urlopen

ROOT=Path(__file__).resolve().parents[4];sys.path.insert(0,str(ROOT))
from local.harness.identity import judge_source_closure,image_digest
from local.lab import problem_packages as packages,mysql_packages
from local.lab.behavior import sha
from local.tools.build_dashboard import current_build_id

HERE=Path(__file__).resolve().parent


def load(path):return json.loads(path.read_text(encoding='utf8'))
def save(path,value):path.write_text(json.dumps(value,ensure_ascii=False,indent=2)+'\n',encoding='utf8')
def api(path):
    with urlopen('http://127.0.0.1:8090/api/v1/'+path,timeout=180) as response:return json.load(response)


def main():
    version=api('version');assert version['build_id']==current_build_id()
    assert api('lab/health')['status']=='ready'
    catalog=api('lab/catalog');assert catalog['counts']['independent_package_ready']==62
    closure=dict(judge_source_closure());assert closure==load(HERE.parent/'20261015-correctness-15/baseline.json')['judge_closure']
    metrics=api('stats/overview')['metrics'];assert (metrics['comparable_slots'],metrics['fp'],metrics['fn'])==(7148,70,43)
    image=image_digest();rows=[];native=[]
    for problem in catalog['problems']:
        if problem.get('problem_kind')!='database' or not problem.get('lab_evidence'):continue
        qid=problem['qid'];descriptor=packages.describe(qid);package=packages.read(qid,image,descriptor=descriptor);assert package
        rows.append({'qid':qid,'generated_count':package['generated_count'],'reviewed_added_count':package.get('reviewed_added_case_count',0),
            'case_count':len(package['cases']),'cases_sha256':sha(package['cases']),'package_sha256':package['package_sha256']})
        path=mysql_packages.DATA_DIR/f'{qid}.json'
        if path.exists():
            gate=load(path);unsigned=deepcopy(gate);digest=unsigned.pop('sha256')
            assert sha(unsigned)==digest and gate['binding']==mysql_packages.binding(qid,descriptor,package)
            assert mysql_packages.completed_gate(gate['verdict'],len(package['cases']))
            native.append({'qid':qid,'cases':len(package['cases']),'gate_sha256':digest})
    assert len(rows)==62 and len(native)==23
    counts={'packages':len(rows),'model_generated_inputs':sum(r['generated_count'] for r in rows),
            'reviewed_added_inputs':sum(r['reviewed_added_count'] for r in rows),'inputs_including_public':sum(r['case_count'] for r in rows)}
    assert counts=={'packages':62,'model_generated_inputs':744,'reviewed_added_inputs':52,'inputs_including_public':862}
    ids=load(HERE/'jobs.json');raw_digests={}
    with sqlite3.connect((ROOT/'local/dashboard/packages/server/data/lab.sqlite3').as_uri()+'?mode=ro',uri=True) as connection:
        for key,file in (('job_id','original.json'),('repair_job_id','repair.json'),('final_q1484_job_id','final-q1484.json')):
            snapshot=load(HERE/file);current=api('lab/jobs/'+ids[key]);assert current['result']==snapshot['result']
            raw=json.loads(connection.execute('SELECT result FROM jobs WHERE id=?',(ids[key],)).fetchone()[0])
            reconstructed=deepcopy(snapshot['result'])
            for group in reconstructed['groups']:
                if group.get('selection_advice',{}).get('provenance')=='derived_from_saved_evidence':group.pop('selection_advice')
            assert raw==reconstructed
            raw_digests[key]={'stored_result_sha256':sha(raw),'api_result_sha256':sha(snapshot['result']),'unchanged':True}
    assert load(HERE/'repair-ui-export.json')==api('lab/jobs/'+ids['repair_job_id'])
    original=api('lab/jobs/'+ids['job_id']);assert any(a['qid']==1661 for a in original.get('evidence_advisories',[]))
    replay=load(HERE/'current-replay-final.json');assert len(replay['checks'])==11 and all(c['passed'] for c in replay['checks'])
    pairs={(r['qid'],r['language']) for r in load(HERE.parent/'20261017-sql-batch5/runtime-coverage.json')['pairs']}
    pairs.update((r['qid'],r['language']) for r in replay['checks'])
    pairs.update((r['qid'],'mysql') for r in load(HERE/'original-sources-rejudged.json')['checks'])
    assert len(pairs)==106
    coverage={'scope':'inspected_finite_runtime_evidence_not_global_correctness',
        'inspected_problem_language_pairs':len(pairs),'total_generation_language_pairs':sum(len(p['generation_languages']) for p in catalog['problems']),
        'pairs':[{'qid':qid,'language':language} for qid,language in sorted(pairs)],
        'notice':'Includes completed WA and read-only same-source rejudging. Source-only probes/reference-only gates are excluded. Earlier 96 pairs retain their original evidence scope.'}
    save(HERE/'runtime-coverage.json',coverage)
    audit=load(HERE/'manual-answer-audit.json');assert audit['unexplained_mismatches']==audit['unverified']==0
    assert audit['native_profile_differences']==3
    assert re.search(r'Ran 388 tests.*?\n\s*OK\s*$',(HERE/'regressions.log').read_text(encoding='utf8'),re.S)
    assert re.search(r'Ran 35 tests.*?\n\s*OK\s*$',(HERE/'final-targeted.log').read_text(encoding='utf8'),re.S)
    for name,count in (('sql-revalidation.json',58),('protocol-revalidation.json',20),('native-revalidation-final.json',22)):
        checks=load(HERE/name)['checks'];assert len(checks)==count and all(c.get('passed') is True for c in checks)
    active=[j['id'] for j in api('lab/jobs')['data'] if j['state'] in ('queued','generating','evaluating','cancelling')]
    report={'checked_at':datetime.now(timezone.utc).isoformat(),'status':'progress_full_goal_not_complete',
        'served_build':version,'service':'http://127.0.0.1:8090/lab','active_lab_jobs':active,
        'catalog_counts':catalog['counts'],'sql_counts':counts,'sql_packages':rows,'native_gates':native,
        'historical_metrics':metrics,'formal_closure_files':len(closure),'formal_source_closure_unchanged':True,
        'original_task_result_fingerprints':raw_digests,'ui_export_matches_api':True,
        'frozen_replay_candidates':len(replay['checks']),'replay_failures':0,
        'replay_excluded_invalidated_groups':len(replay.get('invalidated_groups',[])),
        'replay_excluded_incomplete_groups':len(replay.get('ungraded_groups',[])),
        'inspected_problem_language_pairs':106,'total_generation_language_pairs':coverage['total_generation_language_pairs'],
        'regressions':{'major_numeric_and_public_fixes_full_tests':388,'later_native_reference_and_gate_targeted_tests':35,
            'scope_note':'The full suite preceded the final q1484 native reference registration; the later changes passed targeted and actual native gates. These are distinct verification scopes.'},
        'manual_review':{'packages':10,'unexplained_mismatches':0,'unverified':0,'exact_decimal_vs_native_profile_differences':3},
        'limitations':['not_all_2944_problems_or_23752_language_pairs_runtime_verified',
            'native_numeric_profile_does_not_prove_all_sql_expressions_equivalent',
            'q1484_case_sensitive_portable_contract_not_verified_against_lc_collation',
            'q1661_unsupported_numeric_families_remain_unverified',
            'full_pandas_arbitrary_callbacks_and_source_contract_migration_pending',
            'original_candidate_resume_frontend_pending','finite_tests_not_enterprise_grade_or_complete_lc_equivalence']}
    save(HERE/'acceptance.json',report)
    print(json.dumps({'status':report['status'],'sql_counts':counts,'runtime_pairs':106,'frozen_replays':len(replay['checks']),
        'historical_7148_70_43_unchanged':True,'active_lab_jobs':active},ensure_ascii=False))


if __name__=='__main__':main()
