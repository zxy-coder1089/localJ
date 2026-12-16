"""Offline v2 supplement. Never write into the original replay or its dashboard."""
import argparse
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import fcntl
import json
import os
from pathlib import Path
import time

from local.common import LABEL_TO_KEY, load_snippet
from local.harness.identity import (code_sha, image_digest, judge_source_closure, result_errors,
                                    corpus_admission, corpus_content_sha, template_sha)
from local.harness import runner
from local.harness.render import build_entries, extract_plain_entry
from local.harness.output_drivers import render_output_driver
from local.harness.output_protocol import OutputCollector
from local.harness.typespec import parse_python_snippet, PlainSig, drop_unrepresentable
from local.judge import load_cases
from local.tools.prepare_rejudge_v2 import BASE, NAMES, read, save, digest
from local.tools.run_rejudge_v2 import connect, log, space, limited, writer, PROFILE
from local.tools import translation_metrics
from local.tools.translation_metrics import record, summarize

OUT = BASE / "supplement"
C_FIXES = {49,131,480,1093,2469,721,1125,1436,1773,1807,2115,1018,1023,1177,
           1431,1630,1744,2076,3152,1545,1629,3304,3307,1859,2121,2177,2178,
           2217,2569,3261,3127,3145}
NESTED = {721,1125,1436,1773,1807,2115,3127}
LANG_FIXES = {"C":C_FIXES,"Rust":NESTED|{26,80},"Java":NESTED|{3145}}


def capacity():
    space()
    while os.getloadavg()[0] > 0.8 * (os.cpu_count() or 1):
        time.sleep(30)


def database(v, plan, name):
    path = v/"local/results/runs"/name/"candidates.db"
    if digest(path) != plan["batches"][name]["db_sha"]:
        raise RuntimeError("Candidate digest mismatch")
    return path


def check_reruns(v, plan, workers):
    name = NAMES[0]
    writer.ORIG_DB = database(v, plan, name)
    all_langs = {int(q) for q,status in plan["admission"].items() if status=="unverifiable"} | {26,1431}
    def rows(db):
        for row in db.execute("select qid,model_name,language,attempt_num,submitted_sha,code from gen_codes"):
            q,m,label,k,sha,code = row
            if q in all_langs or q in LANG_FIXES.get(label, set()):
                yield row
    def rerun(row):
        q,m,label,k,sha,code = row
        root = OUT/"models"/m
        file = root/"codes"/f"{q}_{label}_{k}.txt"
        path = root/"results"/str(q)/f"{q}_{LABEL_TO_KEY[label]}_{k}.json"
        if code_sha(code)!=sha or corpus_admission(q)!="verified":
            raise RuntimeError("Unverified input")
        if path.exists():
            item = read(path)
            if item["_identity"]["submission"]["sha"] != sha or result_errors(item):
                raise RuntimeError("Invalid checkpoint")
            return item["ac_status"]
        capacity()
        file.parent.mkdir(exist_ok=True, parents=True)
        file.write_text(code)
        try:
            result, _ = writer.judge_slot(file,path,PROFILE)
        except Exception as e:
            return "unresolved: " + str(e)[:900]
        return result["ac_status"]
    outcomes = Counter()
    errors = []
    with closing(connect(writer.ORIG_DB)) as db, ThreadPoolExecutor(workers) as pool:
        for i,(row,status) in enumerate(limited(pool,rerun,rows(db),workers*2),1):
            if status.startswith("unresolved:"):
                errors.append([*row[:5],status])
                status = "unresolved"
            outcomes[status] += 1
            if i==1 or i%100==0:
                log("supplement",i,dict(outcomes))
    save(OUT/"generation.json",dict(outcomes=outcomes,errors=errors))
    log("generation supplement",dict(outcomes))


