import sys, json, sqlite3, tempfile, io, contextlib, copy
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
sys.path.insert(0, 'D:/MCIBench-main')
from local.harness import identity as ID
from local.dashboard.scripts import judge_all_models as JM
from local.gen_testcases import validate as V, constraints as K
ROOT=Path('D:/MCIBench-main')
def out(name, value): print(name, json.dumps(value,ensure_ascii=False),flush=True)

# Actual source lookup versus production caller's language key.
db=ROOT/'MCIBench-test/dashboard/packages/server/data/mcibench.db'
for lang in ['python3','Python3','cpp','C++']:
    s=ID.submission_sha_from_db(db,2616,'gpt-4o',lang,1)
    out('lookup_'+lang,s)

with tempfile.TemporaryDirectory(prefix='review_d9015f4_') as td:
    t=Path(td)
    fake_db=t/'MCIBench-test/dashboard/packages/server/data/mcibench.db'
    fake_db.parent.mkdir(parents=True)
    c=sqlite3.connect(fake_db)
    c.execute('create table gen_codes(id integer,code text,qid integer,model_name text,language text,attempt_num integer)')
    c.execute('insert into gen_codes values(1,?,2616,?,?,1)',('old code','gpt-4o','Python3')); c.commit();c.close()
    rp=t/'local/results/all_models/gpt-4o/results/2616/2616_python3_1.json';rp.parent.mkdir(parents=True)
    args=SimpleNamespace(max_cases=1000,run_timeout_s=5,attempt=1)
    with patch.object(JM,'REPO',t),patch.object(ID,'image_digest',return_value='sha256:isolated-test'):
        ident=JM._slot_identity(rp,2616,args)
        rp.write_text(json.dumps({'_identity':ident,'_judge_version':JM._judge_fingerprint(),'_config':{'max_cases':1000,'run_timeout_s':5}}),encoding='utf-8')
        before=JM._result_is_current(rp,2616,args)
        old_sha=ID.submission_sha_from_db(fake_db,2616,'gpt-4o','Python3',1)['sha']
        c=sqlite3.connect(fake_db);c.execute('update gen_codes set code=?',('completely different code',));c.commit();c.close()
        new_sha=ID.submission_sha_from_db(fake_db,2616,'gpt-4o','Python3',1)['sha']
        after=JM._result_is_current(rp,2616,args)
        out('production_cache_repro',dict(identity_submission=ident['submission'],actual_code_changed=old_sha!=new_sha,before=before,after=after))
        for field in ['template','submission']:
            malformed=copy.deepcopy(ident)
            malformed[field]={'signature':None,'target':None} if field=='template' else {'sha':None,'found':False,'gen_codes_id':None,'attempt_num':1}
            out('incomplete_'+field+'_mismatch',ID.identity_mismatch(malformed,malformed))

    # Wrong expected on the very same legal input, plus unknown constraints.
    for q,old,new in [(2140,{'args':{'questions':[[10,1]]},'expected':10},{'args':{'questions':[[10,1]]},'expected':999}),
                      (2398,{'args':{'chargeTimes':[1],'runningCosts':[1],'budget':2},'expected':1},{'args':{'chargeTimes':[1],'runningCosts':[1],'budget':2},'expected':1})]:
        root=t/str(q);tc=root/'testcases';p=tc/str(q)/'cases.json';p.parent.mkdir(parents=True)
        p.write_text(json.dumps([old]),encoding='utf-8')
        src=root/'differential.json';src.write_text(json.dumps([{'qid':q,'ok':True,'cases':[new]}]),encoding='utf-8')
        log=io.StringIO();code=0
        with patch.object(V,'TESTCASES_DIR',tc),patch.object(V,'REPO_ROOT',root),patch.object(V,'load_ft_test_qids',return_value=[q]),contextlib.redirect_stdout(log):
            try: V.rebuild(src,True,SimpleNamespace(allow_stale_source=True,allow_drop=False,strict_unparsed=False))
            except SystemExit as e:code=e.code
        out('rebuild_'+str(q),dict(code=code,unknown=K.unparsed(q),result=json.loads(p.read_text(encoding='utf-8')),log=log.getvalue()))

# Current result and golden artifacts (read-only).
files=list((ROOT/'local/results/all_models').glob('*/results/*/*.json'))
count=0
for p in files:
    if json.loads(p.read_text(encoding='utf-8')).get('_identity') is not None: count+=1
gold=[json.loads(x) for x in (ROOT/'local/results/golden_check.json').read_text(encoding='utf-8').splitlines() if x.strip()]
out('artifacts',dict(results=len(files),identity_count=count,golden=len(gold),accepted=sum(x.get('status_full')=='Accepted' for x in gold),runtime_records=sum('runtime' in x for x in gold)))

c=sqlite3.connect(f'file:{(ROOT/"local/dashboard/packages/server/data/local.db").as_posix()}?mode=ro',uri=True)
out('schema_local_results',c.execute('pragma table_info(local_results)').fetchall())
W="s.lc_origin='submissions' and s.local_origin='all_models' and s.klass='false_ac' and s.leetcode='Time Limit Exceeded'"
rows=c.execute(f'''select s.model,s.qid,s.lang,s.task,s.cand,r.run_name,r.runtime from slots s join local_results r on s.model=r.model and s.qid=r.qid and s.lang=r.lang and s.task=r.task and s.cand=r.cand where {W}''').fetchall()
out('tle_join',dict(rows=len(rows),unique_slots=len({x[:5] for x in rows}),slow_rows=[x for x in rows if float((x[-1] or '0').split()[0])>=1000]))
rows2=c.execute(f'''select s.model,s.qid,s.lang,s.task,s.cand,r.run_name,r.runtime from slots s join local_results r on s.model=r.model and s.qid=r.qid and s.lang=r.lang and s.task=r.task and s.cand=r.cand and r.run_name=s.model||'_local' where {W}''').fetchall()
out('tle_join_current',dict(rows=len(rows2),unique_slots=len({x[:5] for x in rows2}),slow_rows=[x for x in rows2 if float((x[-1] or '0').split()[0])>=1000]))
c.close()
