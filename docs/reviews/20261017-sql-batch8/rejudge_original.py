"""Read-only, explicitly mapped old-source checks against the reviewed profiles."""
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(ROOT))
from local.harness import runner
from local.harness.identity import image_digest
from local.lab import problem_packages as packages, portable_judging as judging
from local.lab.behavior import sha

HERE = Path(__file__).resolve().parent


def main():
    runner.DOCKER_IMAGE = image_digest()
    original = json.loads((HERE / 'original.json').read_text(encoding='utf8'))
    path = HERE / 'original-sources-rejudged.json'
    report = json.loads(path.read_text(encoding='utf8')) if path.exists() else {
        'original_job_id': original['id'], 'scope': 'explicit_review_only_not_automatic_source_contract_migration',
        'checks': [], 'pending_qids': [], 'stored_tasks_unchanged': True}
    report['pending_qids'] = []
    for qid in (1934, 3374, 3436, 3451):
        descriptor = packages.describe(qid)
        package = packages.read(qid, runner.DOCKER_IMAGE, descriptor=descriptor)
        if not package or package['generated_count'] < 12:
            report['pending_qids'].append(qid)
            continue
        group = next(g for g in original['result']['groups'] if g['qid'] == qid)
        candidate = group['candidates'][0]
        assert sha(candidate['code']) == candidate['code_sha256']
        prior = next((r for r in report['checks'] if r['qid'] == qid), None)
        if prior and prior['source_sha256'] == candidate['code_sha256'] and prior['cases_sha256'] == sha(package['cases']):
            continue
        verdict = judging.execute(qid, 'mysql', candidate['code'], package['cases'], package['comparison'])
        row = {'qid': qid, 'source_sha256': candidate['code_sha256'], 'source_unchanged': True,
               'cases_sha256': sha(package['cases']), 'case_count': len(package['cases']),
               'old_input_contract_sha256': (group.get('input_contract') or {}).get('sha256'),
               'new_descriptor_sha256': sha(descriptor), 'reviewed_migration': package['reviewed_migration'],
               'verdict': verdict, 'functional_wrong_answer': verdict['ac_status'] == 'Wrong Answer'}
        if row['functional_wrong_answer']:
            observed = judging.execute(qid, 'mysql', candidate['code'], package['cases'], package['comparison'], collect=True)
            row['counterexamples'] = [{'case_index': index, 'args': case['args'], 'expected': case['expected'], 'actual': value}
                for index, (case, value) in enumerate(zip(package['cases'], observed.get('outputs', [])))
                if not judging.compare(qid, value, case, package['comparison'])]
        report['checks'] = [r for r in report['checks'] if r['qid'] != qid] + [row]
        path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf8')
        print(qid, verdict['ac_status'], verdict['total_correct'], '/', len(package['cases']), flush=True)
    path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf8')
    print('Unchanged-source review checks:', len(report['checks']), 'pending:', report['pending_qids'], flush=True)


if __name__ == '__main__':
    main()