def observe(q,lang,code,cases,sig):
    entry = extract_plain_entry(lang,load_snippet(q,lang)) if isinstance(sig,PlainSig) else {}
    driver = render_output_driver(lang,sig,entry,cases,code,qid=q)
    collector = OutputCollector(q,cases,signature=sig)
    capacity()
    res = runner.run_submission(lang,driver,limit=len(cases),backend="docker",
                                run_timeout_s=5,output_verifier=collector)
    if res.status!="Collected":
        return res.status,None
    return res.status,collector.outputs


def compare_outputs(source, target):
    # Strict typed JSON equality on the same inputs. A failed run has no output vector.
    if not source or not target or len(source)!=len(target):
        return None
    return sum(a==b for a,b in zip(source,target)),len(source)


def checked(path,sha):
    if not path.exists():
        return None
    d=read(path)
    if d["submitted_sha"]!=sha or result_errors(d):
        raise RuntimeError(f"Invalid frozen evidence {path}")
    return d["ac_status"]


def coverage(v,plan):
    """Report intersections without changing denominators or model rankings."""
    report={}
    for name in NAMES:
        b=plan["batches"][name]
        models=list(b["models"])
        counts={stage:{m:Counter() for m in models} for stage in ("archived","completed","supplemented")}
        with closing(connect(database(v,plan,name))) as db:
            for q,m,label,k,src,sha in db.execute(
                    "select qid,model_name,language,attempt_num,source,submitted_sha "
                    "from gen_codes where source!='snapshot'"):
                key=q,label,src
                counts["archived"][m][key]+=1
                lang=LABEL_TO_KEY[label]
                if src:
                    file=v/"local/results/trans"/name/"results"/m/str(q)/f"{q}_{src}_{lang}_{k}.json"
                    ok=bool(checked(file,sha))
                else:
                    path=Path("models")/m/"results"/str(q)/f"{q}_{lang}_{k}.json"
                    file=v/"local/results/runs"/name/path
                    ok=False
                    if file.exists():
                        d=read(file)
                        if d["_identity"]["submission"]["sha"]!=sha or result_errors(d):
                            raise RuntimeError(f"Stale evidence {file}")
                        ok=True
                if ok:
                    counts["completed"][m][key]+=1
                if name==NAMES[0] and (OUT/path).exists():
                    d=read(OUT/path)
                    if d["_identity"]["submission"]["sha"]!=sha or result_errors(d):
                        raise RuntimeError(f"Invalid supplement {path}")
                    ok=True
                if ok:
                    counts["supplemented"][m][key]+=1
        report[name]={}
        for stage,by_model in counts.items():
            groups={m:{key for key,n in c.items() if n==b["samples"]} for m,c in by_model.items()}
            common=set.intersection(*groups.values())
            report[name][stage]=dict(planned=b["expected"]//b["samples"],common=len(common),
                union=len(set.union(*groups.values())),by_model={m:len(g) for m,g in groups.items()},
                lost_if_intersected={m:len(g)-len(common) for m,g in groups.items()})
        log("coverage",name,report[name]["completed"]["common"])
    save(OUT/"coverage.json",report)


