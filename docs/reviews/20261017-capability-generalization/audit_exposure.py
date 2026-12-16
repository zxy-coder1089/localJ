"""Conservative exposure inventory before selecting future transfer tests.

This does not assign or execute a test set. Metadata/public-format inspection
is recorded separately from known candidate runs and targeted code/fixtures.
Absence of recorded exposure is not a claim of never having seen a problem.
"""
import ast
from collections import Counter, defaultdict
from datetime import datetime, timezone
import json
from pathlib import Path
import sqlite3
import sys

ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(ROOT))
from local.common import load_ft_test_qids
from local.lab.behavior import sha

HERE = Path(__file__).resolve().parent


def main():
    index_path = ROOT / 'local/lab/data/problem_index.json'
    inventory_path = HERE.parent / '20261017-catalog-classification/inventory.json'
    index = json.loads(index_path.read_text(encoding='utf8'))
    structural = {r['qid']: r for r in json.loads(inventory_path.read_text(encoding='utf8'))['problems']}
    known = {r['qid'] for r in index}
    reasons = defaultdict(set)
    hashes = {'problem_index': sha(index)}
    # The remaining SQL statements were already read and discussed during the
    # batch-9 investigation, even though no model task was submitted for them.
    # In particular q3626's example/order conflict was noticed in that review.
    for qid in (3601, 3611, 3617, 3626, 3642, 3657):
        reasons[qid].add('known_statement_and_contract_review_in_current_work_notes')
    for qid in load_ft_test_qids():
        reasons[qid].add('fixed_historical_benchmark')
    extension_path = ROOT / 'local/lab/data/catalog_extension.json'
    extension = json.loads(extension_path.read_text(encoding='utf8'))
    hashes['catalog_extension'] = sha(extension)
    for row in extension['problems']:
        reasons[row['qid']].add('existing_public_example_reference_gates')
    data = ROOT / 'local/dashboard/packages/server/data'
    for name in ('lab_problem_packages', 'lab_mysql_gates', 'lab_testcases', 'lab_correctness'):
        directory = data / name
        if not directory.exists():
            continue
        for path in directory.rglob('*.json'):
            if path.stem.isdigit() and int(path.stem) in known:
                reasons[int(path.stem)].add(name + '_artifact_present')
            for parent in path.relative_to(directory).parents:
                if parent.name.isdigit() and int(parent.name) in known:
                    reasons[int(parent.name)].add(name + '_artifact_present')
    native = data / 'lab_native_adapters'
    for path in native.iterdir() if native.exists() else []:
        if path.name.isdigit() and int(path.name) in known:
            reasons[int(path.name)].add('native_adapter_artifact_present')
    database = data / 'lab.sqlite3'
    job_count = 0
    if database.exists():
        with sqlite3.connect(database.resolve().as_uri() + '?mode=ro', uri=True) as connection:
            # Include deleted tasks: deletion must not make used topics unseen.
            for spec_text, result_text in connection.execute('SELECT spec,result FROM jobs'):
                job_count += 1
                spec, result = json.loads(spec_text), json.loads(result_text)
                for qid in spec.get('qids', []):
                    if qid in known:
                        reasons[qid].add('previous_lab_task_selection_including_drafts_and_deleted')
                for group in result.get('groups', []) + result.get('source_generations', []):
                    if group.get('qid') in known:
                        reasons[group['qid']].add('previous_lab_result_or_generation_stage')
    literal_overlap = set()
    for directory in (ROOT / 'local/lab', ROOT / 'local/tests'):
        for path in directory.glob('*.py'):
            text = path.read_text(encoding='utf8')
            hashes[path.relative_to(ROOT).as_posix()] = sha(text)
            try:
                tree = ast.parse(text)
            except SyntaxError:
                continue
            # Deliberately over-excludes generic limits which happen to equal a
            # qid. This flag does not prove that a topic was individually tuned.
            literal_overlap.update(node.value for node in ast.walk(tree)
                                   if isinstance(node, ast.Constant) and type(node.value) is int and node.value in known)
    rows = []
    for topic in index:
        qid = topic['qid']
        flags = sorted(reasons[qid])
        group = ('known_development_evidence' if flags else
                 'source_or_test_literal_overlap_needs_review' if qid in literal_overlap else
                 'candidate_pool_no_targeted_exposure_found')
        rows.append({'qid': qid, 'family': structural[qid]['family'], 'difficulty': topic['difficulty'],
                     'special_flags': structural[qid]['special_tag_flags'], 'exposure_group': group,
                     'known_evidence': flags, 'source_or_test_literal_overlap': qid in literal_overlap,
                     'assigned_to_final_test': False})
    report = {'checked_at': datetime.now(timezone.utc).isoformat(), 'version': 1,
              'scope': 'exposure_inventory_only_no_final_split_or_execution',
              'metadata_and_public_serialization_previously_inspected_for_all_topics': True,
              'lab_tasks_including_deleted_inspected': job_count,
              'counts': dict(Counter(r['exposure_group'] for r in rows)),
              'candidate_pool_by_family': dict(Counter(r['family'] for r in rows
                                                       if r['exposure_group'] == 'candidate_pool_no_targeted_exposure_found')),
              'candidate_pool_special_flags_overlapping': dict(Counter(tag for r in rows
                  if r['exposure_group'] == 'candidate_pool_no_targeted_exposure_found' for tag in r['special_flags'])),
              'source_hashes': hashes,
              'limitations': ['not_a_model_training_dataset_split', 'does_not_establish_llm_pretraining_unseen_status',
                              'absence_of_logs_does_not_prove_absence_of_past_exposure',
                              'literal_overlap_is_deliberately_conservative_not_proof_of_question_specific_code',
                              'prior_input_contracts_public_statements_and_parser_inspection_must_be_disclosed',
                              'related_question_groups_still_need_leakage_review',
                              'no_final_holdout_questions_selected'], 'problems': rows}
    (HERE / 'exposure-inventory.json').write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n', encoding='utf8')
    print(json.dumps({k: report[k] for k in ('counts', 'candidate_pool_by_family',
                                            'candidate_pool_special_flags_overlapping')}, ensure_ascii=False))


if __name__ == '__main__':
    main()
