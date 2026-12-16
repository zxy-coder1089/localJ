"""Reconcile the original eval10/stab10 split jobs against archived submission hashes.

Outputs are offline diagnostics. Do not publish them as uniform rejudgments.
"""
import argparse
from collections import Counter, defaultdict
from contextlib import closing
import json
from pathlib import Path
import sqlite3

from local.common import LOCAL_DIR, LABEL_TO_KEY, KEY_TO_LABEL
from local.harness.identity import code_sha, corpus_admission
from functools import lru_cache
from local.judge import parse_code_filename
from local.tools.batch_inputs import verdict


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def collect(root, replays, issues):
    batches = root / "results/batches"
    check = lru_cache(None)(corpus_admission)
    report = {}
    for name, samples in (("eval10", 1), ("stab10", 5)):
        status = read(batches / f"{name}_all.status.json")
        report[name] = {}
        for model in status["models"]:
            totals = Counter()
            votes = defaultdict(list)
            for k in range(1, samples + 1):
                stem = name + "_" + model.replace(".", "_")
                if samples > 1:
                    stem += f"_s{k}"
                raw = read(batches / f"{stem}.{model}.s1.json")
                if raw["model"] != model:
                    raise ValueError(stem)
                codes = {(r["problem_id"], LABEL_TO_KEY[r["target_lang"]]): code_sha(r["code"])
                         for r in raw["results"] if r.get("code")}
                failed = {(r["problem_id"], LABEL_TO_KEY[r["target_lang"]]) for r in raw["failed"]}
                if len(codes) != len(raw["results"]) or failed.intersection(codes):
                    raise ValueError(f"Duplicate or blank candidates: {stem}")
                totals.update(generated=len(codes), generation_failed=len(failed))
                db = root / f"dashboard/packages/server/data/local_{stem}.db"
                with closing(sqlite3.connect(db.resolve().as_uri() + "?mode=ro", uri=True)) as con:
                    rows = {(q, lang): (status, sha) for q, lang, status, sha in con.execute(
                        """SELECT qid,lang,ac_status,json_extract(identity_json,'$.submission.sha')
                           FROM local_results WHERE model=? AND state='SUCCESS' AND cand=1""", (model,))}
                for q, lang in sorted(set(codes) | failed):
                    slot = q, lang
                    status, sha = rows.get(slot, (None, None))
                    issue = ""
                    if slot in failed:
                        issue = "failed_with_old_verdict" if status else "generation_failure"
                        status = None
                    elif not status:
                        issue = "missing_judgment"
                        if check(q) != "verified":
                            totals["missing_with_unverified_corpus"] += 1
                    elif sha != codes[slot]:
                        issue = "wrong_submission"
                        status = None
                    if issue:
                        totals[issue] += 1
                        retry = replays.get((model, q, lang, k)) if samples == 5 else None
                        if retry and retry["raw_sha"] == codes.get(slot):
                            fresh = retry["raw"]["ac_status"]
                            if fresh != "unavailable":
                                status = fresh
                                totals["recovered"] += 1
                        issues.append([stem, q, lang, issue, status])
                    if status:
                        totals["matched_or_recovered"] += 1
                        votes[slot].append(status == "Accepted")
            complete = [v for v in votes.values() if len(v) == samples]
            totals["complete_slots"] = len(complete)
            totals["pass1"] = round(sum(map(sum, complete)) / (len(complete)*samples), 6) if complete else None
            totals["passN_rate"] = round(sum(map(any, complete)) / len(complete), 6) if complete else None
            report[name][model] = dict(totals)

    base = root / "results/trans/trans10_all"
    status = read(batches / "trans10_all.status.json")
    report["trans10"] = {}
    for model in status["models"]:
        totals = Counter()
        for q in status["qids"]:
            for src, source_label in KEY_TO_LABEL.items():
                source = base / "sources" / model / f"{q}_{source_label}_1.txt"
                for tgt, label in KEY_TO_LABEL.items():
                    if src == tgt:
                        continue
                    code = base / "codes" / model / f"{q}_{source_label}_{label}_1.txt"
                    path = base / "results" / model / str(q) / f"{q}_{src}_{tgt}_1.json"
                    if not source.exists():
                        reason = "missing_source"
                    elif not code.exists():
                        reason = "missing_translation"
                    elif not verdict(path):
                        reason = "missing_or_incomplete_judgment"
                    else:
                        totals["completed"] += 1
                        continue
                    totals[reason] += 1
                    retry = replays.get((model, q, src, tgt, 1))
                    fresh = None
                    if reason == "missing_or_incomplete_judgment" and retry:
                        if code_sha(code.read_text(encoding="utf-8")) == retry["raw_sha"]:
                            fresh = retry["raw"]["ac_status"]
                            totals["recovered"] += 1
                            totals["completed"] += 1
                    issues.append([model, q, f"{src}->{tgt}", reason, fresh])
        report["trans10"][model] = dict(totals)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=LOCAL_DIR)
    parser.add_argument("--recovered", type=Path, nargs="+", default=[])
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    replays = {}
    for file in args.recovered:
        for row in map(json.loads, file.read_text(encoding="utf-8").splitlines()):
            if row["raw"]["ac_status"] == "unavailable":
                continue
            meta = parse_code_filename(row["file"])
            key = ((row["model"], meta["qid"], meta["lang"], meta["cand"])
                   if meta["task"] == "gen" else
                   (row["model"], meta["qid"], meta["src"], meta["tgt"], meta["cand"]))
            if key in replays:
                raise ValueError(f"Duplicate replay: {key}")
            replays[key] = row
    issues = []
    report = collect(args.root, replays, issues)
    with args.out.open("x", encoding="utf-8") as out:
        json.dump({"summary": report, "issues": issues}, out, indent=2)
    for batch, models in report.items():
        print(batch, sum((Counter({k: v for k, v in m.items() if isinstance(v, int)})
                          for m in models.values()), Counter()))


if __name__ == "__main__":
    main()
