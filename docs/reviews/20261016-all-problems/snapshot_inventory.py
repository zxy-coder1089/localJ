"""Read-only acceptance snapshot; no model calls or corpus modifications."""
import json
import sys
import urllib.request
from collections import Counter
from pathlib import Path

ROOT=Path(__file__).resolve().parents[4]
sys.path.insert(0,str(ROOT))
from local.lab import problem_io
from local.harness.identity import judge_source_closure

rows=json.loads((ROOT/'local/lab/data/problem_index.json').read_text(encoding='utf8'))
counts=Counter();unparsed=[];examples=0
for row in rows:
    qid=row['qid'];counts[problem_io.kind(qid)]+=1
    cases,comparison,warnings=problem_io.official(qid)
    examples+=len(cases)
    if not cases:unparsed.append({'qid':qid,'warnings':warnings})
baseline=json.loads((ROOT/'local/docs/reviews/20261015-correctness-15/baseline.json').read_text(encoding='utf8'))
closure=dict(judge_source_closure())
assert closure==baseline['judge_closure'],'formal judge closure changed'
with urllib.request.urlopen('http://127.0.0.1:8090/api/v1/stats/overview',timeout=30) as response:
    overview=json.load(response)
with urllib.request.urlopen('http://127.0.0.1:8090/api/v1/version',timeout=30) as response:
    service=json.load(response)
summary={'catalog_count':len(rows),'families':dict(counts),'public_examples':examples,
         'deterministically_normalized':len(rows)-len(unparsed),'model_normalization_required':unparsed,
         'formal_judge_unchanged':True,'formal_closure_files':len(closure),
         'baseline_historical_metrics':baseline['historical_metrics'],'current_overview':overview,'service':service}
out=Path(__file__).with_name('inventory.json');out.write_text(json.dumps(summary,ensure_ascii=False,indent=2),encoding='utf8')
print(json.dumps({k:v for k,v in summary.items() if k not in ('current_overview','service','model_normalization_required','baseline_historical_metrics')},ensure_ascii=False))
print('model-normalized cases needed:',len(unparsed))
print('overview keys:',list(overview))
