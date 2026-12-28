"""File queue for the fixed stability batch. No judge, model or command input here."""
import fcntl
import json
import os
import sys
import tempfile
import time
from contextlib import contextmanager
from pathlib import Path

BATCH = 'stab10_all_v2'
MAX_PENDING = 4
HERE = Path(__file__).resolve().parent
BASE = HERE / 'db' / 'matrices'
def load(path, default=None):
    return json.loads(path.read_bytes()) if path.is_file() else default

def save(path, obj):
    fd, temp = tempfile.mkstemp(dir=path.parent)
    try:
        with os.fdopen(fd, 'w', encoding='utf8') as f:
            json.dump(obj, f, ensure_ascii=False, allow_nan=False, separators=(',', ':'))
            f.flush()
            os.fsync(f.fileno())
        os.replace(temp, path)
    finally:
        Path(temp).unlink(missing_ok=True)

@contextmanager
def lock():
    with (BASE/'queue.lock').open('a') as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        yield

def read_state():
    return load(BASE/'jobs.json', {})

def result(q):
    return BASE/f'{q}.json'

def query(op, q):
    allowed = load(HERE/'matrix-ids.json')
    if op not in ('list','read','compute','replay') or (op != 'list' and q not in allowed):
        return {'error':'题目不在该稳定性批次内'}
    with lock():
        state = read_state()
        active = [k for k,j in state.items() if j['status'] in ('queued','running')]
        healthy = time.time() - (BASE/'heartbeat').stat().st_mtime < 90 if (BASE/'heartbeat').exists() else False
        running=next((int(k) for k in active if state[k]['status']=='running'),None)
        if op == 'list':
            return {'data':allowed, 'ready':[i for i in allowed if result(i).is_file()],
                    'active':[int(k) for k in active], 'running':running,'online':healthy}
        key = str(q)
        cached = load(result(q))
        job = state.get(key,{})
        if op in ('compute','replay') and key not in active and (op == 'replay' or not cached):
            if not healthy:
                return {'error':'计算服务暂时离线，请稍后重试'}
            if sum(not state[k].get('bulk') for k in active) >= MAX_PENDING:
                return {'error':'矩阵队列已满，请稍后重试'}
            now = time.time()
            if cached and now - job.get('finished_at',0) < 600:
                return {'error':'本题最近 10 分钟内已完成计算，请先查看现有结果'}
            if now - job.get('requested_at',0) < 60:
                return {'error':'已收到请求，请稍后重试'}
            job = {'status':'queued','requested_at':now,'done':0}
            state[key] = job
            save(BASE/'jobs.json',state)
            active.append(key)
        r = {'qid':q,'status':job.get('status','done' if cached else 'idle'),'online':healthy,
             'completed':job.get('done',0),'total':job.get('total',0),
             'message':job.get('message',''),'running':running,'active':[int(k) for k in active],
             'ready':[i for i in allowed if result(i).is_file()]}
        if key in active:
            r['ahead'] = sum(1 for k in active if k != key and (state[k]['status']=='running' or state[k]['requested_at']<job['requested_at']))
            if not healthy: r.update(status='failed',message='计算服务暂时离线，之前的矩阵仍可查看')
        if cached:
            r['data'] = cached
        if r['status']=='done' and not cached:
            r.update(status='failed',message='矩阵文件不存在，请重新计算')
        return r

if __name__ == '__main__':
    req=json.load(sys.stdin)
    print(json.dumps(query(req['op'],int(req['qid'])), ensure_ascii=False))