def translations(v,plan,workers,with_outputs):
    name = NAMES[2]
    dbpath = database(v, plan, name)
    root = v/"local/results/trans"/name
    def group(g):
        m,q,src,k,source,targets=g
        dest=OUT/"behavior"/m/f"{q}_{src}_{k}.json"
        if with_outputs and dest.exists():
            return read(dest)
        scode,ssha = source
        sv=checked(root/"source_results"/m/str(q)/f"{q}_{src}_{k}.json",ssha)
        pairs=[]
        if with_outputs:
            sig=parse_python_snippet(load_snippet(q,"python3"))
            cases,_=drop_unrepresentable(sig,load_cases(q)[:30],build_entries(q))
            def collect(lang,code,status):
                if status not in ("Accepted","Wrong Answer","Runtime Error", "Time Limit Exceeded", "Memory Limit Exceeded", "Output Limit Exceeded"):
                    return status,None
                try:
                    return observe(q,lang,code,cases,sig)
                except Exception as e:
                    return "incomplete: "+str(e)[:180],None
            sr,so=collect(src,scode,sv)
        for tgt,code,sha in targets:
            tv=checked(root/"results"/m/str(q)/f"{q}_{src}_{tgt}_{k}.json",sha)
            row=dict(model=m,qid=q,source=src,target=tgt,attempt=k,source_sha=ssha,target_sha=sha,
                     source_status=sv,target_status=tv,behavior=None)
            if with_outputs:
                tr,to=collect(tgt,code,tv) if so is not None else ("source_unavailable",None)
                row.update(source_observation=sr,target_observation=tr,behavior=compare_outputs(so,to))
            pairs.append(row)
        if with_outputs:
            save(dest,pairs)
        return pairs

    def groups(db):
        for m in plan["batches"][name]["models"]:
            sources={}
            targets=defaultdict(list)
            for q,label,src,k,code,sha in db.execute(
                    "select qid,language,source,attempt_num,code,submitted_sha from gen_codes where model_name=?",(m,)):
                if code_sha(code)!=sha:
                    raise RuntimeError("Code hash mismatch")
                lang=LABEL_TO_KEY[label]
                if src=="snapshot":
                    sources[q,lang,k]=(code,sha)
                else:
                    targets[q,src,k].append((lang,code,sha))
            for key,rows in targets.items():
                yield m,*key,sources[key],rows

    models=defaultdict(Counter)
    directions=defaultdict(lambda:defaultdict(Counter))
    with closing(connect(dbpath)) as db, ThreadPoolExecutor(workers) as pool:
        for i,(_,rows) in enumerate(limited(pool,group,groups(db),2*workers),1):
            for r in rows:
                m=r["model"]
                pair=r["source"]+"->"+r["target"]
                for c in (models[m],directions[m][pair]):
                    record(c,r["source_status"],r["target_status"],r["behavior"])
            if i==1 or i%100==0:
                log("translations",with_outputs,i)
            if i%100==0 and with_outputs:
                save(OUT/"progress.json",{m:summarize(c) for m,c in models.items()})
    report={m:dict(overall=summarize(c),pairs={k:summarize(d) for k,d in directions[m].items()})
            for m,c in models.items()}
    save(OUT/("translation_outputs.json" if with_outputs else "translation_verdicts.json"),report)


def verify(v):
    plan=read(BASE/"archive_plan.json")
    if digest(v/"plan.json")!=digest(BASE/"archive_plan.json") or image_digest()!=plan["image"]:
        raise RuntimeError("Frozen archive or image changed")
    runner.DOCKER_IMAGE=plan["image"]
    manifest=dict(replay_id=digest(v/"plan.json"),judge=dict(judge_source_closure()),
                  code=digest(Path(__file__)),metrics=digest(Path(translation_metrics.__file__)),corpora={},templates={})
    for q in plan["batches"][NAMES[0]]["qids"]:
        if corpus_admission(q)!="verified":
            raise RuntimeError(f"Unverified corpus {q}")
        manifest["corpora"][str(q)]=corpus_content_sha(q)
        manifest["templates"][str(q)]=template_sha(q,"python3")["all"]
    path=OUT/"inputs.json"
    if path.exists() and read(path)!=manifest:
        raise RuntimeError("Changed supplement inputs")
    save(path,manifest)
    return plan


def main():
    p=argparse.ArgumentParser()
    p.add_argument("--archive",type=Path,required=True)
    p.add_argument("--wait",action="store_true")
    args=p.parse_args()
    v=args.archive.resolve()
    OUT.mkdir(exist_ok=True)
    with (OUT/"job.lock").open("a") as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        if args.wait:
            log("Waiting for the one-shot timeout review")
            with (v/"timeout_review/review.lock").open("r") as gate:
                fcntl.flock(gate,fcntl.LOCK_SH)
        if read(v/"timeout_review/summary.json")["replay_id"]!=digest(v/"plan.json"):
            raise RuntimeError("Review incomplete")
        plan=verify(v)
        translations(v,plan,3,False)
        check_reruns(v,plan,3)
        coverage(v,plan)
        translations(v,plan,3,True)
        log("supplement complete")


if __name__=="__main__":
    main()
