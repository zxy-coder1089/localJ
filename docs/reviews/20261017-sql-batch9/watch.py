"""Observe the existing task, preserving a terminal snapshot without resubmission."""
import json
import time
from start_batch import HERE, request, save

ident = json.loads((HERE / 'jobs.json').read_text(encoding='utf8'))['job_id']
last = None
while True:
    try:
        row = request('jobs/' + ident)
    except Exception as error:
        print('Observation failed; same task remains authoritative:', type(error).__name__, flush=True)
        time.sleep(15)
        continue
    save('current.json', row)
    progress = (row['state'], row['progress'], row['stage'])
    if progress != last:
        print(json.dumps({'id': ident, 'state': progress[0], 'progress': progress[1], 'stage': progress[2]}, ensure_ascii=False), flush=True)
        last = progress
    if row['state'] not in ('queued', 'generating', 'evaluating', 'cancelling'):
        save('original.json', row)
        print('TERMINAL', row['state'], row.get('error', ''), flush=True)
        break
    time.sleep(15)
