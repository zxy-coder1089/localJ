"""Read-only audit of production files; all publication writes use a temp directory.

Run from repository root: python -m local.docs.reviews.20261010-followup.reproduce
Or run this file directly. Assertions document current defects, not desired behavior.
"""
import json
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[4]))
from local.gen_testcases import corpus_io as c
from local.harness.identity import corpus_admission, result_errors
from local.harness.runner import map_status


def main():
    evidence = {}
    with tempfile.TemporaryDirectory() as t:
        root = Path(t)
        a, b = [root / str(q) / 'cases.json' for q in (1, 2)]
        for p in (a, b):
            p.parent.mkdir()
            p.write_text('[0]', encoding='utf-8')
            p.with_name('meta.json').write_text('{}', encoding='utf-8')
        original = c.publish_cases

        def interleave(path, cases, meta, expected):
            if path == b:
                original(a, [99], {'writer': 'concurrent'}, a.read_bytes())
                evidence['concurrent_commit_while_root_locked'] = (root / '.publishing').exists()
                evidence['concurrent_value_before_rollback'] = json.loads(a.read_text())
                raise RuntimeError('second question fails after another writer commits')
            return original(path, cases, meta, expected)

        try:
            with patch.object(c, 'publish_cases', side_effect=interleave):
                c.publish_batch(root, [(a, [1], {}, a.read_bytes()), (b, [2], {}, b.read_bytes())])
        except RuntimeError:
            pass
        evidence['value_after_rollback'] = json.loads(a.read_text())
        assert evidence['concurrent_value_before_rollback'] == [99]
        assert evidence['value_after_rollback'] == [0]
        a.with_name('meta.json').write_text(json.dumps({'publications': [
            {'status': 'verified', 'new_sha256': '0' * 64}]}), encoding='utf-8')
        a.write_text('[123]', encoding='utf-8')
        evidence['admission_with_wrong_content_digest'] = corpus_admission(1, root)
        assert evidence['admission_with_wrong_content_digest'] == 'verified'
    evidence['exit42_without_case_evidence'] = map_status(0, '', 42, '', n_cases=10)
    evidence['asan_failure_result_validation_errors'] = result_errors({
        'state': 'SUCCESS', 'ac_status': 'Accepted', 'total_testcases': 10,
        'total_correct': 10, '_meta': {'asan_error': 'InfrastructureError: Docker unavailable'}})
    assert evidence['exit42_without_case_evidence'][0] == 'Accepted'
    assert not evidence['asan_failure_result_validation_errors']
    print(json.dumps(evidence, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
