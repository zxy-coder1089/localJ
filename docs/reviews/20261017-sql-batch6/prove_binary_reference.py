"""Verify native SQL against the existing case-sensitive portable contract."""
import json
from pathlib import Path
import sys
ROOT=Path(__file__).resolve().parents[4];sys.path.insert(0,str(ROOT))
from local.harness import runner
from local.harness.identity import image_digest
from local.lab import portable_judging as judging
from local.lab.behavior import sha

CODE="SELECT sell_date,COUNT(DISTINCT product COLLATE utf8mb4_0900_bin) AS num_sold,GROUP_CONCAT(DISTINCT product COLLATE utf8mb4_0900_bin ORDER BY product COLLATE utf8mb4_0900_bin SEPARATOR ',') AS products FROM Activities GROUP BY sell_date ORDER BY sell_date"


def main():
    runner.DOCKER_IMAGE=image_digest()
    package=json.loads((ROOT/'local/dashboard/packages/server/data/lab_problem_packages/1484.json').read_text(encoding='utf8'))
    verdict=judging.execute(1484,'mysql',CODE,package['cases'],package['comparison'])
    report={'code':CODE,'code_sha256':sha(CODE),'verdict':verdict,
            'basis':'matches the existing case-sensitive Python/SQLite serialized contract; LC collation equivalence not established'}
    (Path(__file__).parent/'q1484-binary-reference-proof.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf8')
    print(verdict['ac_status'],verdict['total_correct'],verdict['total_testcases'])


if __name__=='__main__':main()
