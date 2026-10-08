# -*- coding: utf-8 -*-
r"""用语料约束检查器扫描全部 100 题语料，报告非法条目与未验证的题。

    python -m local.gen_testcases.scan_corpus            # 只报告
    python -m local.gen_testcases.scan_corpus --apply    # 移出非法条目（带备份）
"""
from __future__ import annotations

import argparse
import json
import shutil
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from local.common import TESTCASES_DIR, load_ft_test_qids  # noqa: E402
from local.gen_testcases.constraints import check, unparsed  # noqa: E402


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true",
                    help="把非法条目移出语料（备份为 .bak_constraints）")
    ap.add_argument("--limit", type=int, default=0, help="只处理前 N 题")
    args = ap.parse_args()

    qids = load_ft_test_qids()
    if args.limit:
        qids = qids[:args.limit]

    total = illegal_total = 0
    per_q: dict[int, list] = {}
    reasons = Counter()
    unver: dict[int, list[str]] = {}

    for q in qids:
        p = TESTCASES_DIR / str(q) / "cases.json"
        if not p.exists():
            continue
        cases = json.loads(p.read_text(encoding="utf-8"))
        total += len(cases)
        bad = []
        for c in cases:
            v = check(q, c)
            if v:
                bad.append((c, v))
                reasons[v[0].split("=")[0].split("[")[0]] += 1
        if bad:
            per_q[q] = bad
            illegal_total += len(bad)
        u = unparsed(q)
        if u:
            unver[q] = u

    print(f"扫描 {len(qids)} 题，语料共 {total} 条")
    print(f"**非法条目 {illegal_total} 条**，涉及 {len(per_q)} 题\n")

    if per_q:
        print("按题（前 20）:")
        for q, bad in sorted(per_q.items(), key=lambda kv: -len(kv[1]))[:20]:
            print(f"  q{q:<6} {len(bad):>4} 条   例: "
                  f"{json.dumps(bad[0][0]['args'], ensure_ascii=False)[:60]}"
                  f"  <- {bad[0][1][0][:46]}")
        print("\n违规类型:")
        for k, n in reasons.most_common(10):
            print(f"  {k:<24} {n}")

    if unver:
        print(f"\n含**未解析约束**的题 {len(unver)} 道（这些题的用例不应默认通过）:")
        for q, u in list(unver.items())[:12]:
            print(f"  q{q}: {u[0][:60]}")
        if len(unver) > 12:
            print(f"  … 另 {len(unver)-12} 道")

    if not args.apply:
        print("\n（加 --apply 才移出非法条目）")
        return

    moved = 0
    for q, bad in per_q.items():
        p = TESTCASES_DIR / str(q) / "cases.json"
        bak = p.with_suffix(".json.bak_constraints")
        if not bak.exists():
            shutil.copy2(p, bak)
        cases = json.loads(p.read_text(encoding="utf-8"))
        keep = [c for c in cases if not check(q, c)]
        p.write_text(json.dumps(keep, ensure_ascii=False, indent=1),
                     encoding="utf-8")
        moved += len(cases) - len(keep)
    print(f"\n已移出 {moved} 条非法用例，涉及 {len(per_q)} 题（备份 *.bak_constraints）")
    print("注意：语料变了，需重判受影响的题。")


if __name__ == "__main__":
    main()
