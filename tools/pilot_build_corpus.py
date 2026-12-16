# -*- coding: utf-8 -*-
"""试点第二阶段：给没有语料的题自动建语料（示例种子 + LLM 补充 + 多语言差分校验）。

流程（每题）：
  1. 从 description 抽官方示例（种子）；
  2. 调一次模型，让它按接口模板造 target 个合法输入（JSON）；
  3. 合并去重；
  4. 对每个用例，用 3 种语言的参考解各跑一次（judge_one + cases_override），
     ≥2 种语言 Accepted 才保留（差分投票，避免参考解自身错误污染期望值）；
  5. 保留 ≥min_cases 个用例的题记成功，写入 staging 目录（不覆盖生产语料）。

用法:
    python -m local.tools.pilot_build_corpus --limit 5 --key sk-xxx
"""
from __future__ import annotations

import argparse
import json
import re
import sqlite3
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from local.common import KEY_TO_LABEL, load_snippet  # noqa: E402
from local.gen_testcases.extract_examples import extract_from_prompt  # noqa: E402
from local.judge import judge_one  # noqa: E402
from local.tools.gen_pilot import call  # noqa: E402

DB = ROOT / "MCIBench-test" / "dashboard" / "packages" / "server" / "data" / "mcibench.db"
REF = ROOT / "MCIBench-test" / "solutions" / "reference"
CASES = ROOT / "local" / "testcases"
LANGS = ("python3", "cpp", "java")


def snippet_params(qid: int) -> list[str] | None:
    try:
        s = load_snippet(qid, "python3")
    except Exception:  # noqa: BLE001
        return None
    m = re.search(r"def\s+(\w+)\s*\(([^)]*)\)", s)
    if not m:
        return None
    names = [p.split(":")[0].strip() for p in m.group(2).split(",")]
    return [n for n in names if n and n != "self"]


def ref_file(qid: int, lang_key: str) -> Path | None:
    label = KEY_TO_LABEL[lang_key]
    p = REF / str(qid) / f"{qid}_{label}_ans1.txt"
    if p.exists():
        return p
    for alt in REF.glob(f"{qid}/{qid}_{label}_ans*.txt"):
        return alt
    return None


def llm_inputs(qid: int, title: str, desc: str, params: list[str], n: int,
               key: str, model: str, seeds: list[dict] | None = None) -> list[dict]:
    prompt = (
        "You are helping build a LeetCode-style test corpus.\n"
        f"Problem: {title}\n\n{desc[:4000]}\n\n"
        f"The judge calls a Python function with arguments named: {params}\n"
        f"Produce {n} diverse VALID inputs as JSON: an array of objects, each object maps "
        "argument name to value, exactly these keys. Values must satisfy the problem "
        "constraints (sizes, ranges, ordering, distinctness, validity). "
        "Cover boundary cases (smallest, duplicates, extremes, negative numbers, single element). "
        "Keep every array length <= 200 (no giant literal arrays), so the JSON stays compact. "
        + (("Official examples for format reference (do NOT repeat them, produce NEW ones): "
            + json.dumps((seeds or [])[:3], ensure_ascii=False)) if seeds else "") + " "
        "Output ONLY the JSON array, no prose, no code fences."
    )
    # 思考型模型会把预算花在 reasoning 上，content 为空；8192 足够两者都拿到 JSON。
    text = call(key, model, prompt, max_tokens=16384, temperature=0.7)
    text = text.strip()
    # 模型可能：直接给数组 / 包在 {"inputs": [...]} 里 / 带代码围栏
    data = None
    m = re.search(r"\[.*\]", text, re.S)
    if m:
        try:
            data = json.loads(m.group(0))
        except json.JSONDecodeError:
            data = None
    if data is None:
        try:
            data = json.loads(text)
        except json.JSONDecodeError:
            data = None
    if isinstance(data, dict):
        for v in data.values():
            if isinstance(v, list):
                data = v
                break
    if not isinstance(data, list):
        print("[llm_inputs] unparsed:", repr(text[:200]), flush=True)
        return []
    out = []
    for item in data:
        if isinstance(item, dict):
            # 容忍大小写/多余键：只取我们认识的参数
            norm = {k: item[k] for k in params if k in item}
            if len(norm) == len(params):
                out.append(norm)
    if not out:
        print("[llm_inputs] no item matched params", params, "head=", repr(text[:160]), flush=True)
    return out


def case_expected(qid: int, args: dict, py_ref: Path) -> object | None:
    """先让 Python 参考解跑一遍，拿到该输入的输出（即期望值）。"""
    from local.lab.behavior import observe
    try:
        out = observe(qid, "python3", py_ref.read_text(encoding="utf-8"),
                      {"args": args, "expected": None})
    except Exception:  # noqa: BLE001
        return None
    if out.get("kind") != "value":
        return None
    return out.get("value")


