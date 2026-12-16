# -*- coding: utf-8 -*-
"""行为相似性矩阵（Code-MUE 口径）。

旧口径只记「这个用例通过没有」，于是：
  * 两个候选都答错、但错法完全不同 → 记 0/0 → 被判成"行为一致"；
  * 编译失败和超时同样记 0 → 也可能互相"撞成"一致。

新口径直接沿用 Lab 里的 Code-MUE 内核（local/lab/metrics.py）：
  每个 probe 收集候选的**输出**，归一化成语义 token（浮点 12 位、按题目
  规格决定列表是否保序、多解题通过校验器的答案折叠成同一个 token），
  两个候选的相似度 = token 完全相同的 probe 比例。
  编译失败 / 超时 / 未分类失败用「隔离 token」，永不制造虚假共识。
  同时给出谱熵 U、平均两两一致率、行为簇数与代表候选。

用法:
    python -m local.tools.behavior_matrix --batch eval10_q40 --qid 40 --max-cases 5
输出:
    local/results/behavior/<batch>__<qid>.json
"""
from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from local.common import KEY_TO_LABEL  # noqa: E402
from local.judge import load_cases  # noqa: E402
from local.lab import metrics as mue  # noqa: E402
from local.lab.behavior import observe  # noqa: E402

OUT = ROOT / "local/results/behavior"
LANG_KEY = {label: key for key, label in KEY_TO_LABEL.items()}


def load_codes(model: str, qid: int, samples: int, batch: str) -> dict[tuple[str, int], str]:
    db = ROOT / "local/results/runs" / batch / "candidates.db"
    if not db.is_file():
        # Old batches have no private database. Only use their own saved output.
        rows = {}
        for k in range(1, samples + 1):
            path = ROOT / "local/results/batches" / f"{batch}.{model}.s{k}.json"
            if path.is_file():
                data = json.loads(path.read_text(encoding="utf-8"))
                if data.get("model") == model:
                    for r in data["results"]:
                        if r["problem_id"] == qid and r.get("code"):
                            rows[r["target_lang"], k] = r["code"]
        return rows
    con = sqlite3.connect(db.resolve().as_uri() + "?mode=ro", uri=True)
    rows = con.execute(
        "SELECT language, attempt_num, code FROM gen_codes "
        "WHERE model_name=? AND qid=? AND attempt_num BETWEEN 1 AND ? ORDER BY language, attempt_num",
        (model, qid, samples)).fetchall()
    con.close()
    return {(lang, attempt): code for lang, attempt, code in rows if code}


def outcome_vector(qid: int, lang_key: str, code: str, probes: list[dict], backend: str,
                   timeout: int) -> list[dict]:
    """逐个 probe 执行并记录 outcome；编译错误只需跑一次。"""
    outs: list[dict] = []
    broken = False
    for probe in probes:
        if broken:
            outs.append({"kind": "compile_error", "status": "Compile Error"})
            continue
        try:
            outcome = observe(qid, lang_key, code, probe, backend=backend, timeout=timeout)
        except Exception as exc:  # noqa: BLE001  基础设施故障要显式记录
            outcome = {"kind": "infrastructure_error",
                       "error": f"{type(exc).__name__}: {exc}"[:200]}
        if outcome.get("kind") == "compile_error":
            broken = True
        outs.append(outcome)
    return outs


def token_rows(outcomes: list[dict]) -> list[str]:
    """把 token 元组转成可读字符串，供前端 tooltip 用。"""
    rows = []
    for i, o in enumerate(outcomes):
        t = mue.token(o, candidate=0, probe=i)
        if t[0] == "value":
            rows.append("value:" + str(t[1])[:120])
        elif t[0] == "exception":
            rows.append("exception:" + str(t[1]))
        else:
            rows.append("isolated")
    return rows


