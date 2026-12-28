"""Single worker for a frozen, fixed batch. Runs under a separate service from the website."""
import fcntl,hashlib,json,os,re,shutil,signal,sqlite3,subprocess,sys,time
from pathlib import Path
from matrix_store import BATCH,BASE,HERE,load,save,lock,read_state,result

ROOT=Path(os.environ.get('MCIBENCH_ROOT', HERE.parents[6])).resolve()
WORK=HERE/'work'
STATUS=ROOT/'local/results/batches'/(BATCH+'.status.json')
DB=Path(os.environ.get('MCIBENCH_MATRIX_DB', ROOT/'local/results/runs'/BATCH/'candidates.db')).resolve()

def digest(path):
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def snapshot():
    pins=load(HERE/'snapshot.json')
    for f,sha in ((STATUS,pins['status_sha256']),(DB,pins['db_sha256'])):
        if digest(f)!=sha:
            raise ValueError('candidate snapshot mismatch')
    s=load(STATUS)
    if len(s['qids'])!=100 or len(set(s['qids']))!=100 or len(s['models'])!=10:raise ValueError('batch size')
    return s

def validate(q,d):
    if (d['batch'],d['qid'],d['cases'],d['method'])!=(BATCH,q,5,'code-mue-v1-spec-normalized'):
        raise ValueError('unexpected metadata')
    con=sqlite3.connect(DB.as_uri()+'?mode=ro',uri=True)
    try:
        entries=con.execute('SELECT model_name,language,attempt_num FROM gen_codes WHERE qid=? AND length(code)>0 ORDER BY attempt_num',(q,)).fetchall()
    finally:con.close()
    expected={}
    for model,language,a in entries:expected.setdefault((model,language),[]).append(str(a))
    cells={(m,l):v for m,row in d['models'].items() for l,v in row.items()}
    if len(entries)!=500 or any(a!=list("12345") for a in expected.values()) or len(expected)!=100 or expected.keys()!=cells.keys():raise ValueError('missing groups')
    for k,labels in expected.items():
        cell=cells[k]
        n=len(labels)
        w=cell['matrix']
        counts=cell.get('outcome_counts') or {}
        if cell['labels']!=labels or not w or len(w)!=n or sum(counts.values())!=5*n or counts.get('infrastructure_error'):
            raise ValueError('invalid matrix or judge infrastructure error '+str(k))
        if len(cell['tokens'])!=n or any(len(v)!=5 for v in cell['tokens']):raise ValueError('probe count')
        for i,row in enumerate(w):
            if len(row)!=n or row[i]!=1 or any(x!=w[j][i] or not 0<=x<=1 for j,x in enumerate(row)):raise ValueError('bad matrix')
    return len(entries)

def update(q,**fields):
    with lock():
        state=read_state()
        state[str(q)].update(fields)
        save(BASE/'jobs.json',state)

def monitor(q,log,alive,start):
    last=-1
    while alive():
        (BASE/'heartbeat').touch()
        if log.exists():
            lines=log.read_text(errors='replace')
            totals=re.findall(r'q\d+: (\d+) 个候选',lines)
            counts=re.findall(r'进度 (\d+)/(\d+)',lines)
            done,total=map(int,counts[-1]) if counts else (0,int(totals[-1]) if totals else 0)
            if done!=last:update(q,status='running',done=done,total=total,started_at=start);last=done
        time.sleep(4)

