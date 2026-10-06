# -*- coding: utf-8 -*-
"""Local judge: drop-in replacement for the LeetCode submission scripts.

Reads generated code files, renders per-language test drivers with the local
test corpus, runs them in the Docker sandbox, and writes result JSONs that are
byte-compatible with the historical LeetCode submission results:

    Submit_Result/Submit_Results_<NAME>/<qid>/<qid>_<langkey>_<n>.json       (gen)
    Submit_Result/Submit_Results_Trans_<NAME>/<qid>/<qid>_<src>_<tgt>_<n>.json (trans)

Result JSON (9 fields, always emitted):
    {submit_id, state, ac_status, total_testcases, total_correct,
     runtime, runtime_percentile, memory, memory_percentile}

Downstream (compute_passk.py / clean_results.py / DB import / dashboard) is
unchanged. Resume by result-file existence, like the old scripts.

Usage (run from the directory that contains Submit_Gen/Submit_Trans, typically
SFT_Full or the repo root):
    python local/judge.py -submit_gen <run_name>
    python local/judge.py -submit_trans <run_name> -id_list "40,624"
    python local/judge.py -submit_gen <run_name> --max_cases 30 --max_workers 4
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Optional

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # repo root
from local.common import KEY_TO_LABEL, LABEL_TO_KEY, TESTCASES_DIR, load_json  # noqa: E402
from local.gen_testcases.design_cases import DESIGN_QIDS  # noqa: E402
from local.harness.render import (extract_plain_entry, render_design_driver,  # noqa: E402
                                  render_plain_driver)
from local.harness.runner import (DOCKER_IMAGE, InfrastructureError,  # noqa: E402
                                  run_submission)
from local.harness.typespec import (DesignSig, PlainSig, UnsupportedProblemError,
                                    drop_unrepresentable,
                                    parse_python_snippet)  # noqa: E402

JUDGE_VERSION = "0.1.0"

GEN_FILE_RE = re.compile(r"^(\d+)_([A-Za-z0-9+#]+)(?:_(\d+))?\.txt$")
TRANS_FILE_RE = re.compile(r"^(\d+)_([A-Za-z0-9+#]+)_([A-Za-z0-9+#]+)(?:_(\d+))?\.txt$")


def parse_code_filename(name: str) -> Optional[dict]:
    """Mirror CodeTest6's flat filename contract."""
    m = GEN_FILE_RE.match(name)
    if m and m.group(2) in LABEL_TO_KEY:
        return {"qid": int(m.group(1)), "lang": LABEL_TO_KEY[m.group(2)],
                "cand": int(m.group(3) or 1), "task": "gen"}
    m = TRANS_FILE_RE.match(name)
    if m and m.group(2) in LABEL_TO_KEY and m.group(3) in LABEL_TO_KEY:
        return {"qid": int(m.group(1)), "src": LABEL_TO_KEY[m.group(2)],
                "tgt": LABEL_TO_KEY[m.group(3)], "cand": int(m.group(4) or 1),
                "task": "trans"}
    return None


def load_cases(qid: int) -> Optional[list[dict]]:
    p = TESTCASES_DIR / str(qid) / "cases.json"
    if p.exists():
        return load_json(p)
    return None


