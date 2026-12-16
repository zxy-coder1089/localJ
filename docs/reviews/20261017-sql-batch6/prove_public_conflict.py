"""Preserve the q1484 conflict using independent and native execution evidence."""
from copy import deepcopy
import json
from pathlib import Path
import sys

ROOT=Path(__file__).resolve().parents[4];sys.path.insert(0,str(ROOT))
from local.harness import runner
from local.harness.identity import image_digest
from local.lab import problem_io,portable_judging as grading
from local.lab.behavior import sha
from audit_manual import answer

HERE=Path(__file__).resolve().parent
MYSQL="SELECT sell_date,COUNT(DISTINCT product) AS num_sold,GROUP_CONCAT(DISTINCT product ORDER BY product SEPARATOR ',') AS products FROM Activities GROUP BY sell_date ORDER BY sell_date"
SQLITE="SELECT sell_date,COUNT(product) AS num_sold,GROUP_CONCAT(product,',') AS products FROM (SELECT DISTINCT sell_date,product FROM Activities ORDER BY sell_date,product COLLATE NOCASE) GROUP BY sell_date ORDER BY sell_date"


def main():
    runner.DOCKER_IMAGE=image_digest()
    cases,comparison,warnings=problem_io.official(1484);assert not warnings and len(cases)==1
    case=cases[0];expected=answer(1484,case['args'])
    report={'qid':1484,'scope':'public_example_spelling_conflict_not_hidden_correctness',
            'statement_sha256':sha(problem_io.description(1484)),
            'parsed_original':deepcopy(case),'manual_expected':expected,'checks':[]}
    for language,code in (('mysql',MYSQL),('sqlite',SQLITE)):
        observed=grading.execute(1484,language,code,cases,comparison,collect=True)
        assert observed['ac_status']=='Collected' and len(observed['outputs'])==1
        value=observed['outputs'][0]
        agrees=grading.compare(1484,value,{'args':case['args'],'expected':expected},comparison)
        report['checks'].append({'language':language,'source':code,'source_sha256':sha(code),
            'actual':value,'agrees_with_independent_source_name_preservation':agrees,
            'agrees_with_parsed_public':grading.compare(1484,value,case,comparison),'execution':observed})
        assert agrees
    report['proposed_correction']={'from':'Basketball,Headphone,T-shirt','to':'Basketball,Headphone,T-Shirt',
        'input_evidence':'T-Shirt','rule':'concatenating product names preserves their original spelling',
        'not_yet_published':True}
    (HERE/'q1484-public-conflict.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf8')
    print('q1484 source spelling: independently confirmed by MySQL and SQLite; original example remains retained')


if __name__=='__main__':main()
