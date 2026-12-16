"""Structural catalog inventory, deliberately separate from judging admission."""
from collections import Counter
from datetime import datetime, timezone
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(ROOT))
from local.lab import problem_io, input_contracts, javascript_protocol, javascript_async
from local.lab import problem_packages
from local.lab.behavior import sha

HERE = Path(__file__).resolve().parent
SPECIAL_TAGS = ('Interactive', 'Design', 'Linked List', 'Tree', 'Randomized', 'Concurrency')


def main():
    index = ROOT / 'local/lab/data/problem_index.json'
    rows = json.loads(index.read_text(encoding='utf8'))
    result = []
    for row in rows:
        qid = row['qid']
        cases, comparison, warnings = problem_io.official(qid)
        sources = []
        if qid in input_contracts.QIDS:
            sources.append('first_15_reviewed_contracts_current_receipt_not_checked_here')
        if qid in javascript_protocol.QIDS | javascript_async.QIDS:
            sources.append('reviewed_javascript_protocol_current_gate_not_checked_here')
        path = problem_packages.DATA_DIR / f'{qid}.json'
        if path.exists():
            sources.append('package_file_present_current_binding_and_semantics_not_checked_here')
        result.append({'qid': qid, 'title': row['title'], 'family': problem_io.kind(qid),
                       'special_tag_flags': [tag for tag in SPECIAL_TAGS if tag in row['tags']],
                       'reviewed_javascript_protocol': qid in javascript_protocol.QIDS | javascript_async.QIDS,
                       'public_serialization_complete': bool(cases) and not warnings,
                       'public_case_count': len(cases), 'public_warnings': warnings,
                       'known_evidence_locations': sources,
                       'local_judging_certified_by_this_inventory': False})
    report = {'checked_at': datetime.now(timezone.utc).isoformat(),
              'inventory_version': 1, 'index_sha256': sha(rows),
              'scope': 'structural_classification_and_public_serialization_not_judging_acceptance',
              'family_counts': dict(Counter(r['family'] for r in result)),
              'special_tag_counts_overlapping': {tag: sum(tag in r['special_tag_flags'] for r in result)
                                                 for tag in SPECIAL_TAGS},
              'public_serialization_complete': sum(r['public_serialization_complete'] for r in result),
              'reviewed_contract_qids': list(input_contracts.QIDS),
              'reviewed_protocol_qids': sorted(javascript_protocol.QIDS | javascript_async.QIDS),
              'limitations': ['family_and_tags_do_not_establish_judging_correctness',
                             'special_tags_overlap_and_may_be_incomplete',
                             'randomized_tag_can_describe_an_algorithm_with_deterministic_output',
                             'package_existence_is_not_valid_admission_evidence',
                             'language_pairs_oracle_correctness_and_full_input_domains_not_verified_here'],
              'problems': result}
    (HERE / 'inventory.json').write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n', encoding='utf8')
    print(json.dumps({k: report[k] for k in ('family_counts', 'special_tag_counts_overlapping',
                                            'public_serialization_complete')}, ensure_ascii=False))


if __name__ == '__main__':
    main()
