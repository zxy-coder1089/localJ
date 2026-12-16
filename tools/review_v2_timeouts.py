"""One-shot, read-only review of frozen v2 results after all three writers exit."""
from collections import Counter, defaultdict
from contextlib import closing
import argparse
import fcntl
import json
import os
from pathlib import Path
import time

from local.tools.run_rejudge_v2 import (BASE, RESULTS, PLAN, NAMES, Batch, connect, digest,
    image_digest, judge_source_closure, read, save, code_sha, runner, judge_one, result_errors,
    log, space)

TLE = "Time Limit Exceeded"
OUT = BASE / "timeout_review"


def reason(result, failure, label):
    if result is None:
        # A recorded timeout budget alone does not prove a timeout.
        if ("'asan_status': 'timeout'" in failure or "ASan check did not complete: " + TLE in failure):
            return "asan_timeout"
        if label in ("C", "C++") and not any(
                key in failure for key in ("template.all", "unsupported problem:", "driver render failed:")):
            return "unresolved_c_family"
        return None
    meta = result.get("_meta", {})
    if meta.get("asan_status") == "timeout":
        return "asan_timeout"
    if result.get("ac_status") == TLE:
        return "tle"
    if any(a.get("status") == TLE for a in meta.get("asan_attempts", [])):
        return "asan_attempt_timeout"
    return None


def enumerate_cases(batch, counts):
    errors = defaultdict(list)
    for line in (batch.root / "failures.jsonl").read_text().splitlines():
        q, model, label, k, src, sha, err = json.loads(line)
        errors[q, model, label, k, src, sha].append(err)
    if digest(batch.db) != batch.job["db_sha"]:
        raise RuntimeError("Candidate database changed")
    with closing(connect(batch.db)) as db:
        for row in db.execute("SELECT qid,model_name,language,attempt_num,code,source,submitted_sha FROM gen_codes"):
            q, model, label, k, code, src, sha = row
            f, path, eligible = batch.paths(row)
            key = q, model, label, k, src, sha
            data = read(path) if path.exists() else None
            if data is not None:
                found = data.get("_identity", {}).get("submission", {}).get("sha", data.get("submitted_sha"))
                if found != sha:
                    raise RuntimeError(f"Stale submission at {path}")
            why = reason(data, errors[key][-1] if key in errors else "", label)
            counts["scanned"] += 1
            if data is None:
                counts["missing_result"] += 1
            if not why:
                continue
            if code_sha(code) != sha or code_sha(f.read_text(encoding="utf-8")) != sha:
                raise RuntimeError(f"Changed code at {f}")
            counts[why] += 1
            yield dict(batch=batch.name, qid=q, model=model, language=label, attempt=k,
                       source=src, eligible=eligible, sha=sha, reason=why, errors=errors.get(key, []),
                       original=(data or {}).get("ac_status"), code_file=str(f.relative_to(BASE)),
                       result_file=str(path.relative_to(BASE)))


def wait_for_capacity():
    space()
    while os.getloadavg()[0] > 0.80 * (os.cpu_count() or 1):
        time.sleep(30)


def replay(case):
    wait_for_capacity()
    f = BASE / case["code_file"]
    if code_sha(f.read_text(encoding="utf-8")) != case["sha"]:
        raise RuntimeError(f"Changed code at {f}")
    src = case["source"]
    try:
        data = judge_one(f, "trans" if src and src != "snapshot" else "gen",
                         30 if src else 100, "docker", 5)
    except Exception as exc:
        return dict(verdict="infrastructure_error", error=str(exc)[:400])
    meta = data.get("_meta", {})
    problems = result_errors(data)
    verdict = "incomplete" if problems else data.get("ac_status")
    if meta.get("asan_status") == "timeout":
        verdict = "asan_timeout"
    return dict(verdict=verdict, issues=problems, runtime=data.get("runtime"),
                asan_status=meta.get("asan_status"), asan_attempts=meta.get("asan_attempts"),
                error=(meta.get("asan_error") or meta.get("error") or "")[:400],
                load=os.getloadavg()[0])


def classify(case, attempts):
    outcomes = {x["verdict"] for x in attempts}
    if "infrastructure_error" in outcomes or "incomplete" in outcomes:
        return "needs_review"
    if len(outcomes) != 1:
        return "variable"
    if case["reason"] == "unresolved_c_family":
        return "original_unknown"
    if outcomes == {TLE if case["reason"] == "tle" else "asan_timeout"}:
        return "reproduced"
    return "not_reproduced"


def run(live, wait):
    plan = read(PLAN)
    rid = digest(PLAN)
    if wait:
        for name in NAMES:
            # Each worker owns this exclusive lock until its batch exits.
            log("Waiting for", name)
            with (BASE / f"run.{name}.lock").open("r") as lock:
                fcntl.flock(lock, fcntl.LOCK_SH)
    for name in NAMES:
        state = read(live / "results/batches" / f"{name}.status.json")
        if state.get("replay_id") != rid or state.get("state") != "done":
            raise RuntimeError(f"{name} not complete or wrong plan. Resume review after batch recovery.")
    if image_digest() != plan["image"] or dict(judge_source_closure()) != plan["judge"]:
        raise RuntimeError("Judge or Docker image drift")
    runner.DOCKER_IMAGE = plan["image"]
    counts = defaultdict(Counter)
    cases = []
    for name in NAMES:
        cases.extend(enumerate_cases(Batch(name, live, plan, 1), counts[name]))
        log(name, dict(counts[name]))
    save(OUT / "cases.json", dict(replay_id=rid, counts=counts, cases=cases))
    totals = defaultdict(Counter)
    for i, case in enumerate(cases, 1):
        dest = OUT / "rechecks" / case["result_file"]
        item = read(dest) if dest.exists() else dict(replay_id=rid, case=case, attempts=[])
        if item["replay_id"] != rid or item["case"] != case:
            raise RuntimeError(f"Review checkpoint mismatch: {dest}")
        while len(item["attempts"]) < 2:
            item["attempts"].append(replay(case))
            save(dest, item)
        item["finding"] = classify(case, item["attempts"])
        totals[case["batch"]][case["reason"] + "/" + item["finding"]] += 1
        save(dest, item)
        if i == 1 or i % 25 == 0:
            log("rechecked", i, "of", len(cases))
    save(OUT / "summary.json", dict(replay_id=rid, counts=counts, findings=totals, cases=len(cases)))
    log("review complete", len(cases), dict(totals))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", type=Path, required=True)
    parser.add_argument("--wait", action="store_true")
    args = parser.parse_args()
    OUT.mkdir(exist_ok=True)
    with (OUT / "review.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        run(args.live.resolve(), args.wait)
