# -*- coding: utf-8 -*-
"""根据 dry-run 报表生成发布计划：选哪些题、分几批、哪些需要 --allow-unparsed。

用法：
    python -m local.tools.plan_publish --min-accepted 3 --batch 15
"""
from __future__ import annotations

import argparse
import csv
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from local.gen_testcases.constraints import unparsed  # noqa: E402
from local.common import load_snippet  # noqa: E402
from local.harness.typespec import DesignSig, parse_python_snippet  # noqa: E402


def is_design(qid: int) -> bool:
    """设计题（多方法）的生成器天然只产出 1 条用例。

    用 accepted >= 3 的统一门槛会把它们全部排除，而设计题恰恰是漏检最集中的
    （q2080 一题就占全库漏检的 20%）。所以设计题单独按 >= 1 判定。
    """
    try:
        return isinstance(parse_python_snippet(load_snippet(qid, "python3")), DesignSig)
    except Exception:                                        # noqa: BLE001
        return False


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--report", default=str(ROOT / "local/results/scale_batch_report.csv"))
    ap.add_argument("--min-accepted", type=int, default=3)
    ap.add_argument("--batch", type=int, default=15)
    ap.add_argument("--out", default=str(ROOT / "local/results/scale_publish_plan.json"))
    ap.add_argument("--only-verified", action="store_true",
                    help="只选约束全部可核验的题（避免 unverified 发布导致结果不可比）")
    ap.add_argument("--exclude", default="",
                    help="逗号分隔的题号；已发布过扩面的题必须排除，否则会追加重复用例")
    args = ap.parse_args()

    path = Path(args.report)
    if not path.exists():
        raise SystemExit(f"没有报表：{path}")
    rows = [r for r in csv.DictReader(path.open(encoding="utf-8-sig"))]

    exclude = {int(x) for x in args.exclude.split(",") if x.strip()}
    # 持久化的拒收名单：记录"为什么这题不该发布"，避免无人值守时反复踩同一个坑
    denylist_path = ROOT / "local/results/publish_denylist.json"
    denylist = {}
    if denylist_path.exists():
        try:
            denylist = {int(k): v for k, v in json.loads(denylist_path.read_text(encoding="utf-8")).items()}
        except Exception:                                    # noqa: BLE001
            denylist = {}
    selected, skipped = [], []
    for r in rows:
        try:
            qid = int(r["qid"])
            accepted = int(r.get("accepted") or 0)
        except (KeyError, ValueError):
            continue
        if qid in denylist:
            skipped.append({"qid": qid, "why": f"拒收名单：{denylist[qid][:60]}"})
            continue
        if qid in exclude:
            skipped.append({"qid": qid, "why": "已经发布过扩面（避免重复用例）"})
            continue
        if r.get("status") != "ok":
            skipped.append({"qid": qid, "why": f"status={r.get('status')}"})
            continue
        need = 1 if is_design(qid) else args.min_accepted
        if accepted < need:
            skipped.append({"qid": qid, "why": f"accepted={accepted}<{need}"})
            continue
        need_flag = bool(unparsed(qid))
        if need_flag and args.only_verified:
            skipped.append({"qid": qid, "why": "约束未全部核验（会变成 unverified）"})
            continue
        selected.append({"qid": qid, "accepted": accepted, "seconds": r.get("seconds", ""),
                         "allow_unparsed": need_flag,
                         "note": r.get("note", "")})

    batches = [selected[i:i + args.batch] for i in range(0, len(selected), args.batch)]
    plan = {"min_accepted": args.min_accepted, "batch_size": args.batch,
            "selected": len(selected), "skipped": len(skipped),
            "batches": [[s["qid"] for s in b] for b in batches],
            "detail": selected, "skipped_detail": skipped}
    Path(args.out).write_text(json.dumps(plan, ensure_ascii=False, indent=2), encoding="utf-8")

    print(f"入选 {len(selected)} 题（accepted >= {args.min_accepted}），跳过 {len(skipped)} 题")
    print(f"分 {len(batches)} 批，每批 <= {args.batch}")
    need = [s["qid"] for s in selected if s["allow_unparsed"]]
    print(f"需要 --allow-unparsed 的题：{need or '无'}")
    for i, b in enumerate(batches, 1):
        print(f"  第 {i} 批：{', '.join(str(x['qid']) for x in b)}")
    print(f"计划写入 {args.out}")


if __name__ == "__main__":
    main()