def case_accepted(qid: int, args: dict, refs: dict[str, Path], timeout: int = 5):
    """返回 (agree_count, total_langs, expected)：以 Python 输出为期望，看其它语言是否一致。"""
    py_ref = refs.get("python3")
    if py_ref is None:
        return 0, 0, None
    expected = case_expected(qid, args, py_ref)
    if expected is None:
        return 0, 0, None
    case = {"args": args, "expected": expected}
    agree = 0
    total = 0
    with tempfile.TemporaryDirectory(prefix="pilot_") as td:
        for lang, path in refs.items():
            label = KEY_TO_LABEL[lang]
            tmp = Path(td) / f"{qid}_{label}_1.txt"
            tmp.write_text(path.read_text(encoding="utf-8", errors="replace"), encoding="utf-8")
            total += 1
            try:
                out = judge_one(tmp, "gen", 1, "docker", timeout, cases_override=[case])
            except Exception:  # noqa: BLE001
                continue
            if out.get("ac_status") == "Accepted":
                agree += 1
    return agree, total, expected


def build_one(qid: int, title: str, desc: str, args, refs: dict[str, Path], land_dir: Path | None = None) -> dict:
    params = snippet_params(qid)
    res = {"qid": qid, "title": title, "params": params, "examples": 0, "llm": 0,
           "kept": 0, "cases": [], "status": "ok", "refs": list(refs)}
    if not params:
        res["status"] = "no_snippet"
        return res
    if len(refs) < 2:
        res["status"] = "refs_lt2"
        return res

    seeds = [c["args"] for c in extract_from_prompt(desc) if isinstance(c.get("args"), dict)]
    res["examples"] = len(seeds)
    extra = llm_inputs(qid, title, desc, params, args.target_cases * 2, args.key, args.model, seeds)
    res["llm"] = len(extra)

    merged, seen = [], set()
    for a in seeds + extra:
        if set(a.keys()) != set(params):
            continue
        key = json.dumps(a, sort_keys=True)
        if key in seen:
            continue
        seen.add(key)
        merged.append(a)

    kept = []
    min_agree = min(getattr(args, "min_agree", 2), len(refs))
    for a in merged:
        agree, total, expected = case_accepted(qid, a, refs)
        if agree >= min_agree and expected is not None:
            kept.append({"args": a, "expected": expected})
        if len(kept) >= args.target_cases:
            break

    res["kept"] = len(kept)
    res["cases"] = kept
    if len(kept) < args.min_cases:
        res["status"] = "insufficient_cases"
        return res

    if land_dir is not None:
        target = Path(land_dir) / str(qid)
        target.mkdir(parents=True, exist_ok=True)
        (target / "cases.json").write_text(
            json.dumps(kept, ensure_ascii=False, indent=1), encoding="utf-8")
        res["landed"] = str(target / "cases.json")
    return res


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=5)
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--target-cases", type=int, default=8)
    ap.add_argument("--min-cases", type=int, default=5)
    ap.add_argument("--key", required=True)
    ap.add_argument("--model", default="kimi-k2.5")
    ap.add_argument("--workers", type=int, default=3)
    ap.add_argument("--only", default="", help="逗号分隔 qid，便于先小范围验证")
    ap.add_argument("--out", default="local/results/pilot/corpus_pilot.json")
    ap.add_argument("--land-dir", default="", help="非空则把合格语料直接写入该目录/<qid>/cases.json")
    ap.add_argument("--min-agree", type=int, default=2, help="至少几种语言给出相同结果才收该用例")
    args = ap.parse_args()

    con = sqlite3.connect("file:" + str(DB) + "?mode=ro", uri=True)
    rows = con.execute("select qid, title, description from problems where is_generation_benchmark=1").fetchall()
    con.close()
    have = {p.parent.name for p in CASES.glob("*/cases.json")}  # 目录名才是 qid
    todo = [(q, t, d) for q, t, d in rows if str(q) not in have and d]
    if args.only:
        want = {int(x) for x in args.only.split(",") if x.strip()}
        todo = [x for x in todo if x[0] in want]
    else:
        todo.sort()
        import random
        random.Random(args.seed).shuffle(todo)
        todo = todo[: args.limit]

    results = []
    t0 = time.time()
    def work(item):
        qid, title, desc = item
        refs = {}
        for lang in LANGS:
            p = ref_file(qid, lang)
            if p:
                refs[lang] = p
        return build_one(qid, title or "", desc or "", args, refs,
                         Path(args.land_dir) if args.land_dir else None)

    with ThreadPoolExecutor(max_workers=max(1, args.workers)) as pool:
        futs = {pool.submit(work, it): it[0] for it in todo}
        for i, fut in enumerate(as_completed(futs), 1):
            try:
                r = fut.result()
            except Exception as exc:  # noqa: BLE001
                r = {"qid": futs[fut], "status": f"error: {type(exc).__name__}", "kept": 0}
            results.append(r)
            print(f"[{i}/{len(todo)}] q{r.get('qid')} status={r.get('status')} "
                  f"kept={r.get('kept')} examples={r.get('examples')} llm={r.get('llm')}", flush=True)

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(results, ensure_ascii=False, indent=1), encoding="utf-8")

    ok = [r for r in results if r.get("status") == "ok"]
    print(f"\n完成 {len(results)} 题，可用语料 {len(ok)} 题，用时 {(time.time()-t0)/60:.1f} 分钟")
    print("失败分布:", {k: sum(1 for r in results if r.get("status") == k)
                       for k in {r.get("status") for r in results}})
    print("written", out)


if __name__ == "__main__":
    main()
