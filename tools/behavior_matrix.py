# -*- coding: utf-8 -*-
"""同一模型、同一题目的多个候选之间的行为相似性矩阵。

判题结果只存"通过多少用例"，不存"通过的是哪几个"，所以这里按需重跑：
对每个候选，用 cases_override 逐个用例单独跑，得到 0/1 行为向量；
再按向量一致率算候选两两相似度。

用法:
    python -m local.tools.behavior_matrix --batch pass5_100x8 --qid 40 --max-cases 12
输出:
    local/results/behavior/<batch>__<qid>.json
"""
from __future__ import annotations

import argparse
import json
import sqlite3
import tempfile
from pathlib import Path

ROOT = Path("D:/MCIBench-main")
DB = ROOT / "MCIBench-test/dashboard/packages/server/data/mcibench.db"
OUT = ROOT / "local/results/behavior"


def load_codes(model: str, qid: int, samples: int) -> dict[tuple[str, int], str]:
    con = sqlite3.connect("file:" + str(DB) + "?mode=ro", uri=True)
    rows = con.execute(
        "SELECT language, attempt_num, code FROM gen_codes "
        "WHERE model_name=? AND qid=? AND attempt_num BETWEEN 1 AND ? ORDER BY language, attempt_num",
        (model, qid, samples)).fetchall()
    con.close()
    return {(lang, attempt): code for lang, attempt, code in rows if code}


def behavior_vector(code: str, label: str, qid: int, cases: list[dict], backend: str,
                    run_timeout_s: int = 20) -> list[int]:
    """逐用例执行，返回 0/1 向量（1=该用例通过）。"""
    import local.judge as J

    vec: list[int] = []
    with tempfile.TemporaryDirectory(prefix="bm_") as td:
        p = Path(td) / f"{qid}_{label}_1.txt"
        p.write_text(code, encoding="utf-8")
        for case in cases:
            r = J.judge_one(p, "gen", 1, backend, run_timeout_s=run_timeout_s,
                            cases_override=[case])
            vec.append(1 if (r or {}).get("ac_status") == "Accepted" else 0)
    return vec


def similarity(vecs: list[list[int]]) -> list[list[float]]:
    n = len(vecs)
    m = [[0.0] * n for _ in range(n)]
    for i in range(n):
        for j in range(n):
            if i == j:
                m[i][j] = 1.0
                continue
            a, b = vecs[i], vecs[j]
            k = min(len(a), len(b))
            m[i][j] = round(sum(1 for x in range(k) if a[x] == b[x]) / k, 4) if k else 0.0
    return m


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--batch", required=True)
    ap.add_argument("--qid", type=int, required=True)
    ap.add_argument("--models", default="")
    ap.add_argument("--samples", type=int, default=5)
    ap.add_argument("--max-cases", type=int, default=12)
    ap.add_argument("--backend", default="docker")
    ap.add_argument("--workers", type=int, default=6, help="并发重跑数（每次是一个容器）")
    args = ap.parse_args()

    import local.judge as J
    from local.common import KEY_TO_LABEL

    if args.models:
        models = [m for m in args.models.split(",") if m]
    else:
        status = ROOT / "local/results/batches" / f"{args.batch}.status.json"
        models = list(json.loads(status.read_text(encoding="utf-8"))["models"].keys())

    cases = (J.load_cases(args.qid) or [])[: args.max_cases]
    if not cases:
        raise SystemExit(f"q{args.qid} 没有用例")

    # 每个 (模型, 语言, 候选) 是一次独立的重跑；串行 1000+ 次太慢，这里并发。
    tasks = []
    for model in models:
        codes = load_codes(model, args.qid, args.samples)
        for lang in sorted({k[0] for k in codes}):
            label = KEY_TO_LABEL.get(lang, lang)
            for a in sorted(k[1] for k in codes if k[0] == lang):
                tasks.append((model, lang, label, a, codes[(lang, a)]))

    from concurrent.futures import ThreadPoolExecutor, as_completed
    vectors: dict[tuple[str, str, int], list[int]] = {}
    done = 0
    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        futs = {
            pool.submit(behavior_vector, code, label, args.qid, cases, args.backend): (model, lang, a)
            for model, lang, label, a, code in tasks
        }
        for fut in as_completed(futs):
            model, lang, a = futs[fut]
            try:
                vectors[(model, lang, a)] = fut.result()
            except Exception as exc:  # noqa: BLE001
                print(f"  失败 {model} {lang} #{a}: {exc}", flush=True)
                vectors[(model, lang, a)] = [0] * len(cases)
            done += 1
            if done % 20 == 0 or done == len(tasks):
                print(f"  进度 {done}/{len(tasks)}", flush=True)

    result = {"batch": args.batch, "qid": args.qid, "cases": len(cases), "models": {}}
    for model in models:
        per_lang = {}
        for lang in sorted({k[1] for k in vectors if k[0] == model}):
            attempts = sorted(k[2] for k in vectors if k[0] == model and k[1] == lang)
            vecs = [vectors[(model, lang, a)] for a in attempts]
            label = KEY_TO_LABEL.get(lang, lang)
            per_lang[lang] = {
                "labels": [f"{label}#{a}" for a in attempts],
                "vectors": vecs,
                "matrix": similarity(vecs),
            }
        result["models"][model] = per_lang

    OUT.mkdir(parents=True, exist_ok=True)
    dest = OUT / f"{args.batch}__{args.qid}.json"
    dest.write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
    print("写入", dest)


if __name__ == "__main__":
    main()
