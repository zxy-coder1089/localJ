"""Prove the saved validator admits an input excluded by an explicit guarantee."""
from copy import deepcopy
import json
from pathlib import Path
import sys

ROOT=Path(__file__).resolve().parents[4];sys.path.insert(0,str(ROOT))
from local.harness import runner
from local.harness.identity import image_digest
from local.lab import problem_packages as packages,problem_io as io,portable_judging as judging
from local.lab.behavior import sha

HERE=Path(__file__).resolve().parent


def main():
    runner.DOCKER_IMAGE=image_digest();package=json.loads((packages.DATA_DIR/'1789.json').read_text(encoding='utf8'))
    invalid=[(i,c) for i,c in enumerate(package['cases']) if c['args']['tables']['Employee']['rows']==[[5,7,'Y']]]
    assert len(invalid)==1;index,case=invalid[0]
    excerpt="Note that when an employee belongs to only one department, their primary column is 'N'."
    assert excerpt in io.description(1789)
    observed=judging.execute(0,'python3',package['validator']['code'],[{'args':case['args'],'expected':False}],collect=True)
    assert observed['ac_status']=='Collected' and observed['outputs']==[True]
    before=HERE/'before';before.mkdir(exist_ok=True)
    (before/'1789.json').write_text(json.dumps(package,ensure_ascii=False,indent=2),encoding='utf8')
    record={'qid':1789,'scope':'input_contract_defect_not_candidate_functional_error',
        'cases_sha256':package['cases_sha256'],'package_sha256':package['package_sha256'],'invalid_case_index':index,
        'invalid_input':deepcopy(case['args']),'statement_excerpt':excerpt,'source_sha256':sha(package['validator']['code']),
        'model_validator_observed':observed,'required_reviewed_validator_value':False,
        'published_data_not_yet_modified':True,'historical_tasks_unchanged':True}
    (HERE/'q1789-input-guarantee-proof.json').write_text(json.dumps(record,ensure_ascii=False,indent=2),encoding='utf8')
    print('q1789 saved validator admits single-department Y despite explicit N guarantee; original evidence preserved',flush=True)


if __name__=='__main__':main()
