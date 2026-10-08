# -*- coding: utf-8 -*-
r"""对**所有模型**跑本地判题，供仪表盘展示。

为什么需要
----------
本地判题仪表盘此前只有 3 个模型（qwen3-1.7b/4b/8b），因为那是覆盖度审计
抽样过的 run。但主库里其实有 **15 个模型**的代码（`gen_codes` 表，59.9 万行），
覆盖 100 题 × 8 语言 × 5 次尝试。本脚本把这些代码取出来、跑本地判题、
按仪表盘能读的布局落盘。

流程
----
1. 从主库 `gen_codes` 取代码 -> `codes/<qid>_<Label>_<attempt>.txt`
   （文件名必须符合 judge.parse_code_filename 的约定）
2. 逐个槽位调 judge.judge_one -> `results/<qid>/<qid>_<lang>_<cand>.json`
3. 写 `judge_meta.json`

**可断点续跑**：已有结果文件的槽位直接跳过，所以可以分批跑、随时中断。

用法
----
    python -m local.dashboard.scripts.judge_all_models --list
    python -m local.dashboard.scripts.judge_all_models --models gpt-4o --limit 16
    python -m local.dashboard.scripts.judge_all_models --all --max_workers 2
"""
from __future__ import annotations

import argparse
import json
import sqlite3
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO))

from local.common import KEY_TO_LABEL, LANG_LABELS, load_ft_test_qids  # noqa: E402


# --------------------------------------------------------------------------
# C-007 / C-008 / C-009：版本与配置留痕
# --------------------------------------------------------------------------
# 此前结果文件只有 LeetCode 的 9 个字段，**没有任何版本信息**，而且续跑只看
# `rp.exists()`（C-009）。后果：
#   - 无法判断某个槽位是用哪个 judge 版本、哪份语料、多大超时判出来的（C-007）
#   - 语料/judge 改了以后不加 `--force` 就会复用**过期结果**
# 这三个辅助函数给每条结果附上指纹与配置，供续跑判失效、供事后追溯。
_JUDGE_FP_CACHE: str | None = None


def _judge_fingerprint() -> str:
    """判题器源码的指纹（改一行就会变）。"""
    global _JUDGE_FP_CACHE
    if _JUDGE_FP_CACHE is None:
        import hashlib
        h = hashlib.sha256()
        for rel in ("local/judge.py", "local/harness/render.py",
                    "local/harness/runner.py", "local/harness/validators.py",
                    "local/harness/typespec.py", "local/harness/dataio.py"):
            p = REPO / rel
            h.update(rel.encode())
            if p.exists():
                h.update(p.read_bytes())
        _JUDGE_FP_CACHE = h.hexdigest()[:16]
    return _JUDGE_FP_CACHE


def _corpus_cases(qid: int) -> int | None:
    """该题当前语料的条数（用于判断结果是否对应同一份语料）。"""
    try:
        p = REPO / "local" / "testcases" / str(qid) / "cases.json"
        if not p.exists():
            return None
        return len(json.loads(p.read_text(encoding="utf-8")))
    except Exception:  # noqa: BLE001
        return None


def _corpus_total() -> int:
    try:
        tot = 0
        for q in load_ft_test_qids():
            n = _corpus_cases(q)
            if n:
                tot += n
        return tot
    except Exception:  # noqa: BLE001
        return 0


