"""Finish the reviewed resume receipt, then recheck current publication gates."""
from copy import deepcopy
import json
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(ROOT))
from local.lab import problem_packages as packages, problem_io, portable_judging as judging
from local.lab.behavior import sha
from local.lab.testcase_workflow import lock, save

HERE = Path(__file__).resolve().parent


def finish_resume():
    with lock(1789, packages.DATA_DIR):
        path = packages.DATA_DIR / '1789.json'
        old = json.loads(path.read_text(encoding='utf8'))
        unsigned = deepcopy(old)
        digest = unsigned.pop('package_sha256')
        assert digest == sha(unsigned) and old['cases_sha256'] == sha(old['cases'])
        migration = old['reviewed_migration']
        retained = set(migration['retained_model_input_sha256'])
        new = set(migration['new_model_input_sha256_after_resume'])
        inputs = [c for c in old['cases'] if c.get('origin') == 'model_input_independent_execution']
        actual = {sha(c['args']) for c in inputs}
        assert len(retained) == 11 and len(new) == 1 and not retained & new
        assert actual == retained | new and len(inputs) == old['generated_count'] == 12
        descriptor = packages.describe(1789)
        assert descriptor == old['descriptor']
        before = packages.binding(1789, old['binding']['image'], descriptor)
        for case in old['cases']:
            problem_io.check_database_input(1789, case['args'], descriptor['official'][0]['args'])
        receipt = {'previous_package_sha256': digest, 'cases_unchanged': True,
                   'retained_model_inputs': 11, 'resumed_model_inputs': 1, 'gates': []}
        validation = judging.execute(0, 'python3', old['validator']['code'],
                                     [{'args': c['args'], 'expected': True} for c in old['cases']])
        assert validation['ac_status'] == 'Accepted'
        receipt['validator'] = validation
        for oracle in old['oracles']:
            assert sha(oracle['code']) == oracle['code_sha256']
            verdict = judging.execute(1789, oracle['language'], oracle['code'], old['cases'], old['comparison'])
            receipt['gates'].append({'language': oracle['language'], 'verdict': verdict})
            assert verdict['ac_status'] == 'Accepted'
        assert before == packages.binding(1789, old['binding']['image'], descriptor)
        save(packages.DATA_DIR / 'archive' / '1789' / (digest + '.json'), old)
        row = deepcopy(unsigned)
        row['reviewed_migration']['needs_model_input_resume'] = False
        row['reviewed_migration']['completed_model_input_count'] = len(inputs)
        assert sha(row['cases']) == old['cases_sha256']
        row['package_sha256'] = sha(row)
        save(path, row)
        receipt['updated_package_sha256'] = row['package_sha256']
        receipt['passed'] = True
        save(HERE / 'resume-completion.json', receipt)
        print('q1789 resume metadata completed; 11 retained + 1 resumed, sources/cases unchanged', flush=True)


def run(tool, extra, output):
    command = [sys.executable, '-B', '-X', 'utf8', str(ROOT / 'local/tools' / tool),
               *extra, '--output', str(HERE / output)]
    subprocess.run(command, cwd=ROOT, check=True)


if __name__ == '__main__':
    finish_resume()
    rows = [json.loads(p.read_text(encoding='utf8')) for p in packages.DATA_DIR.glob('*.json') if p.stem.isdigit()]
    qids = sorted(r['qid'] for r in rows if r['descriptor']['kind'] == 'database')
    assert len(qids) == 72
    run('revalidate_lab_packages.py', ['--qids', *map(str, qids), '--allow-note-refresh'], 'sql-revalidation-final.json')
    run('revalidate_protocol_corpora.py', [], 'protocol-revalidation-final.json')
    from local.lab import mysql_packages
    qids = sorted(int(p.stem) for p in mysql_packages.DATA_DIR.glob('*.json') if p.stem.isdigit())
    assert len(qids) == 33
    run('revalidate_mysql_gates.py', ['--qids', *map(str, qids)], 'native-revalidation-final.json')
