# -*- coding: utf-8 -*-
"""汇总 scale_batch 的运行结果，产出可判读的 CSV。

输入：
  local/results/scale_batch_state.jsonl    每题一行（qid/status/detail/at/mode）
  local/results/scale_batch_logs/q<qid>.log 每题明细
输出：
  local/results/scale_batch_report.csv

用法：
    python -m local.tools.scale_batch_report
    python -m local.tools.scale_batch_report --out local/results/custom.csv
"""
from __future__ import annotations

import argparse
import csv
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
STATE = ROOT / "local/results/scale_batch_state.jsonl"
LOGS = ROOT / "local/results/scale_batch_logs"

RE_CANDS_AUTO = re.compile(r"模板生成 (\d+) 个候选")
RE_CANDS_DED = re.compile(r"生成 (\d+) 个大规模候选")
RE_CONSTRAINT = re.compile(r"过约束 (\d+)")
RE_ACCEPT = re.compile(r"校验通过 (\d+)/(\d+)")
RE_PUBLISH = re.compile(r"已验证并追加 (\d+) 条")


def parse_log(qid: int) -> dict:
    p = LOGS / f"q{qid}.log"
    out = {"candidates": "", "constraint_pass": "", "accepted": "", "published": "", "note": ""}
    if not p.exists():
        return out
    txt = p.read_text(encoding="utf-8", errors="replace")
    m = RE_CANDS_AUTO.search(txt) or RE_CANDS_DED.search(txt)
    if m:
        out["candidates"] = int(m.group(1))
    m = RE_CONSTRAINT.search(txt)
    if m:
        out["constraint_pass"] = int(m.group(1))
    elif out["candidates"] != "":
        out["constraint_pass"] = out["candidates"]
    m = RE_ACCEPT.search(txt)
    if m:
        out["accepted"] = int(m.group(1))
    m = RE_PUBLISH.search(txt)
    if m:
        out["published"] = int(m.group(1))
    for marker, note in (("model admission failed", "准入失败"),
                         ("约束未能解析", "未解析约束被拦"),
                         ("模板跳过", "无生成器"),
                         ("不投票", "有语言未投票")):
        if marker in txt:
            out["note"] = (out["note"] + note + ";").rstrip(";")
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(ROOT / "local/results/scale_batch_report.csv"))
    args = ap.parse_args()

    if not STATE.exists():
        raise SystemExit(f"没有状态文件：{STATE}")
    records = {}
    for line in STATE.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        rec = json.loads(line)
        records[rec["qid"]] = rec        # 后写的覆盖先写的（重试/重跑）

    rows = []
    for qid in sorted(records):
        rec = records[qid]
        log = parse_log(qid)
        rows.append({
            "qid": qid,
            "status": rec.get("status", ""),
            "mode": rec.get("mode", ""),
            "seconds": str(rec.get("detail", "")).rstrip("s"),
            "candidates": log["candidates"],
            "constraint_pass": log["constraint_pass"],
            "accepted": log["accepted"],
            "published": log["published"],
            "note": log["note"],
            "at": rec.get("at", ""),
        })

    cols = ["qid", "status", "mode", "seconds", "candidates",
            "constraint_pass", "accepted", "published", "note", "at"]
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w", encoding="utf-8-sig", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=cols)
        w.writeheader()
        w.writerows(rows)

    ok = [r for r in rows if r["status"] == "ok"]
    acc = sum(int(r["accepted"] or 0) for r in ok)
    pub = sum(int(r["published"] or 0) for r in ok)
    print(f"题数 {len(rows)}；成功 {len(ok)}；accepted 合计 {acc}；已发布用例 {pub}")
    print(f"CSV：{out}")


if __name__ == "__main__":
    main()
