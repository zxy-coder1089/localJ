# -*- coding: utf-8 -*-
r"""语料自检：**只读**。默认不对语料做任何改动。

为什么要拆成两个命令
--------------------
原来这个模块只有一条路径：从 `local/results/differential.json` 重建全部
`cases.json`，重建完顺手做自检。它把**破坏性重建**和**只读回归**混在一起，
而 `differential.json` 是**旧的**——实测直接跑会把 46 道题的语料覆盖掉
（q2140 从 30 条变 6 条、q1550 从 30 条变 45 条……），先用例增强出来的东西
全部丢失。而且没有任何提示。

现在：
    python -m local.gen_testcases.validate            # 只读自检（默认）
    python -m local.gen_testcases.validate rebuild --yes   # 显式重建

缓存也要有版本
--------------
原来自检结果按 (qid, lang) 判断"做过就跳过"，语料改了也照样复用旧结论
——于是**永远不会重新验证增强后的语料**。现在每条结果都带**指纹**
（语料内容 + 判题器源码 + 关键参数），只有指纹一致才复用。
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from local.common import (LANGS, REPO_ROOT, TESTCASES_DIR,  # noqa: E402
                          load_ft_test_qids, load_json, load_reference,
                          load_snippet, save_json)
from local.gen_testcases.design_cases import DESIGN_QIDS  # noqa: E402
from local.harness.render import (extract_plain_entry,  # noqa: E402
                                  render_design_driver, render_plain_driver)
from local.harness.runner import run_submission  # noqa: E402
from local.harness.typespec import DesignSig, PlainSig, parse_python_snippet  # noqa: E402

DEFAULT_OUT = REPO_ROOT / "local" / "results" / "golden_check.json"

# 参与指纹的判题器源码。改任何一个，缓存都不该复用。
_JUDGE_FILES = [
    "local/judge.py",
    "local/harness/render.py",
    "local/harness/runner.py",
    "local/harness/validators.py",
    "local/harness/typespec.py",
    "local/harness/dataio.py",
]


def fingerprint(qids: list[int] | None = None) -> str:
    """语料 + 判题器源码的指纹。

    缓存只在指纹一致时可复用。否则"语料改了但仍判定为已做过"，
    增强过的语料永远不会被重新验证。
    """
    h = hashlib.sha256()
    qids = qids if qids is not None else load_ft_test_qids()
    for q in sorted(qids):
        p = TESTCASES_DIR / str(q) / "cases.json"
        h.update(f"{q}:".encode())
        if p.exists():
            h.update(p.read_bytes())
    for rel in _JUDGE_FILES:
        p = REPO_ROOT / rel
        h.update(rel.encode())
        if p.exists():
            h.update(p.read_bytes())
    return h.hexdigest()[:16]


def corpus_size() -> int:
    return sum(len(load_json(TESTCASES_DIR / str(q) / "cases.json") or [])
               for q in load_ft_test_qids()
               if (TESTCASES_DIR / str(q) / "cases.json").exists())


# --------------------------------------------------------------------------
# 破坏性重建（需显式指定）
# --------------------------------------------------------------------------

def rebuild(differential_file: Path, yes: bool) -> dict[int, list[dict]]:
    results = load_json(differential_file)
    corpus: dict[int, list[dict]] = {}
    for r in results:
        if not r.get("ok") or not r.get("cases"):
            print(f"qid {r['qid']}: skipped ({r.get('reason', 'no cases')})")
            continue
        corpus[int(r["qid"])] = r["cases"]

    # 先算清楚会改什么，让"要不要覆盖"是个有依据的决定
    changes = []
    for qid, cases in sorted(corpus.items()):
        p = TESTCASES_DIR / str(qid) / "cases.json"
        old = len(load_json(p) or []) if p.exists() else 0
        if old != len(cases):
            changes.append((qid, old, len(cases)))
    if changes:
        print(f"\n** {len(changes)} 道题的语料会被改写 **")
        for qid, old, new in changes[:20]:
            print(f"    q{qid:<6} {old:>3} -> {new:>3}  ({new-old:+d})")
        if len(changes) > 20:
            print(f"    … 另 {len(changes)-20} 道")
    if not yes:
        print("\n这是破坏性操作（会覆盖 cases.json）。确认请加 --yes。")
        print("只想验证当前语料：直接跑不加参数（只读）。")
        sys.exit(2)

    for qid, cases in sorted(corpus.items()):
        d = TESTCASES_DIR / str(qid)
        save_json(d / "cases.json", cases, indent=1)
        save_json(d / "meta.json", {
            "source": "LeetCodeDataset" if qid not in DESIGN_QIDS and
                       (Path(f"local/testcases/_seed/lcd_{qid}.json").exists())
                       else "official-examples",
            "n_cases": len(cases),
        }, indent=1)
        print(f"qid {qid}: {len(cases)} final cases -> {d}")
    return corpus


# --------------------------------------------------------------------------
# 只读自检
# --------------------------------------------------------------------------

def load_corpus() -> dict[int, list[dict]]:
    """读**磁盘上当前的**语料——不重建。"""
    out: dict[int, list[dict]] = {}
    for q in load_ft_test_qids():
        p = TESTCASES_DIR / str(q) / "cases.json"
        if p.exists():
            cs = load_json(p) or []
            if cs:
                out[q] = cs
    return out


def _run_reference(qid: int, lang: str, cases: list[dict], backend: str):
    if qid in DESIGN_QIDS:
        drv = render_design_driver(lang, qid, load_reference(qid, lang), cases)
    else:
        sig = parse_python_snippet(load_snippet(qid, "python3"))
        assert isinstance(sig, PlainSig)
        entry = extract_plain_entry(lang, load_snippet(qid, lang))
        drv = render_plain_driver(lang, sig, entry, cases,
                                  load_reference(qid, lang), qid)
    return run_submission(lang, drv, limit=len(cases), backend=backend,
                          run_timeout_s=30)


def golden_one(qid: int, lang: str, cases: list[dict], backend: str) -> dict:
    """一个 (题, 语言) 的自检。

    `status`      参考解对**该语言投过票的**用例（原语义）
    `status_full` 参考解对**全部**用例。旧检查只有前者，于是结构性地看不见
                  "从未投票的语言"——那种语言根本不会被执行，一个只有
                  Python/JavaScript 能表达的用例会表现为无害的 NO_VOTE 而不是失败。
    """
    out = {"qid": qid, "lang": lang, "status": "NO_VOTE", "error": "",
           "n_cases": len(cases), "n_voted": 0,
           "status_full": "", "error_full": "", "failed_case_full": None}
    voted_cases = [c for c in cases if lang in c.get("votes", ["python3"])]
    out["n_voted"] = len(voted_cases)

    if cases:
        try:
            res = _run_reference(qid, lang, cases, backend)
            out["status_full"] = res.status
            out["failed_case_full"] = res.failed_case
            if res.status != "Accepted":
                out["error_full"] = res.log[:400]
        except Exception as e:  # noqa: BLE001
            out["status_full"] = "RENDER_ERROR"
            out["error_full"] = f"{type(e).__name__}: {e}"

    if not voted_cases:
        out["error"] = out["error_full"] or "no case carries this language's vote"
        return out
    try:
        res = _run_reference(qid, lang, voted_cases, backend)
        out["status"] = res.status
        out["error"] = res.log[:400] if res.status != "Accepted" else ""
    except Exception as e:  # noqa: BLE001
        out["status"] = "RENDER_ERROR"
        out["error"] = f"{type(e).__name__}: {e}"
    return out


def main() -> None:
    ap = argparse.ArgumentParser(
        description="语料自检（默认只读；重建需显式 rebuild --yes）")
    ap.add_argument("mode", nargs="?", default="check",
                    choices=["check", "rebuild"])
    ap.add_argument("--differential", default="local/results/differential.json")
    ap.add_argument("--max_workers", type=int, default=4)
    ap.add_argument("--backend", default="docker")
    ap.add_argument("--out", default=str(DEFAULT_OUT))
    ap.add_argument("--yes", action="store_true", help="rebuild 时确认覆盖")
    ap.add_argument("--no_reuse", action="store_true",
                    help="忽略缓存，全部重跑")
    args = ap.parse_args()

    if args.mode == "rebuild":
        rebuild(Path(args.differential), args.yes)
        print("\n重建完成。**请接着跑只读自检**确认没退化：")
        print("    python -m local.gen_testcases.validate")
        return

    corpus = load_corpus()
    fp = fingerprint(list(corpus))
    total = sum(len(v) for v in corpus.values())
    print(f"只读自检：{len(corpus)} 题 / {total} 条用例   指纹 {fp}")

    tasks = [(q, lang) for q in sorted(corpus) for lang in LANGS]
    out = Path(args.out)

    # 缓存按**指纹**复用：语料或判题器一变，旧的"Accepted"就作废。
    done: set[tuple[int, str]] = set()
    stale = 0
    if out.exists() and not args.no_reuse:
        for line in out.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                r = json.loads(line)
            except json.JSONDecodeError:
                continue
            if r.get("fingerprint") == fp:
                done.add((r["qid"], r["lang"]))
            else:
                stale += 1
    if stale:
        print(f"  {stale} 条旧结果因指纹不符作废，将重跑")
    remaining = [t for t in tasks if t not in done]
    print(f"  已完成 {len(done)}，待跑 {len(remaining)}")
    if remaining:
        out.parent.mkdir(parents=True, exist_ok=True)
        # 指纹变了就整体重写，避免新旧混在一起
        if stale and not done:
            out.write_text("", encoding="utf-8")
        with ThreadPoolExecutor(max_workers=args.max_workers) as ex:
            for r in ex.map(
                    lambda t: golden_one(t[0], t[1], corpus[t[0]], args.backend),
                    remaining):
                r["fingerprint"] = fp
                print(f"{r['qid']:>5} {r['lang']:11s} {r['status']}", flush=True)
                with out.open("a", encoding="utf-8") as f:
                    f.write(json.dumps(r, ensure_ascii=False) + "\n")

    results = []
    for line in out.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line:
            try:
                results.append(json.loads(line))
            except json.JSONDecodeError:
                pass
    results = [r for r in results if r.get("fingerprint") == fp]
    bad = [r for r in results if r["status"] != "Accepted"]
    bad_full = [r for r in results
                if r.get("status_full") not in ("", "Accepted")]
    print(f"\n自检（仅投票用例）: {len(results) - len(bad)}/{len(results)} accepted")
    for r in bad:
        print(f"  VOTED-{r['status']:<12} {r['qid']} {r['lang']:11s} "
              f"{r['error'][:110]}")
    print(f"自检（**全语料**）: {len(results) - len(bad_full)}/{len(results)} "
          f"accepted")
    for r in bad_full:
        print(f"  FULL-{r.get('status_full',''):<13} {r['qid']} {r['lang']:11s} "
              f"case={r.get('failed_case_full')} {r.get('error_full','')[:110]}")
    if bad_full:
        print("\n全语料失败说明**语料**可疑，不是模型：一个合法用例必须能被"
              "每一个能表达它的参考解通过。")
    sys.exit(1 if bad_full else 0)


if __name__ == "__main__":
    main()
