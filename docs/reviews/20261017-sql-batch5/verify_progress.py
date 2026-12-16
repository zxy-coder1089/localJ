"""Summarize existing evidence and live service state; never mutate lab jobs."""
from datetime import datetime,timezone
from copy import deepcopy
import json
from pathlib import Path
import re
import sqlite3
import sys
from urllib.request import urlopen

ROOT=Path(__file__).resolve().parents[4]
sys.path.insert(0,str(ROOT))
from local.harness.identity import judge_source_closure,image_digest
from local.lab.behavior import sha
from local.lab import problem_packages as packages,pipeline_jobs,workflow
from local.tools.build_dashboard import current_build_id

HERE=Path(__file__).resolve().parent


def load(path):return json.loads(path.read_text(encoding='utf8'))
def api(path):
    with urlopen('http://127.0.0.1:8090/api/v1/'+path,timeout=60) as response:
        return json.load(response)
def save(path,value):path.write_text(json.dumps(value,ensure_ascii=False,indent=2)+'\n',encoding='utf8')


def main():
    build=api('version');assert build['build_id']==current_build_id()
    assert api('lab/health')['status']=='ready'
    overview=api('stats/overview');metrics=overview['metrics']
    assert (metrics['comparable_slots'],metrics['fp'],metrics['fn'])==(7148,70,43)
    baseline=load(HERE.parent/'20261015-correctness-15/baseline.json')
    closure=dict(judge_source_closure());assert closure==baseline['judge_closure'] and len(closure)==25
    catalog=api('lab/catalog');assert catalog['counts']['independent_package_ready']==52
    active=[j['id'] for j in api('lab/jobs')['data'] if j['state'] in ('queued','generating','evaluating','cancelling')]
    image=image_digest()
    package_rows=[]
    for problem in catalog['problems']:
        if problem.get('lab_evidence',{}).get('evidence_level') in (None,'reviewed_protocol_oracles'):continue
        row=packages.read(problem['qid'],image);assert row is not None
        assert problem['problem_kind']=='database'
        package_rows.append({'qid':problem['qid'],'generated_count':row['generated_count'],
                             'case_count':len(row['cases']),'package_sha256':row['package_sha256']})
    assert len(package_rows)==52
    assert sum(r['generated_count'] for r in package_rows)==624
    assert sum(r['case_count'] for r in package_rows)==680
    database=ROOT/'local/dashboard/packages/server/data/lab.sqlite3'
    with sqlite3.connect(database.as_uri()+'?mode=ro',uri=True) as connection:
        raw=json.loads(connection.execute('SELECT result FROM jobs WHERE id=?',('e58048dbf8824df8b5d95ae90ed2d887',)).fetchone()[0])
    snapshot=load(HERE/'1.json')['result']
    assert sha(snapshot)=='1c2001e6f5e98afd4f381a520c6808a89b64a33787cab3c995d8abbb28388e3f'
    assert api('lab/jobs/e58048dbf8824df8b5d95ae90ed2d887')['result']==snapshot
    stored_snapshot=deepcopy(snapshot)
    for group in stored_snapshot['groups']:
        if group.get('selection_advice',{}).get('provenance')=='derived_from_saved_evidence':
            group.pop('selection_advice')
    assert raw==stored_snapshot
    source_reviews=[]
    for ident,qid in (('a40daf79fdaf409ea71480a6bca98dff',180),('e58048dbf8824df8b5d95ae90ed2d887',1179)):
        job=api('lab/jobs/'+ident)
        group=next(g for g in job['result']['groups'] if g['qid']==qid)
        contract=workflow.source_contract(job,group,group['candidates'][0])
        before=sha(contract)
        try:pipeline_jobs.review_source_contract(qid,contract['descriptor'])
        except pipeline_jobs.SourceContractReviewError as error:
            source_reviews.append({'job_id':ident,'qid':qid,'contract_sha256':before,'failure_code':error.code,
                                   'message':str(error),'contract_unchanged':before==sha(contract)})
        else:raise AssertionError('known-invalid real historical contract was admitted')
    assert all(row['contract_unchanged'] for row in source_reviews)
    save(HERE/'historical-source-contract-review.json',{'scope':'read_only_real_frozen_contract_admission',
        'checks':source_reviews,'no_models_called':True,'no_stored_jobs_modified':True})
    pairs={(r['qid'],r['language']) for r in load(HERE.parent/'20261017-sql-current/runtime-coverage.json')['pairs']}
    carried=len(pairs);replays={}
    for path in (HERE.parent/'20261017-mysql/frozen-replay-final.json',HERE/'current-replay-final.json',
                 HERE/'behavior-replay-final.json',HERE/'legacy-replay-final.json'):
        report=load(path);assert all(c['passed'] for c in report['checks'])
        replays[str(path.relative_to(HERE.parent))]={'checked_candidates':len(report['checks']),
            'excluded_invalidated_groups':len(report.get('invalidated_groups',[])),
            'excluded_ungraded_groups':len(report.get('ungraded_groups',[]))}
        pairs.update((r['qid'],r['language']) for r in report['checks'])
    for qid in (1179,1211,1341):
        evidence=load(HERE/f'{qid}-fix/original-source-rejudged.json')
        verdict=evidence.get('verdict',evidence.get('current_verdict'))
        assert evidence['source_unchanged'] and verdict['ac_status']=='Accepted'
        assert verdict['total_correct']==verdict['total_testcases']==13
        pairs.add((qid,'mysql'))
    combinations=sum(len(row['generation_languages']) for row in catalog['problems'])
    coverage={'scope':'inspected_finite_runtime_evidence_not_full_correctness_certification',
        'carried_forward_pairs':carried,'inspected_problem_language_pairs':len(pairs),
        'total_generation_language_pairs':combinations,
        'pairs':[{'qid':qid,'language':language} for qid,language in sorted(pairs)],
        'notice':'Counts inspected target execution pairs, including genuine WA; excludes source-only probes and reference-only gates. Carried-forward pairs retain their original evidence scope. Does not certify every legal input, adapter, or LeetCode equivalence.'}
    save(HERE/'runtime-coverage.json',coverage)
    schemas=load(HERE/'public-schemas-final.json');assert all(r['passed'] for r in schemas['checks'])
    log=(HERE/'regressions-source-review-final.log').read_text(encoding='utf8')
    tests=re.search(r'Ran (\d+) tests.*?\n\s*OK\s*$',log,re.S)
    assert tests is not None,'latest regressions have not completed successfully'
    assert int(tests[1])==379
    acceptance={'checked_at':datetime.now(timezone.utc).isoformat(),
        'status':'progress_full_goal_not_complete','service_url':'http://127.0.0.1:8090/lab',
        'served_build':build,'worker_health':'ready','active_lab_jobs':active,
        'catalog_counts':catalog['counts'],'sql_packages':package_rows,
        'sql_extra_inputs':624,'sql_inputs_with_public_examples':680,
        'inspected_problem_language_pairs':len(pairs),'total_generation_language_pairs':combinations,
        'mysql_public_schema_audit':{'problems':schemas['problem_count'],'inputs':schemas['public_input_count'],
            'scope':'actual_DDL_and_public_input_insertion_only_not_functional_correctness'},
        'replays':replays,'full_regressions':int(tests[1]),
        'formal_closure_files':len(closure),'formal_source_closure_unchanged':True,
        'historical_metrics':metrics,'original_batch5_api_result_sha256':sha(snapshot),
        'original_batch5_stored_result_sha256':sha(raw),
        'original_batch5_api_result_unchanged':True,
        'original_batch5_stored_result_matches_snapshot_without_readonly_derived_advice':True,
        'fingerprint_label_correction':'Earlier reports called the 1c2001... API snapshot hash raw; it includes two read-only derived selection_advice fields. The stored result hashes to 256e8957..., and equals the original snapshot after removing those derived view-only fields. Historical evidence files were not rewritten.',
        'source_contract_admission':{'version':'known-sql-public-corrections-v1','qids':[180,1179],
            'scope':'known_invalid_frozen_contracts_retained_but_cannot_issue_new_verdicts',
            'actual_historical_contracts_checked':len(source_reviews),
            'explicit_migration_implementation':'pending'},
        'behavior_semantics_version':'code-mue-table-contract-v2',
        'limits':['not_all_2944_problem_language_pairs_verified','unreviewed_constraints_and_oracles_can_share_errors',
                  'full_mysql_collation_precision_and_dataframe_semantics_not_established',
                  'arbitrary_callbacks_and_equal_deadlines_limited',
                  'original_candidate_resume_ui_and_explicit_source_contract_migration_pending',
                  'finite_AC_or_schema_checks_do_not_establish_enterprise_grade_or_LeetCode_equivalence']}
    save(HERE/'acceptance.json',acceptance)
    print(json.dumps({k:acceptance[k] for k in ('status','served_build','full_regressions',
        'inspected_problem_language_pairs','total_generation_language_pairs','historical_metrics')},ensure_ascii=False))


if __name__=='__main__':main()