def run(q):
    print('begin',q,time.ctime(),flush=True)
    s=snapshot()
    if q not in s['qids']:raise ValueError('not in snapshot')
    if shutil.disk_usage(WORK).free<6*1024**3:raise RuntimeError('disk space')
    log=WORK/f'job-{q}-{time.time_ns()}.log'
    stage=WORK/'staging'/(BATCH+'__'+str(q)+'.json')
    start=time.time()
    update(q,status='running',started_at=start)
    with log.open('wb') as out:
        env={'HOME':str(Path.home()),'PATH':'/usr/local/bin:/usr/bin:/bin','LANG':'C.UTF-8','PYTHONPATH':str(ROOT),'MX':str(WORK),'MCIBENCH_MATRIX_DB':str(DB),'OPENBLAS_NUM_THREADS':'1','OMP_NUM_THREADS':'1'}
        p=subprocess.Popen([sys.executable,'-Bu',str(HERE/'replay.py'),'--batch',BATCH,'--qid',str(q),'--samples','5','--max-cases','5','--workers','3','--backend','docker'],cwd=ROOT,env=env,stdout=out,stderr=subprocess.STDOUT,start_new_session=True)
        def alive():
            if p.poll()!=None:return False
            if time.time()-start>7200:
                os.killpg(p.pid,signal.SIGTERM)
                p.wait(timeout=20)
                raise TimeoutError('worker deadline')
            return True
        monitor(q,log,alive,start)
        if p.wait()!=0 or stage.stat().st_mtime<start:raise RuntimeError('runner error')
    publish(q,stage)

def publish(q,stage):
    d=load(stage)
    n=validate(q,d)
    save(result(q),d)
    update(q,status='done',done=n,total=n,finished_at=time.time(),message='')
    print('published',q,n,time.ctime(),flush=True)

def failed(q,reason):
    update(q,status='failed',finished_at=time.time(),message=reason)

def retry_or_fail(q,reason):
    with lock():
        state=read_state()
        job=state[str(q)]
        retries=job.get('retries',0)
        if job.get('bulk') and retries<2:
            job.update(status='queued', requested_at=time.time(), retries=retries+1,
                       done=0, message=reason)
        else:
            job.update(status='failed', finished_at=time.time(), message=reason)
        save(BASE/'jobs.json',state)

def report(ids):
    state=read_state()
    completed=[q for q in ids if result(q).is_file()]
    counts={k:[q for q in ids if state.get(str(q),{}).get('status')==k] for k in ('running','queued','failed')}
    info=dict(batch=BATCH,updated_at=time.time(),total=len(ids),ready=completed,**counts)
    if not counts['running'] and not counts['queued']:
        info['verified']=[]
        for q in completed:
            try:
                validate(q,load(result(q)))
                info['verified'].append(q)
            except Exception as exc:
                print('audit',q,repr(exc),flush=True)
        info['complete']=len(info['verified'])==len(ids) and not counts['failed']
        print('final audit',len(info['verified']),len(ids),info['complete'],flush=True)
    save(WORK/'bulk-status.json',info)

def main():
    WORK.mkdir(exist_ok=True)
    BASE.mkdir(parents=True,exist_ok=True)
    guard=(WORK/'worker.lock').open('a')
    fcntl.flock(guard,fcntl.LOCK_EX|fcntl.LOCK_NB)
    ids=snapshot()['qids']
    if ids!=load(HERE/'matrix-ids.json'):raise ValueError('whitelist mismatch')
    with lock():
        if not (BASE/'jobs.json').exists():save(BASE/'jobs.json',{})
    for k,j in read_state().items():
        if j['status']=='running':
            retry_or_fail(int(k),'计算进程被中断。')
    last_report=None
    while True:
        (BASE/'heartbeat').touch()
        stamp=(BASE/'jobs.json').stat().st_mtime_ns
        if stamp!=last_report:
            report(ids)
            last_report=stamp
        queued=sorted((v['requested_at'],int(k)) for k,v in read_state().items() if v['status']=='queued' and int(k) in ids)
        if not queued:
            time.sleep(4)
            continue
        if shutil.disk_usage(WORK).free < 6*1024**3:
            print('waiting for disk space',flush=True)
            time.sleep(45)
            continue
        q=queued[0][1]
        try:run(q)
        except Exception as e:
            print(q,repr(e),flush=True)
            retry_or_fail(q,'本轮执行或完整性检查未通过，未覆盖原矩阵。')
            time.sleep(30)

if __name__=='__main__':main()
