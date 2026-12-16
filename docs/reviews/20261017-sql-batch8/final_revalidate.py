"""Recheck unchanged packages once after all four reviewed changes are in place."""
import json
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(ROOT))
from local.lab import problem_packages as packages, mysql_packages

HERE = Path(__file__).resolve().parent
MIGRATED = {1934, 3374, 3436, 3451}


def run(tool, extra, name):
    subprocess.run([sys.executable, '-B', '-X', 'utf8', str(ROOT / 'local/tools' / tool),
                    *extra, '--output', str(HERE / name)], cwd=ROOT, check=True)


if __name__ == '__main__':
    rows = [json.loads(p.read_text(encoding='utf8')) for p in packages.DATA_DIR.glob('*.json') if p.stem.isdigit()]
    qids = sorted(r['qid'] for r in rows if r['descriptor']['kind'] == 'database' and r['qid'] not in MIGRATED)
    assert len(qids) == 78
    run('revalidate_lab_packages.py', ['--qids', *map(str, qids), '--allow-note-refresh'], 'sql-revalidation.json')
    run('revalidate_protocol_corpora.py', [], 'protocol-revalidation.json')
    qids = sorted(int(p.stem) for p in mysql_packages.DATA_DIR.glob('*.json') if p.stem.isdigit() and int(p.stem) not in MIGRATED)
    assert len(qids) == 39
    run('revalidate_mysql_gates.py', ['--qids', *map(str, qids)], 'native-revalidation.json')