def _result_is_current(rp, qid: int, args) -> bool:
    """C-009：旧结果是否**仍可复用**。

    不再只看文件存在 —— 还要比对：
      - 判题器指纹（render/runner/validators 等改过就得重判）
      - 该题语料条数（语料改了就得重判）
      - `run_timeout_s` / `max_cases`（判定配置不同就不可比）
    旧格式（无 `_judge_version`）一律视为**过期**，因为无法证明它对应什么版本。
    """
    try:
        d = json.loads(rp.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return False
    if d.get("_judge_version") != _judge_fingerprint():
        return False
    cfg = d.get("_config") or {}
    if cfg.get("max_cases") != args.max_cases:
        return False
    if cfg.get("run_timeout_s") != args.run_timeout_s:
        return False
    cur = _corpus_cases(qid)
    if cur is not None and cfg.get("corpus_cases") not in (None, cur):
        return False
    return True
from local.harness.runner import InfrastructureError, docker_available  # noqa: E402
from local.judge import judge_one, parse_code_filename, result_path  # noqa: E402

ORIG_DB = REPO / "MCIBench-test" / "dashboard" / "packages" / "server" / "data" / "mcibench.db"
OUT_ROOT = REPO / "local" / "results" / "all_models"

# 大模型排前面：先跑信息量大的，仪表盘能更早看出东西。
MODEL_ORDER = [
    "gpt-4o",
    "claude-3-5-haiku-20241022",
    "glm-4",
    "deepseek-v3.2",
    "qwen3-coder-480b-a35b-instruct",
    "qwen3-32b",
    "qwen3-14b",
    "qwen3-8b",
    "qwen3-4b",
    "qwen3-1.7b",
    "qwen3-8b-g-sft",
    "qwen3-4b-g-sft",
    "qwen3-1.7b-g-sft",
    "qwen3-4b-t-sft",
    "qwen3-1.7b-t-sft",
]


def open_db() -> sqlite3.Connection:
    """只读打开主库。用 immutable=1 以免在原目录留下 -wal/-shm 边车文件。"""
    return sqlite3.connect(f"file:{ORIG_DB}?immutable=1", uri=True)


def list_models(attempt: int) -> list[tuple[str, int]]:
    ft = load_ft_test_qids()
    qs = ",".join(str(q) for q in ft)
    labels = ",".join(f"'{l}'" for l in LANG_LABELS)
    conn = open_db()
    try:
        rows = list(conn.execute(
            f"SELECT model_name, COUNT(*) FROM gen_codes "
            f"WHERE qid IN ({qs}) AND language IN ({labels}) AND attempt_num = ? "
            f"GROUP BY model_name", (attempt,)))
    finally:
        conn.close()
    by = dict(rows)
    ordered = [(m, by[m]) for m in MODEL_ORDER if m in by]
    ordered += [(m, n) for m, n in sorted(by.items()) if m not in MODEL_ORDER]
    return ordered


def extract(model: str, attempt: int) -> int:
    """把该模型的代码从主库写到 codes/ 目录，返回写的文件数。"""
    ft = load_ft_test_qids()
    qs = ",".join(str(q) for q in ft)
    labels = ",".join(f"'{l}'" for l in LANG_LABELS)
    code_dir = OUT_ROOT / model / "codes"
    code_dir.mkdir(parents=True, exist_ok=True)
    conn = open_db()
    n = 0
    try:
        # 必须按 model_name 过滤：漏掉它会把**所有模型**的代码都写进同一个目录。
        cur = conn.execute(
            f"SELECT qid, language, code FROM gen_codes "
            f"WHERE qid IN ({qs}) AND language IN ({labels}) "
            f"AND attempt_num = ? AND model_name = ?",
            (attempt, model))
        for qid, label, code in cur:
            if not code:
                continue
            (code_dir / f"{qid}_{label}_{attempt}.txt").write_text(code, encoding="utf-8")
            n += 1
    finally:
        conn.close()
    return n


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--list", action="store_true", help="只列出模型与可判槽位数")
    ap.add_argument("--models", default="", help="逗号分隔；留空需配 --all")
    ap.add_argument("--all", action="store_true")
    ap.add_argument("--attempt", type=int, default=1)
    ap.add_argument("--max_cases", type=int, default=1000, help="用完整语料")
    ap.add_argument("--max_workers", type=int, default=2)
    ap.add_argument("--run_timeout_s", type=int, default=5)
    ap.add_argument("--limit", type=int, default=0, help="每个模型最多判多少槽位（抽样计时用）")
    ap.add_argument("--langs", default="", help="逗号分隔的语言键，只判这些（如 c,cpp）")
    ap.add_argument("--force", action="store_true",
                    help="已有结果也重判（编译器/语料口径变了时必须加）")
    ap.add_argument("--qids", default="",
                    help="只重判这些题（逗号分隔）；语料改动后只需重判受影响的题")
    ap.add_argument("--no_asan", action="store_true")
    args = ap.parse_args()

    avail = list_models(args.attempt)
    if args.list or (not args.all and not args.models):
        print(f"主库里在 FT_test 100 题上的模型（attempt={args.attempt}）：\n")
        print(f"  {'模型':<44} {'代码数':>7}  已判")
        total = 0
        for m, n in avail:
            rd = OUT_ROOT / m / "results"
            done = len(list(rd.rglob("*.json"))) if rd.exists() else 0
            total += n
            flag = "✓" if done >= n else (f"{done}/{n}" if done else "—")
            print(f"  {m:<44} {n:>7}  {flag}")
        print(f"\n  合计 {total} 个槽位待判"
              f"（每模型 {len(load_ft_test_qids())} 题 × {len(LANG_LABELS)} 语言）")
        return

    if args.all:
        models = [m for m, _ in avail]
    else:
        want = [x.strip() for x in args.models.split(",") if x.strip()]
        known = {m for m, _ in avail}
        bad = [m for m in want if m not in known]
        if bad:
            sys.exit(f"这些模型在主库里没有 FT_test 代码: {bad}")
        models = want

    ok, info = docker_available()
    print(f"docker: {ok} {info}")
    if not ok:
        sys.exit(1)

    if args.no_asan:
        import local.judge as J
        J.ASAN_CONFIRM = False
        print("已关闭 C/C++ 的 ASan 确认 pass")

    grand = time.time()
    for mi, model in enumerate(models, 1):
        n_code = extract(model, args.attempt)
        code_dir = OUT_ROOT / model / "codes"
        out_dir = OUT_ROOT / model / "results"
        files = sorted(code_dir.glob("*.txt"))
        if args.qids:
            want_q = {int(x) for x in args.qids.split(",") if x.strip().isdigit()}
            files = [f for f in files
                     if (parse_code_filename(f.name) or {}).get("qid") in want_q]
        if args.langs:
            want = {x.strip() for x in args.langs.split(",") if x.strip()}
            files = [f for f in files if parse_code_filename(f.name)
                     and parse_code_filename(f.name)["lang"] in want]
        if args.limit:
            files = files[:args.limit]
        todo = []
        for f in files:
            meta = parse_code_filename(f.name)
            if not meta:
                continue
            rp = result_path(out_dir, meta, meta["task"])
            # --force：口径变了（如编译器标志）时旧结果全部作废。
            #
            # C-009：不再只按 `rp.exists()` 跳过。旧结果必须**版本仍然有效**
            # （judge 指纹 + 该题语料条数 + 超时/上限配置都一致）才复用；
            # 旧格式没有版本字段，一律视为过期。这样"语料或判题器改了却忘了
            # 加 --force"不会再静默复用过期结果。
            if args.force or not _result_is_current(rp, meta["qid"], args):
                todo.append((f, meta, rp))
        stale_n = len(files) - len(todo)
        print(f"\n[{mi}/{len(models)}] {model}: 代码 {n_code} 个，"
              f"本次待判 {len(todo)} 个（已完成 {stale_n}；"
              f"计入口径：judge 指纹 + 语料条数 + 超时/上限）")
        if not todo:
            continue

        t0 = time.time()
        done = 0
        retried = 0

        def work(t):
            """判一个槽位。Compile Error 会被重试一次——
            实测批量运行里有瞬时 CE（主机内存压力下编译器被 OOM 杀死），
            抽查 6 个重判后全部变成 Accepted。不重试就会写出假结果。"""
            nonlocal retried
            f, meta, rp = t
            out = None
            for attempt in (1, 2):
                out = judge_one(f, meta["task"], args.max_cases, "docker",
                                args.run_timeout_s)
                if out["ac_status"] != "Compile Error" or attempt == 2:
                    break
                retried += 1
                time.sleep(1.0)
            m = out.pop("_meta", None)
            rp.parent.mkdir(parents=True, exist_ok=True)
            # C-008：`_meta` 此前被 **pop 掉后丢弃**（`m = out.pop("_meta")`），
            # 于是 `error` / `chunks` / `chunk_detail` / `chunk_state_reset` /
            # `asan` 全部不进结果文件 —— 交接文档 §五.12 声称"结果里标明
            # chunk_state_reset / 保存各块明细"在 all_models 链路上是**假的**。
            #
            # 现在写进结果文件的一个独立键（不污染 LeetCode 的 9 字段 schema）。
            # 同时记录**判定配置**与**语料/judge 指纹**，这样：
            #   - C-009：续跑可以按版本失效，而不是只看 `rp.exists()`
            #   - C-007：能追溯每个槽位是用哪个版本判出来的
            if m is not None:
                out["_meta"] = m
            out["_judge_version"] = _judge_fingerprint()
            out["_config"] = {"max_cases": args.max_cases,
                              "run_timeout_s": args.run_timeout_s,
                              "attempt": args.attempt,
                              "corpus_cases": _corpus_cases(meta["qid"])}
            rp.write_text(json.dumps(out, ensure_ascii=False, indent=1),
                          encoding="utf-8")
            return out["ac_status"]

        try:
            with ThreadPoolExecutor(max_workers=args.max_workers) as ex:
                futs = {ex.submit(work, t): t for t in todo}
                for fu in as_completed(futs):
                    fu.result()
                    done += 1
                    if done % 25 == 0 or done == len(todo):
                        el = time.time() - t0
                        eta = el / done * (len(todo) - done)
                        print(f"    {done}/{len(todo)}  已用 {el/60:.1f} min  "
                              f"预计还需 {eta/60:.1f} min", flush=True)
        except InfrastructureError as e:
            print(f"    !! 基础设施故障，已判 {done} 个，可重跑续传: {str(e)[:160]}")
            return

        # C-008：**追加**而不是覆盖。此前每次调用都整体覆盖 judge_meta.json，
        # 于是"232.8 分钟全量重判"那次的运行元信息被后续 8 个槽位的 `--force`
        # 覆盖丢失，无法追溯每次运行的超时/上限/语料状态。
        # C-009：记录指纹，续跑时据此判断旧结果是否失效。
        meta_rec = {
            "model": model, "task": "gen", "attempt": args.attempt,
            "max_cases": args.max_cases, "run_timeout_s": args.run_timeout_s,
            "judged": done, "ce_retried": retried, "langs": args.langs or "all",
            "forged": bool(args.force),
            "qids": args.qids or "all",
            "judge_version": _judge_fingerprint(),
            "corpus_total": _corpus_total(),
            "finished_at": datetime.now().isoformat(timespec="seconds"),
        }
        mpath = OUT_ROOT / model / "judge_meta.json"
        hist = []
        if mpath.exists():
            try:
                old = json.loads(mpath.read_text(encoding="utf-8"))
                hist = old if isinstance(old, list) else [old]
            except Exception:  # noqa: BLE001
                hist = []
        hist.append(meta_rec)
        mpath.write_text(json.dumps(hist, ensure_ascii=False, indent=1),
                         encoding="utf-8")
        print(f"  {model} 完成 {done} 个（CE 重试 {retried} 次），"
              f"用时 {(time.time()-t0)/60:.1f} min")

    print(f"\n全部结束，总用时 {(time.time()-grand)/60:.1f} min")
    print(f"结果在 {OUT_ROOT}")


if __name__ == "__main__":
    main()
