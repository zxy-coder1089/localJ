# -*- coding: utf-8 -*-
"""Compare local-judge results against historical LeetCode results for the same run.

Usage (from repo root):
    python local/judge.py -submit_gen G_baseline_Qwen3-1-7B_server_pro6000_short \
        --out_submit_result Submit_Result/Submit_Results_<run>_local   # (see note)

    python local/compare_historical.py \
        --leetcode SFT_Full/Submit_Result/Submit_Results_<run> \
        --local    SFT_Full/Submit_Result/Submit_Results_<run>_local \
        --task gen
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


def collect(root: Path) -> dict[tuple, str]:
    """{(qid, lang[, src, tgt]): ac_status} from a Submit_Results_* tree."""
    out = {}
    for p in sorted(root.rglob("*.json")):
        if p.name == "judge_meta.json":
            continue
        m = re.match(r"^(\d+)_([A-Za-z0-9+#]+)(?:_([A-Za-z0-9+#]+))?_(\d+)\.json$",
                     p.name)
        if not m:
            continue
        qid = int(m.group(1))
        data = json.loads(p.read_text(encoding="utf-8"))
        status = data.get("ac_status") or data.get("state") or "UNKNOWN"
        if m.group(3):
            key = (qid, m.group(2), m.group(3))
        else:
            key = (qid, m.group(2))
        out[key] = status
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--leetcode", required=True)
    ap.add_argument("--local", required=True)
    args = ap.parse_args()

    leet = collect(Path(args.leetcode))
    local = collect(Path(args.local))
    common = sorted(set(leet) & set(local))
    print(f"leetcode: {len(leet)} slots | local: {len(local)} slots | common: {len(common)}")

    # pass@1 comparison on common slots
    def pass1(d: dict, keys) -> int:
        return sum(1 for k in keys if d[k] == "Accepted")

    lp1, rp1 = pass1(leet, common), pass1(local, common)
    print(f"pass@1 on common slots: leetcode={lp1}/{len(common)} "
          f"({lp1 / len(common) * 100:.1f}%) | local={rp1}/{len(common)} "
          f"({rp1 / len(common) * 100:.1f}%)")

    # status transition matrix
    trans = Counter()
    for k in common:
        trans[(leet[k], local[k])] += 1
    print("\nstatus transitions (leetcode -> local):")
    for (a, b), n in sorted(trans.items(), key=lambda x: -x[1]):
        print(f"  {a:20s} -> {b:20s} {n}")

    only_leet = set(leet) - set(local)
    only_local = set(local) - set(leet)
    if only_leet:
        print(f"\nonly in leetcode ({len(only_leet)}): {sorted(only_leet)[:10]} ...")
    if only_local:
        print(f"\nonly in local ({len(only_local)}): {sorted(only_local)[:10]} ...")


if __name__ == "__main__":
    main()
