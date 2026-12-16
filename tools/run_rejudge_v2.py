"""Run a resumable, Docker-only replay in the frozen workspace created for v2."""
import argparse
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor, wait, FIRST_COMPLETED
from contextlib import closing
from datetime import datetime
import fcntl
import json
import os
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys
import time
from types import SimpleNamespace

from local.tools.prepare_rejudge_v2 import BASE, PLAN, RESULTS, NAMES, digest, read, save
from local.tools import run_batch as rb
from local.tools.batch_inputs import verdict
from local.common import KEY_TO_LABEL, LABEL_TO_KEY
from local.dashboard.scripts import judge_all_models as writer
from local.harness import runner
from local.harness.identity import code_sha, image_digest, judge_source_closure, result_errors
from local.judge import judge_one, load_cases
from local.tools.behavior_matrix import token_rows
from local.lab import metrics as mue

PROFILE = SimpleNamespace(max_cases=100, run_timeout_s=5)
MIN_FREE = 7 * 1024**3


def log(*args):
    print(rb.now(), *args, flush=True)


def space():
    while shutil.disk_usage(BASE).free < MIN_FREE:
        log("Low disk: paused until 7 GiB free")
        time.sleep(300)


def connect(path):
    return sqlite3.connect(path.resolve().as_uri() + "?mode=ro&immutable=1", uri=True)


def limited(pool, function, rows, limit):
    pending = {}
    it = iter(rows)
    while True:
        while len(pending) < limit:
            row = next(it, None)
            if row is None:
                break
            pending[pool.submit(function, row)] = row
        if not pending:
            return
        ready, _ = wait(pending, return_when=FIRST_COMPLETED)
        for future in ready:
            yield pending.pop(future), future.result()