def judge_one(code_path: Path, task: str, max_cases: int, backend: str,
              run_timeout_s: int,
              cases_override: Optional[list[dict]] = None) -> dict:
    """Judge one code file; returns the 9-field result dict + meta.

    `cases_override` lets the coverage audit judge the same submission against a
    different case set (e.g. the un-truncated one) through this exact code path,
    so the two verdicts are comparable.
    """
    meta = parse_code_filename(code_path.name)
    assert meta, f"unparseable code filename: {code_path.name}"
    qid = meta["qid"]
    lang = meta["tgt"] if task == "trans" else meta["lang"]
    cases = cases_override if cases_override is not None else load_cases(qid)
    out = {
        "submit_id": 0, "state": "SUCCESS", "ac_status": "Accepted",
        "total_testcases": 0, "total_correct": 0,
        "runtime": "0 ms", "runtime_percentile": 0.0,
        "memory": "0 MB", "memory_percentile": 0.0,
        "_meta": {"qid": qid, "lang": lang, "task": task,
                  "code": str(code_path), "error": ""},
    }
    if cases is None:
        out["state"] = "UNKNOWN"
        out["ac_status"] = "Wrong Answer"
        out["_meta"]["error"] = f"no test corpus for qid {qid}"
        return out
    if cases_override is None:
        cases = cases[:max_cases]  # production truncation; an override is used as-is
    user_code = code_path.read_text(encoding="utf-8", errors="replace")

    from local.common import load_snippet
    try:
        sig = parse_python_snippet(load_snippet(qid, "python3"))
        # Defensive: a corpus value no target language can represent (int32
        # overflow) makes the generated driver fail to compile, and the
        # submission would be blamed with a spurious Compile Error. Drop such
        # cases here so a stale corpus cannot distort the score.
        cases, dropped_oom = drop_unrepresentable(sig, cases)
        out["_meta"]["dropped_unrepresentable"] = len(dropped_oom)
        if not cases:
            out["state"] = "UNKNOWN"
            out["ac_status"] = "Compile Error"
            out["_meta"]["error"] = (
                f"all {len(dropped_oom)} cases unrepresentable in target languages")
            return out
        if qid in DESIGN_QIDS:
            assert isinstance(sig, DesignSig)
            drv = render_design_driver(lang, qid, user_code, cases)
        else:
            assert isinstance(sig, PlainSig)
            entry = extract_plain_entry(lang, load_snippet(qid, lang))
            drv = render_plain_driver(lang, sig, entry, cases, user_code, qid)
    except UnsupportedProblemError as e:
        # The harness cannot build a driver for this problem shape (unsupported
        # signature, or a design problem with no op table). ac_status must stay
        # inside the canonical vocabulary -- clean_results.py raises on anything
        # else -- but `state` marks it so it is not read as "the submission
        # failed to compile", which is what used to happen silently.
        out["state"] = "UNSUPPORTED"
        out["ac_status"] = "Compile Error"
        out["_meta"]["error"] = f"unsupported problem: {e}"
        out["_meta"]["unsupported"] = True
        return out
    except Exception as e:  # noqa: BLE001
        out["ac_status"] = "Compile Error"
        out["_meta"]["error"] = f"driver render failed: {type(e).__name__}: {e}"
        return out

    # Compile/run budget: a corpus holding large-scale cases makes a
    # multi-megabyte driver. Measured on q2270 (30 small + 10 large cases,
    # 4.7 MB driver): python3 hit the 512 MB run cap and Roslyn OOM'd compiling
    # C#. Chunk the corpus so each driver stays within budget -- results merge as
    # "first failing case wins", matching the single-driver semantics.
    from local.gen_testcases.differential import chunk_indices
    groups = chunk_indices(cases)
    if len(groups) > 1:
        res = None
        correct = 0
        for idxs in groups:
            sub = [cases[i] for i in idxs]
            try:
                if qid in DESIGN_QIDS:
                    d = render_design_driver(lang, qid, user_code, sub)
                else:
                    d = render_plain_driver(lang, sig, entry, sub, user_code, qid)
            except Exception as e:  # noqa: BLE001
                out["ac_status"] = "Compile Error"
                out["_meta"]["error"] = f"driver render failed: {type(e).__name__}: {e}"
                return out
            res = run_submission(lang, d, limit=len(sub), backend=backend,
                                 run_timeout_s=run_timeout_s)
            if res.status == "Accepted":
                correct += len(sub)
                continue
            if res.status == "Wrong Answer" and res.failed_case is not None:
                correct += res.failed_case
            break
        out["ac_status"] = res.status
        out["runtime"] = f"{res.runtime_ms:.0f} ms"
        out["memory"] = f"{res.memory_mb:.1f} MB"
        out["total_testcases"] = len(cases)
        out["total_correct"] = correct
        out["_meta"]["error"] = res.log[:500]
        out["_meta"]["chunks"] = len(groups)
        return out

    res = run_submission(lang, drv, limit=len(cases), backend=backend,
                         run_timeout_s=run_timeout_s)
    out["ac_status"] = res.status
    out["runtime"] = f"{res.runtime_ms:.0f} ms"
    out["memory"] = f"{res.memory_mb:.1f} MB"
    if res.status == "Accepted":
        out["total_testcases"] = len(cases)
        out["total_correct"] = len(cases)
    elif res.status == "Wrong Answer" and res.failed_case is not None:
        out["total_testcases"] = len(cases)
        out["total_correct"] = res.failed_case
    else:
        out["total_testcases"] = len(cases)
        out["total_correct"] = 0
    out["_meta"]["error"] = res.log[:500]
    return out


