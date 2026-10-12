"""Read-only review probes; all admission fixtures use temporary files."""
import hashlib
import json
import sqlite3
import unittest
from unittest.mock import patch
from local.harness.output_protocol import OutputVerifier, PREFIX
from local.harness.runner import map_status, _parse_time_v
from local.tests.test_identity_production import IdentityFixture
from local.gen_testcases import apply_found

report = {'legacy_exit42': map_status(0, '', 42, '', n_cases=10)}
report['output_types'] = []
for qid, args, expected, raw in [
    (2140, {}, 1, 'true'),
    (1304, {'n': 2}, [-1, 1], '[-0.5,0.5]'),
    (1317, {'n': 2}, [1, 1], '[true,true]'),
]:
    verifier = OutputVerifier(qid, [{'args': args, 'expected': expected}])
    verifier.feed(PREFIX + '{"case":0,"op":0,"value":' + raw + '}')
    report['output_types'].append({'qid': qid, 'output': raw, 'verdict': verifier.finish(0).__dict__})

class Fixture(IdentityFixture, unittest.TestCase):
    pass

fixture = Fixture()
fixture.setUp()
try:
    corpus = json.loads(fixture.corpus.read_text())
    fixture.corpus.with_name('meta.json').write_text(json.dumps({'publications': [{
        'status': 'unverified', 'new_sha256': hashlib.sha256(fixture.corpus.read_bytes()).hexdigest()
    }]}))
    db = fixture.root / 'local.db'
    with sqlite3.connect(db) as con:
        con.execute('CREATE TABLE slots(qid,model,lang,cand,task,leetcode,lc_origin,local_origin)')
        con.execute("INSERT INTO slots VALUES(2616,'model','python3',1,'gen','Accepted','submissions','all_models')")
    with patch.object(apply_found, 'LOCAL_DB', db), patch.object(apply_found, 'ALL_MODELS', fixture.root / 'all_models'), patch('local.judge.judge_one') as execute:
        report['unverified_recovery'] = apply_found.verify_candidate(2616, corpus, 'docker', baseline_corpus=corpus)
        report['unverified_recovery']['judge_calls'] = execute.call_count
finally:
    fixture.doCleanups()

report['timing_first_match'] = _parse_time_v(
    'Elapsed (wall clock) time (h:mm:ss or m:ss): 0:00.00\n'
    'Maximum resident set size (kbytes): 1\n'
    'Elapsed (wall clock) time (h:mm:ss or m:ss): 0:04.00\n'
    'Maximum resident set size (kbytes): 9000\n')
print(json.dumps(report, ensure_ascii=False, indent=2))
