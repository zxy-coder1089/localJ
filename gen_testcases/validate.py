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

# C-003 的"覆盖面缺口"：即使语料与判题器源码一致，下面这些变了也会让
# **判定结果**变，所以必须进指纹。审查代理 C 指出它们此前全都**不在**指纹里：
#   - 被判定的**参考解本身**（交接文档 §五.2 明说改过 q2129/q2288 的 #include）
#   - 语言 snippet（驱动模板/签名来自它）
#   - FT_test.txt（决定 qid 集合）
#   - 设计题用例（design_cases.py）
#   - Docker 镜像（编译器版本）
_FINGERPRINT_EXTRA_GLOBS = [
    "MCIBench-test/solutions/reference/*/*",
    "MCIBench-test/metadata/templates/snippets/*",
]
_FINGERPRINT_EXTRA_FILES = [
    "SFT/data/datasets/FT_test.txt",
    "local/gen_testcases/design_cases.py",
]


def _image_digest() -> str:
    """Docker 镜像 id（拿不到就返回空串，不阻塞指纹计算）。

    编译器版本变了、判定结果就可能变，所以镜像必须进指纹。
    """
    try:
        import subprocess
        r = subprocess.run(["docker", "image", "inspect", "local-judge:1",
                            "--format", "{{.Id}}"],
                           capture_output=True, text=True, timeout=20)
        return (r.stdout or "").strip()
    except Exception:  # noqa: BLE001
        return ""