class Batch:
    def __init__(self, name, live, plan, workers):
        self.live, self.name, self.workers = live, name, workers
        self.job = plan["batches"][name]
        self.admission = plan["admission"]
        self.root = RESULTS / "runs" / name
        self.db = self.root / "candidates.db"
        self.trans = RESULTS / "trans" / name
        self.is_trans = self.job["task"] == "trans"
        self.status_file = live / "results/batches" / f"{name}.status.json"
        self.db_path = live / "dashboard/packages/server/data" / f"local_{name}.db"
        self.fingerprint = digest(PLAN)
        if self.status_file.exists():
            self.status = read(self.status_file)
            if self.status.get("replay_id") != self.fingerprint:
                raise RuntimeError(f"Batch name conflict: {name}")
        else:
            if self.db_path.exists() or self.metrics_path().exists():
                raise FileExistsError(name)
            self.status = dict(batch=name, replay_id=self.fingerprint, state="pending",
                               stage="queued", message="等待全量重判", task=self.job["task"],
                               slots_expected=self.job["expected"], qids=self.job["qids"],
                               database=str(self.db_path), languages=rb.LANGS, models={})
            if self.is_trans:
                self.status.update(src="全部", targets=rb.LANGS)
            for model, stats in self.job["models"].items():
                self.status["models"][model] = dict(
                    generated=stats["generated"], judged=0, failed=stats.get("missing", 0),
                    missing=stats.get("missing", 0), samples=self.job["samples"], state="pending")
            self.update()

    def metrics_path(self):
        return self.live / "results/batches" / f"{self.name}.metrics.json"

    def update(self, **fields):
        self.status.update(fields, updated_at=rb.now())
        self.status["failed"] = sum(m["failed"] for m in self.status["models"].values())
        save(self.status_file, self.status)

    def paths(self, row):
        q, m, label, k, _, src, _ = row
        lang = LABEL_TO_KEY[label]
        if src == "snapshot":
            f = self.trans / "sources" / m / f"{q}_{label}_{k}.txt"
            result = self.trans / "source_results" / m / str(q) / f"{q}_{lang}_{k}.json"
        elif src:
            f = self.trans / "codes" / m / f"{q}_{KEY_TO_LABEL[src]}_{label}_{k}.txt"
            result = self.trans / "results" / m / str(q) / f"{q}_{src}_{lang}_{k}.json"
        else:
            d = self.root / "models" / m
            f = d / "codes" / f"{q}_{label}_{k}.txt"
            result = d / "results" / str(q) / f"{q}_{lang}_{k}.json"
        eligible = self.admission[str(q)] in ("verified", "legacy")
        if not eligible:
            result = self.root / "diagnostic" / m / str(q) / result.name
        return f, result, eligible

    def judge(self, row):
        q, m, label, k, code, src, sha = row
        f, result, eligible = self.paths(row)
        if result.exists():
            old = read(result)
            seen = old.get("_identity", {}).get("submission", {}).get("sha", old.get("submitted_sha"))
            if seen != sha or result_errors(old):
                raise RuntimeError(f"Invalid checkpoint {result}")
            return "judged" if eligible else "diagnostic"
        if code_sha(code) != sha:
            raise RuntimeError("Candidate hash changed")
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(code, encoding="utf-8")
        try:
            if eligible and not src:
                writer.judge_slot(f, result, PROFILE)
            else:
                out = judge_one(f, "trans" if src and src != "snapshot" else "gen",
                                30 if src else 100, "docker", 5)
                errors = result_errors(out)
                if errors:
                    raise ValueError(f"{errors} {str(out.get('_meta',{}).get('error',''))[:150]}")
                out.update(submitted_sha=sha, replay_id=self.fingerprint, eligible=eligible)
                save(result, out)
        except Exception as exc:
            return "error " + type(exc).__name__ + ": " + str(exc)[:400]
        return "judged" if eligible else "diagnostic"

    def execute(self):
        if self.status["state"] == "done":
            return
        if digest(self.db) != self.job["db_sha"]:
            raise RuntimeError(f"Frozen inputs changed: {self.name}")
        self.status.setdefault("started_at", rb.now())
        self.update(state="running", stage="judge", message="使用归档候选全量重判")
        writer.ORIG_DB = self.db
        fields = "qid,model_name,language,attempt_num,code,source,submitted_sha"
        with (closing(connect(self.db)) as db, ThreadPoolExecutor(self.workers) as pool,
              (self.root / "failures.jsonl").open("a", encoding="utf-8") as failures):
            for model, data in self.status["models"].items():
                if data["state"] == "done":
                    continue
                data.update(state="judging", judged=0, diagnostic=0, judge_failed=0,
                            source_judged=0, source_failed=0, failed=data["missing"])
                self.update(stage=f"judge:{model}")
                rows = db.execute(f"SELECT {fields} FROM gen_codes WHERE model_name=? ORDER BY id", (model,))
                counter = Counter()
                started = last = time.monotonic()
                log(self.name, model, "judging", data["generated"])
                for i, (row, outcome) in enumerate(limited(pool, self.judge, rows, self.workers*2), 1):
                    q, m, label, k, _, src, sha = row
                    if outcome.startswith("error"):
                        print(json.dumps([q,m,label,k,src,sha,outcome]), file=failures, flush=True)
                        data["source_failed" if src == "snapshot" else "judge_failed"] += 1
                        counter["errors"] += 1
                    else:
                        data["source_judged" if src == "snapshot" else outcome] += 1
                    data["failed"] = data["missing"] + data["judge_failed"] + data["diagnostic"]
                    if i % 100 == 0 or time.monotonic()-last > 20 or i == 1:
                        last = time.monotonic()
                        space()
                        if counter["errors"] >= 10 and counter["errors"] >= 0.8 * i:
                            raise RuntimeError("Repeated infrastructure failures, see failures.jsonl")
                        self.update()
                        log(self.name, m, i, "processed", data["judged"], "judged",
                            data["diagnostic"], "diagnostic", data["judge_failed"], "unresolved",
                            round(i*3600/(last-started), 1), "per hour")
                if data["judged"] + data["diagnostic"] + data["judge_failed"] != data["generated"]:
                    raise RuntimeError("Incomplete model stage")
                data["state"] = "done"
                self.update()
        self.update(stage="metrics", message="汇总完整的判题结果")
        self.publish()
        if self.name == NAMES[1]:
            self.behavior()
        self.update(state="done", stage="done", message="全量重判结束，缺失和未验证项单列")
        log(self.name, "done")

    def publish(self):
        models, qs = list(self.job["models"]), self.job["qids"]
        dbout = rb.DATA / f"local_{self.name}.db"
        if self.is_trans:
            stats = dict(task="trans", samples=1, src="全部", targets=rb.LANGS, models={})
            for m in models:
                sources = {(q,s,1):verdict(self.trans/"source_results"/m/str(q)/f"{q}_{s}_1.json")
                           for q in qs for s in KEY_TO_LABEL}
                pairs = {}
                for src in KEY_TO_LABEL:
                    sub = rb.compute_trans_metrics(m, qs, src, [t for t in KEY_TO_LABEL if t!=src],
                                                   1, self.trans/"results"/m, sources)
                    pairs.update(sub["models"][m]["pairs"])
                stats["models"][m] = {"pairs":pairs}
            if not self.db_path.exists():
                if dbout.exists():
                    dbout.rename(dbout.with_suffix(f".partial-{time.time_ns()}"))
                rb._write_trans_db(self.name, models, qs, list(KEY_TO_LABEL), list(KEY_TO_LABEL),
                                   1, self.trans, stats)
        else:
            stats = rb.compute_metrics(models, qs, rb.LANGS, self.job["samples"],
                                       result_root=self.root / "models")
            if not self.db_path.exists():
                subprocess.run([sys.executable, "-B", "-m", "local.dashboard.scripts.import_local_results",
                                "--only-models", ",".join(models), "--qids", ",".join(map(str,qs)),
                                "--out", str(dbout)], cwd=BASE, check=True,
                               env=dict(os.environ, MCI_BATCH_ROOT=str(self.root)))
        table = "trans_slots" if self.is_trans else "local_results"
        with closing(connect(self.db_path if self.db_path.exists() else dbout)) as db:
            count = db.execute("SELECT count(*) FROM " + table).fetchone()[0]
            if count != sum(m["judged"] for m in self.status["models"].values()):
                raise RuntimeError(f"Dashboard count mismatch: {count}")
            if not self.is_trans and db.execute(
                    "SELECT count(*) FROM local_results WHERE identity_status!='current'").fetchone()[0]:
                raise RuntimeError("Non-current generation evidence")
        if not self.db_path.exists():
            os.link(dbout, self.db_path)
        link = self.live / "results" / ("trans" if self.is_trans else "runs") / self.name
        link.parent.mkdir(parents=True, exist_ok=True)
        target = self.trans if self.is_trans else self.root
        if not link.exists():
            link.symlink_to(target, target_is_directory=True)
        if link.resolve() != target.resolve():
            raise FileExistsError(link)
        stats.update(replay_id=self.fingerprint, coverage=self.status["models"])
        save(self.metrics_path(), stats)

    def behavior(self):
        from beh_batch_frozen import observe_many
        queries = self.job["qids"]
        self.update(stage="behavior", message="重算五次采样的行为矩阵", behavior_total=len(queries))
        with closing(connect(self.db)) as db, ThreadPoolExecutor(self.workers) as pool:
            for index, q in enumerate(queries, 1):
                dest = self.live / "results/behavior" / f"{self.name}__{q}.json"
                if dest.exists() and read(dest).get("replay_id") == self.fingerprint:
                    continue
                space()
                probes = load_cases(q)[:5]
                groups = defaultdict(list)
                failures = []
                def observe(row):
                    m, label, k, code = row
                    try:
                        return observe_many(q, LABEL_TO_KEY[label], code, probes, backend="docker", timeout=10)
                    except Exception as e:
                        failures.append([m,label,k,str(e)[:120]])
                        return [{"kind":"infrastructure_error"} for _ in probes]
                rows = db.execute("SELECT model_name,language,attempt_num,code FROM gen_codes WHERE qid=?", (q,))
                for (m, label, k, _), outcomes in limited(pool, observe, rows, self.workers*2):
                    groups[m, label].append(dict(id=str(k), outcomes=outcomes))
                out = defaultdict(dict)
                for (m, label), cands in groups.items():
                    cands.sort(key=lambda x:x["id"])
                    analysis = mue.analyze(cands)
                    entry = {key:analysis.get(key) for key in ("matrix","uncertainty","reason",
                             "mean_pairwise_agreement","behavior_groups","outcome_counts")}
                    entry.update(labels=[x["id"] for x in cands], selected=analysis.get("selected_candidate"),
                                 tokens=[token_rows(x["outcomes"]) for x in cands])
                    out[m][label] = entry
                save(dest, dict(batch=self.name, qid=q, cases=len(probes), method=mue.METHOD,
                                models=out, failures=failures, replay_id=self.fingerprint))
                self.update(behavior_done=index)
                log("behavior", q, index, len(failures), "errors")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", type=Path, required=True)
    parser.add_argument("--workers", type=int, choices=range(1,11), default=7)
    args = parser.parse_args()
    live = args.live.resolve()
    if not (live / "results/batches/eval10_all.status.json").exists() or live == BASE / "local":
        raise ValueError("Expected separate dashboard and frozen directories")
    with (BASE / "run.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        plan = read(PLAN)
        if image_digest()!=plan["image"] or dict(judge_source_closure())!=plan["judge"]:
            raise RuntimeError("Judge or image drift")
        runner.DOCKER_IMAGE = plan["image"]
        batches = [Batch(n, live, plan, args.workers) for n in NAMES]
        for b in batches:
            try:
                space()
                b.execute()
            except Exception as exc:
                b.update(state="failed", message=str(exc)[:200])
                raise


if __name__ == "__main__":
    main()