def trans_main(args, work: Path) -> None:
    """翻译批次的行为矩阵：源程序 + 各语言译文放在同一张矩阵里。

    生成批次比较的是"同一 (题, 语言) 的多个采样候选"；翻译批次的槽位天然
    只有一两个候选，但**不同目标语言的译文**正好构成一组可比的候选：
    它们接收相同的 probe 输入，输出应当一致——不一致就说明翻译改变了行为。
    """
    status = json.loads((ROOT / "local/results/batches" / f"{args.batch}.status.json")
                        .read_text(encoding="utf-8"))
    src_label = status["src"]
    src_key = LANG_KEY[src_label]
    model = next(iter(status["models"]))

    probes = (load_cases(args.qid) or [])[: args.max_cases]
    if not probes:
        raise SystemExit(f"q{args.qid} 没有用例")

    # 新布局按模型分目录（codes/<model>/…），旧批次在顶层；两种都要能读
    src_dir = work / "sources" / model if (work / "sources" / model).is_dir() else work / "sources"
    code_dir = work / "codes" / model if (work / "codes" / model).is_dir() else work / "codes"

    cands: list[tuple[str, str, str, str]] = []   # (id, label, lang_key, code)
    for k in range(1, args.samples + 1):
        p = src_dir / f"{args.qid}_{src_label}_{k}.txt"
        if p.exists():
            cands.append((f"src#{k}", f"源({src_label})", src_key, p.read_text(encoding="utf-8")))
    for tgt in status.get("targets", []):
        for k in range(1, args.samples + 1):
            p = code_dir / f"{args.qid}_{src_label}_{tgt}_{k}.txt"
            if p.exists():
                suffix = f"#{k}" if args.samples > 1 else ""
                cands.append((f"{tgt}{suffix}", f"{tgt}{suffix}",
                              LANG_KEY.get(tgt, tgt.lower()), p.read_text(encoding="utf-8")))
    if len(cands) < 2:
        raise SystemExit("翻译候选不足两个，无法计算矩阵")

    print(f"q{args.qid}（翻译）: {len(cands)} 个候选 × {len(probes)} 个 probe", flush=True)
    vectors: dict[str, list[dict]] = {}
    done = 0
    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        futs = {pool.submit(outcome_vector, args.qid, key, code, probes, args.backend, args.timeout): cid
                for cid, _label, key, code in cands}
        for fut in as_completed(futs):
            cid = futs[fut]
            try:
                vectors[cid] = fut.result()
            except Exception as exc:  # noqa: BLE001
                print(f"  失败 {cid}: {exc}", flush=True)
                vectors[cid] = [{"kind": "infrastructure_error", "error": str(exc)[:120]} for _ in probes]
            done += 1
            if done % 10 == 0 or done == len(cands):
                print(f"  进度 {done}/{len(cands)}", flush=True)

    ids = [c[0] for c in cands]
    labels = [c[1] for c in cands]
    analysis = mue.analyze([{"id": cid, "outcomes": vectors[cid]} for cid in ids])
    group = {
        "labels": labels,
        "matrix": analysis.get("matrix"),
        "uncertainty": analysis.get("uncertainty"),
        "reason": analysis.get("reason"),
        "mean_pairwise_agreement": analysis.get("mean_pairwise_agreement"),
        "behavior_groups": analysis.get("behavior_groups"),
        "outcome_counts": analysis.get("outcome_counts"),
        "selected": analysis.get("selected_candidate"),
        "tokens": [token_rows(vectors[cid]) for cid in ids],
    }
    result = {"batch": args.batch, "qid": args.qid, "cases": len(probes),
              "method": mue.METHOD, "task": "trans",
              "models": {model: {f"{src_label}→目标": group}}}
    OUT.mkdir(parents=True, exist_ok=True)
    dest = OUT / f"{args.batch}__{args.qid}.json"
    dest.write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
    print("写入", dest)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--batch", required=True)
    ap.add_argument("--qid", type=int, required=True)
    ap.add_argument("--models", default="")
    ap.add_argument("--langs", default="", help="逗号分隔的语言 key；空=全部")
    ap.add_argument("--samples", type=int, default=5)
    ap.add_argument("--max-cases", type=int, default=12)
    ap.add_argument("--backend", default="docker")
    ap.add_argument("--timeout", type=int, default=20, help="单个 probe 的执行超时秒数")
    ap.add_argument("--workers", type=int, default=6)
    args = ap.parse_args()

    trans_dir = ROOT / "local" / "results" / "trans" / args.batch
    if trans_dir.is_dir():
        trans_main(args, trans_dir)
        return

    if args.models:
        models = [m for m in args.models.split(",") if m]
    else:
        status = ROOT / "local/results/batches" / f"{args.batch}.status.json"
        models = list(json.loads(status.read_text(encoding="utf-8"))["models"].keys())

    cases = (load_cases(args.qid) or [])[: args.max_cases]
    if not cases:
        raise SystemExit(f"q{args.qid} 没有用例")
    probes = cases

    want = {x.strip() for x in (args.langs or "").split(",") if x.strip()}
    tasks = []
    for model in models:
        codes = load_codes(model, args.qid, args.samples, args.batch)
        langs_here = {k[0] for k in codes}
        if want:
            # want 里可能同时给 key（arkts）和 label（ArkTS），统一成 label 再比。
            langs_here &= {KEY_TO_LABEL.get(w, w) for w in want}
        for label in sorted(langs_here):
            key = LANG_KEY.get(label, label.lower())
            for a in sorted(k[1] for k in codes if k[0] == label):
                tasks.append((model, label, key, a, codes[(label, a)]))

    if not tasks:
        raise SystemExit("No batch-local candidates, keeping existing matrix")
    print(f"q{args.qid}: {len(tasks)} 个候选 × {len(probes)} 个 probe", flush=True)
    vectors: dict[tuple[str, str, int], list[dict]] = {}
    done = 0
    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        futs = {
            pool.submit(outcome_vector, args.qid, key, code, probes, args.backend, args.timeout):
                (model, label, a)
            for model, label, key, a, code in tasks
        }
        for fut in as_completed(futs):
            model, label, a = futs[fut]
            try:
                vectors[(model, label, a)] = fut.result()
            except Exception as exc:  # noqa: BLE001
                print(f"  失败 {model} {label} #{a}: {exc}", flush=True)
                vectors[(model, label, a)] = [
                    {"kind": "infrastructure_error", "error": str(exc)[:120]} for _ in probes]
            done += 1
            if done % 20 == 0 or done == len(tasks):
                print(f"  进度 {done}/{len(tasks)}", flush=True)

    result = {"batch": args.batch, "qid": args.qid, "cases": len(probes),
              "method": mue.METHOD, "models": {}}
    for model in models:
        per_lang = {}
        for label in sorted({k[1] for k in vectors if k[0] == model}):
            attempts = sorted(k[2] for k in vectors if k[0] == model and k[1] == label)
            cands = [{"id": str(a), "outcomes": vectors[(model, label, a)]} for a in attempts]
            analysis = mue.analyze(cands)
            per_lang[label] = {
                "labels": [str(a) for a in attempts],
                "matrix": analysis.get("matrix"),
                "uncertainty": analysis.get("uncertainty"),
                "reason": analysis.get("reason"),
                "mean_pairwise_agreement": analysis.get("mean_pairwise_agreement"),
                "behavior_groups": analysis.get("behavior_groups"),
                "outcome_counts": analysis.get("outcome_counts"),
                "selected": analysis.get("selected_candidate"),
                "tokens": [token_rows(c["outcomes"]) for c in cands],
            }
        result["models"][model] = per_lang

    OUT.mkdir(parents=True, exist_ok=True)
    dest = OUT / f"{args.batch}__{args.qid}.json"
    dest.write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
    print("写入", dest)


if __name__ == "__main__":
    main()
