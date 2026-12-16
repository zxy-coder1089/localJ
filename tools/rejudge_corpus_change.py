# -*- coding: utf-8 -*-
"""语料改动后的重判闭环：改 qid → 重判该 qid 全模型 → 重新导入 → 报告 KPI 变化。

为什么需要它：语料一变，旧结果的身份就失配（stale），仪表盘的可比槽位会缩水。
必须把受影响的题在所有模型上重判一遍，再导入，KPI 才是干净的。

用法：
    python -m local.tools.rejudge_corpus_change --qids 2434,2302
    python -m local.tools.rejudge_corpus_change --auto      # 找语料比上次导入更新的题
"""
from __future__ import annotations

import argparse
import json
import sqlite3
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DB = ROOT / "local/dashboard/packages/server/data/local.db"
STAMP = ROOT / "local/results/corpus_changes/.last_rejudge"


def kpi() -> dict:
    if not DB.exists():
        return {}
    con = sqlite3.connect(f"file:{DB}?mode=ro&immutable=1", uri=True)
    rows = dict(con.execute("SELECT klass, COUNT(*) FROM slots WHERE identity_status='current' GROUP BY klass"))
    comparable = sum(v for k, v in rows.items() if k in ("agrees", "same_neg", "false_ac", "false_wa"))
    con.close()
    return {"klass": rows, "comparable": comparable}


def changed_qids() -> list[int]:
    since = STAMP.stat().st_mtime if STAMP.exists() else 0
    out = []
    for p in (ROOT / "local/testcases").glob("*/cases.json"):
        if p.stat().st_mtime > since:
            try:
                out.append(int(p.parent.name))
            except ValueError:
                pass
    return sorted(out)


def run(cmd: list[str]) -> int:
    print("$", " ".join(cmd[-6:]))
    return subprocess.call(cmd)


def counted_models() -> list[str]:
    """仪表盘计入的模型：所有本地模型目录减去排除名单。

    排除的 3 个模型（deepseek-v3.2 / qwen3-4b-g-sft / qwen3-32b）在导入时就被丢弃，
    重判它们纯属浪费——一题 11 个模型重判约 9 分钟，只跑 8 个能省 27%。
    """
    try:
        from local.dashboard.scripts.import_local_results import EXCLUDED_MODELS
    except Exception:                                        # noqa: BLE001
        return []
    root = ROOT / "local/results/all_models"
    if not root.exists():
        return []
    return sorted(p.name for p in root.iterdir() if p.is_dir() and p.name not in EXCLUDED_MODELS)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--qids", default="")
    ap.add_argument("--auto", action="store_true")
    ap.add_argument("--skip-rejudge", action="store_true")
    ap.add_argument("--models", default="", help="逗号分隔；留空自动用计入仪表盘的模型")
    args = ap.parse_args()

    qids = [int(x) for x in args.qids.split(",") if x.strip()] if args.qids else []
    if args.auto and not qids:
        qids = changed_qids()
    if not qids:
        print("没有需要重判的题（可加 --qids 指定）")
        return

    # 前置检查：准入不是 verified 的题，判题会抛 IdentityUnavailable 并中断整轮，
    # 必须先重发（republish_corpus）再来，否则会「只判了第一个模型就退出」。
    bad = []
    for qid in qids:
        meta_path = ROOT / f"local/testcases/{qid}/meta.json"
        if not meta_path.exists():
            bad.append(f"q{qid}: 无语料")
            continue
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
        status = ((meta.get("publications") or [{}])[-1]).get("status")
        if status != "verified":
            bad.append(f"q{qid}: 准入={status}")
    if bad:
        print("拒绝重判，先修准入：")
        for b in bad:
            print("  ", b)
        print("  修复：python -m local.tools.republish_corpus --qids ... --reuse-admission")
        sys.exit(2)

    before = kpi()
    print(f"目标题：{qids}")
    print(f"重判前：{json.dumps(before, ensure_ascii=False)}")

    if not args.skip_rejudge:
        models = args.models or counted_models()
        head = ["--models", ",".join(models)] if models else ["--all"]
        if models:
            print(f"只重判计入仪表盘的 {len(models)} 个模型：{', '.join(models)}")
        rc = run([sys.executable, "-u", "-B", "-X", "utf8", "-m",
                  "local.dashboard.scripts.judge_all_models"] + head
                 + ["--qids", ",".join(map(str, qids)),
                    "--force", "--max_workers", "2"])
        print(f"重判退出码 {rc}")
        if rc != 0:
            print("重判失败（多半是某题准入不是 verified，或某个槽位判题异常）。")
            print("**不导入**：避免把只重判了一部分的状态写进仪表盘。")
            sys.exit(rc)

    rc = run([sys.executable, "-u", "-B", "-X", "utf8", "-m",
              "local.dashboard.scripts.import_local_results", "--incremental"])
    print(f"导入退出码 {rc}")

    after = kpi()
    print(f"重判后：{json.dumps(after, ensure_ascii=False)}")
    delta = {k: after.get("klass", {}).get(k, 0) - before.get("klass", {}).get(k, 0)
             for k in ("false_ac", "false_wa", "agrees", "same_neg")}
    print(f"变化：{delta}")

    STAMP.parent.mkdir(parents=True, exist_ok=True)
    STAMP.write_text(datetime.now().isoformat(timespec="seconds"), encoding="utf-8")
    out = ROOT / "local/results/corpus_changes" / f"rejudge-{datetime.now():%Y%m%d-%H%M%S}.json"
    out.write_text(json.dumps({"qids": qids, "before": before, "after": after, "delta": delta},
                              ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"记录：{out}")


if __name__ == "__main__":
    main()
