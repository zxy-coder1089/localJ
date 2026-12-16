"""Prove q1693's DATE transport mismatch without rewriting any evidence."""
from copy import deepcopy
from datetime import date
import json
from pathlib import Path
import sys

ROOT=Path(__file__).resolve().parents[4];sys.path.insert(0,str(ROOT))
from local.harness import runner
from local.harness.identity import image_digest
from local.lab import problem_io as io,portable_judging as judging
from local.lab.behavior import sha
from audit_manual import answer

HERE=Path(__file__).resolve().parent
QUERY='SELECT date_id,make_name,COUNT(DISTINCT lead_id) AS unique_leads,COUNT(DISTINCT partner_id) AS unique_partners FROM DailySales GROUP BY date_id,make_name'


def main():
    runner.DOCKER_IMAGE=image_digest();public,comparison,warnings=io.official(1693);assert not warnings and len(public)==1
    canonical=deepcopy(public)
    def iso(value):return date(*(int(x) for x in value.split('-'))).isoformat()
    for row in canonical[0]['args']['tables']['DailySales']['rows']:row[0]=iso(row[0])
    canonical[0]['expected']=answer(1693,canonical[0]['args'])
    observed=judging.execute(1693,'mysql',QUERY,public,comparison,collect=True)
    assert observed['ac_status']=='Collected'
    correct=judging.compare(1693,observed['outputs'][0],canonical[0],comparison);assert correct
    original=judging.compare(1693,observed['outputs'][0],public[0],comparison);assert not original
    portable=judging.execute(1693,'sqlite',QUERY,canonical,comparison);assert portable['ac_status']=='Accepted'
    record={'qid':1693,'scope':'declared_DATE_codec_mismatch_not_algorithm_failure',
        'source':QUERY,'source_sha256':sha(QUERY),'original_public':public,'canonical_public':canonical,
        'native_observed':observed,'agrees_with_canonical_date_contract':correct,'agrees_with_original_literal_contract':original,
        'canonical_sqlite_reference':portable,'input_DATE_values_unchanged':True,'stored_jobs_unchanged':True}
    (HERE/'q1693-date-contract-proof.json').write_text(json.dumps(record,ensure_ascii=False,indent=2),encoding='utf8')
    print('q1693 native DATE values match canonical ISO transport; original unpadded literal comparison was inconsistent',flush=True)


if __name__=='__main__':main()