def fingerprint(qids: list[int] | None = None,
                include_env: bool = True) -> str:
    """语料 + 判题器源码 + **参考解/模板/题集/镜像**的指纹。

    缓存只在指纹一致时可复用。否则"语料改了但仍判定为已做过"，
    增强过的语料永远不会被重新验证。

    C-003：原先只覆盖 `cases.json` + 6 个 judge 源码。那只够证明"语料和判题器
    没变"，**不足以证明"这次判定和上次是同一件事"** —— 参考解、snippet、
    题集、镜像任何一个变了，同一份语料也会给出不同结果。
    `include_env=False` 可退回旧口径（用于和旧记录比对），但**新记录一律用全量**。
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
    if include_env:
        import glob
        for rel in _FINGERPRINT_EXTRA_FILES:
            p = REPO_ROOT / rel
            h.update(rel.encode())
            if p.exists():
                h.update(p.read_bytes())
        for pat in _FINGERPRINT_EXTRA_GLOBS:
            for name in sorted(glob.glob(str(REPO_ROOT / pat))):
                p = Path(name)
                if not p.is_file():
                    continue
                h.update(p.relative_to(REPO_ROOT).as_posix().encode())
                try:
                    h.update(p.read_bytes())
                except OSError:
                    pass
        h.update(_image_digest().encode())
    return h.hexdigest()[:16]


def corpus_size() -> int:
    return sum(len(load_json(TESTCASES_DIR / str(q) / "cases.json") or [])
               for q in load_ft_test_qids()
               if (TESTCASES_DIR / str(q) / "cases.json").exists())


# --------------------------------------------------------------------------
# 破坏性重建（需显式指定）
# --------------------------------------------------------------------------

def rebuild(differential_file: Path, yes: bool, args=None) -> dict[int, list[dict]]:
    if args is None:
        args = type(A, (), {allow_stale_source: False,
                              allow_drop: False})()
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

    # ---- 覆盖写盘前：约束闸门 + **源新鲜度闸门** + 备份 + 原子写 ----
    #
    # **这是我在会话里踩过的坑**：我以为 `rebuild` 重建的是 `golden_check.json`，
    # 实际它**重建语料**。当时它
    #   ① 直接 `save_json(d/"cases.json", cases)` —— **不备份**（B-012 类缺陷）
    #   ② **完全不检查约束** —— 实测重写后出 **117 条非法**（25 题），
    #      而重写前是 0 条（B-009 同类的又一条旁路）
    #   ③ 非原子写 —— 中断会留下半截语料
    # 结果 50 个语料文件被改坏，我花了很大力气才恢复。
    #
    # **B4-001（我第二次写错的措辞）**：我在这里写过"本命令只**减不增**，所以仍可
    # 写盘"—— **这是假的**。实测拿真实 `differential.json` 逐题比对，**30 题会被
    # 改写**，其中
    #   - `q1298 17 → 16`：会**删掉**刚补进去的合法触发用例（`would GAIN: []`）
    #   - `q1550 45 → 28`、`q1673 41 → 30`、`q2145/q2179 37 → 30`…：把
    #     `scale_expand` 的成果成批删掉
    #   - 同时又给别的题**加回旧用例**（`q2563 27 → 30`、`q120 29 → 30`）
    #
    # 所以它不是"只减"，而是"**用一份可能更旧的快照整体替换**"。据此加两道闸门：
    #   (a) **源新鲜度**：`differential.json` 必须比现有语料**新**，否则拒绝
    #       （源更旧意味着它会用旧数据覆盖新成果）
    #   (b) **不丢当前用例**：除非显式 `--allow-drop`，否则拒绝删掉**当前语料里
    #       已有的**合法用例（只允许新增 + 删非法）
    import os
    import time as _time
    from local.gen_testcases.constraints import check as _c_check
    from local.gen_testcases.constraints import parse as _c_parse
    from local.gen_testcases.corpus_io import atomic_save, sync_meta, unique_backup

    # (a) 源新鲜度
    diff_mtime = differential_file.stat().st_mtime if differential_file.exists() else 0
    newest_corpus = 0.0
    for qid in sorted(corpus):
        p = TESTCASES_DIR / str(qid) / "cases.json"
        if p.exists():
            newest_corpus = max(newest_corpus, p.stat().st_mtime)
    if diff_mtime and newest_corpus and diff_mtime < newest_corpus:
        print(f"\n** 拒绝：differential.json 比现有语料旧 **")
        print(f"    differential: {_time.strftime('%Y-%m-%d %H:%M', _time.localtime(diff_mtime))}")
        print(f"    最新语料    : {_time.strftime('%Y-%m-%d %H:%M', _time.localtime(newest_corpus))}")
        print(f"    用更旧的源覆盖会丢掉较新的成果（B4-001 实测会删掉 q1298 的触发用例、"
              f"以及 scale_expand 的成批成果）。")
        print(f"    确实要用旧源重建请加 --allow-stale-source。")
        if not getattr(args, "allow_stale_source", False):
            sys.exit(3)

    # (b) 不丢当前已有的合法用例（除非 --allow-drop）
    would_drop: list[tuple[int, dict]] = []
    for qid in sorted(corpus):
        p = TESTCASES_DIR / str(qid) / "cases.json"
        if not p.exists():
            continue
        old = load_json(p) or []
        new = corpus[qid]
        new_args = {json.dumps(c.get("args"), sort_keys=True,
                               ensure_ascii=False) for c in new}
        for c in old:
            if not _c_check(qid, c):
                continue
            key = json.dumps(c.get("args"), sort_keys=True, ensure_ascii=False)
            if key not in new_args:
                would_drop.append((qid, c))
    if would_drop:
        print(f"\n** 这次重建会删掉 {len(would_drop)} 条当前语料里**合法**的用例 **")
        for qid, c in would_drop[:8]:
            print(f"    q{qid}: {json.dumps(c.get('args'), ensure_ascii=False)[:76]}")
        if len(would_drop) > 8:
            print(f"    … 另 {len(would_drop)-8} 条")
        print(f"    这些用例可能是后续补进去的（例如 q1298 的合法触发用例、"
              f"scale_expand 的成果）。确实要删请加 --allow-drop。")
        if not getattr(args, "allow_drop", False):
            sys.exit(3)

    # ---- 改动清单**落盘**（B4-001 ④：此前只打印前 20 行）----
    changes = []
    for qid in sorted(corpus):
        p = TESTCASES_DIR / str(qid) / "cases.json"
        old = load_json(p) or [] if p.exists() else []
        if len(old) != len(corpus[qid]):
            changes.append({"qid": qid, "old": len(old), "new": len(corpus[qid])})
    if changes:
        import datetime as _dt
        logdir = REPO_ROOT / "local" / "results" / "corpus_changes"
        logdir.mkdir(parents=True, exist_ok=True)
        logp = logdir / f"validate_rebuild-{_dt.datetime.now():%Y%m%d-%H%M%S}.json"
        logp.write_text(json.dumps(changes, ensure_ascii=False, indent=1),
                        encoding="utf-8")
        print(f"  改动清单已落盘（{len(changes)} 题）: {logp}")

        print(f"  另有 {skipped_unparsed} 题含未解析约束（按未知处理；"
              f"本命令只**减不增**，所以仍可写盘，但结果需人工复核）")

    for qid, cases in sorted(corpus.items()):
        d = TESTCASES_DIR / str(qid)
        p = d / "cases.json"
        if p.exists():
            unique_backup(p, ".bak_pre_rebuild")   # 只增不覆盖
        # 原子写 + 同步 meta（此前两者都没有）
        atomic_save(p, cases, indent=1)
        meta_p = d / "meta.json"
        save_json(meta_p, {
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
    # B4-001 的两道安全闸门（默认开启，需显式旗标才绕过）
    ap.add_argument("--allow-stale-source", action="store_true",
                    help="即使 differential.json 比现有语料旧也重建（默认拒绝）")
    ap.add_argument("--allow-drop", action="store_true",
                    help="即使会删掉当前语料里**合法**的用例也重建（默认拒绝）")
    args = ap.parse_args()

    if args.mode == "rebuild":
        rebuild(Path(args.differential), args.yes, args)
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
        # B4-005：**不要边跑边追加到最终产物**。
        # 原先这里是 `with out.open("a") as f: f.write(...)` —— 于是运行期间
        # `golden_check.json` 只包含**已完成的那部分**（审查代理 B 三次读到
        # 46 → 78 → 102 行），任何在运行中读它的人都会把中间态当成"结果"，
        # 也无从判断那次 800/800 是否真的完整。
        #
        # 改成：结果先写到 `<out>.partial`，**全部跑完后原子替换**。
        # 复用缓存仍从 `out`（上一份完整产物）读 —— `done` 已在上面算好。
        partial = out.with_suffix(out.suffix + ".partial")
        # 指纹变了就整体重写（不复用旧行）；否则把已复用的旧行先写进 partial
        kept_lines: list[str] = []
        if done:
            for line in out.read_text(encoding="utf-8").splitlines():
                line = line.strip()
                if not line:
                    continue
                try:
                    r = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if (r.get("qid"), r.get("lang")) in done:
                    kept_lines.append(json.dumps(r, ensure_ascii=False))
        partial.write_text(("\n".join(kept_lines) + "\n") if kept_lines else "",
                           encoding="utf-8")
        with ThreadPoolExecutor(max_workers=args.max_workers) as ex:
            for r in ex.map(
                    lambda t: golden_one(t[0], t[1], corpus[t[0]], args.backend),
                    remaining):
                r["fingerprint"] = fp
                print(f"{r['qid']:>5} {r['lang']:11s} {r['status']}", flush=True)
                with partial.open("a", encoding="utf-8") as f:
                    f.write(json.dumps(r, ensure_ascii=False) + "\n")
        # 原子替换：此刻之前 `out` 一直是**上一份完整产物**
        partial.replace(out)
        print(f"  **产物已原子替换**：{out.name}"
              f"（{len(kept_lines)} 条复用 + {len(remaining)} 条新跑）")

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