def result_path(base: Path, meta: dict, task: str) -> Path:
    # result filenames use the language keys (cpp/csharp/python3/...), matching
    # CodeTest6's LANGDICT convention consumed by downstream filename regexes.
    if task == "trans":
        name = f"{meta['qid']}_{meta['src']}_{meta['tgt']}_{meta['cand']}.json"
    else:
        name = f"{meta['qid']}_{meta['lang']}_{meta['cand']}.json"
    return base / str(meta["qid"]) / name


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("-submit_gen", default="")
    ap.add_argument("-submit_trans", default="")
    ap.add_argument("-id_list", default="")
    ap.add_argument("--max_cases", type=int, default=30)
    ap.add_argument("--max_workers", type=int, default=4)
    ap.add_argument("--backend", default="docker", choices=["host", "docker"])
    ap.add_argument("--run_timeout_s", type=int, default=20)
    ap.add_argument("--out_dir", default="",
                    help="override the result root (e.g. Submit_Result/Submit_Results_<run>_local)")
    ap.add_argument("--code_root", default="",
                    help="override the code root (absolute or relative to cwd)")
    args = ap.parse_args()

    if args.submit_gen:
        task, name = "gen", args.submit_gen
        code_root = Path("Submit_Gen") / name / "codes"
        result_root = Path("Submit_Result") / f"Submit_Results_{name}"
    elif args.submit_trans:
        task, name = "trans", args.submit_trans
        code_root = Path("Submit_Trans") / name / "codes"
        result_root = Path("Submit_Result") / f"Submit_Results_Trans_{name}"
    else:
        ap.error("one of -submit_gen / -submit_trans is required")
    if args.code_root:
        code_root = Path(args.code_root)
    if args.out_dir:
        result_root = Path(args.out_dir)

    if not code_root.is_dir():
        sys.exit(f"code root not found: {code_root}")

    id_list = [int(x) for x in args.id_list.split(",") if x.strip()]
    code_files = sorted(code_root.glob("*.txt"))
    tasks = []
    for cf in code_files:
        meta = parse_code_filename(cf.name)
        if not meta:
            print(f"skip unparseable filename: {cf.name}")
            continue
        if id_list and meta["qid"] not in id_list:
            continue
        rp = result_path(result_root, meta, task)
        if rp.exists():
            continue  # resume by existence
        tasks.append((cf, rp))

    print(f"judge v{JUDGE_VERSION} | task={task} run={name} backend={args.backend} "
          f"image={DOCKER_IMAGE} | {len(tasks)} pending of {len(code_files)} code files")

    n_done = 0
    n_oom = 0
    n_unsupported = 0

    def work(t):
        cf, rp = t
        out = judge_one(cf, task, args.max_cases, args.backend, args.run_timeout_s)
        meta = out.pop("_meta")
        rp.parent.mkdir(parents=True, exist_ok=True)
        rp.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
        return out["ac_status"], meta

    if args.max_workers > 1 and len(tasks) > 1:
        with ThreadPoolExecutor(max_workers=args.max_workers) as ex:
            for status, meta in ex.map(work, tasks):
                n_done += 1
                n_oom += meta.get("dropped_unrepresentable", 0)
                n_unsupported += 1 if meta.get("unsupported") else 0
                print(f"[{n_done}/{len(tasks)}] {meta['qid']} "
                      f"{KEY_TO_LABEL[meta['lang']]:11s} {status}")
    else:
        for t in tasks:
            status, meta = work(t)
            n_done += 1
            n_oom += meta.get("dropped_unrepresentable", 0)
            n_unsupported += 1 if meta.get("unsupported") else 0
            print(f"[{n_done}/{len(tasks)}] {meta['qid']} "
                  f"{KEY_TO_LABEL[meta['lang']]:11s} {status}")
    if n_oom:
        print(f"warning: dropped {n_oom} corpus case(s) no target language can "
              f"represent; rebuild the corpus with the fixed pipeline")
    if n_unsupported:
        print(f"warning: {n_unsupported} file(s) belong to problems the harness "
              f"cannot judge; their ac_status is 'Compile Error' but state is "
              f"'UNSUPPORTED' -- do not read them as model failures")

    # judge metadata (ignored by all downstream consumers)
    meta_path = result_root / "judge_meta.json"
    corpus_hash = _corpus_hash()
    meta_path.parent.mkdir(parents=True, exist_ok=True)
    meta_path.write_text(json.dumps({
        "judge_version": JUDGE_VERSION,
        "docker_image": DOCKER_IMAGE,
        "task": task,
        "run_name": name,
        "max_cases": args.max_cases,
        "backend": args.backend,
        "corpus_sha256": corpus_hash,
        "finished_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "judged_files": n_done,
        "dropped_unrepresentable_cases": n_oom,
        "unsupported_problem_files": n_unsupported,
    }, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"done: {n_done} results under {result_root}")


def _corpus_hash() -> str:
    h = hashlib.sha256()
    files = sorted(TESTCASES_DIR.rglob("cases.json"))
    for p in files:
        h.update(str(p.relative_to(TESTCASES_DIR)).encode())
        h.update(p.read_bytes())
    return h.hexdigest()[:16] if files else "empty"


if __name__ == "__main__":
    main()
