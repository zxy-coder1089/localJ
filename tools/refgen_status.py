# -*- coding: utf-8 -*-
"""参考解覆盖率总览：10 种语言 × 500 题的完成情况。

用法：
    python -m local.tools.refgen_status
    python -m local.tools.refgen_status --json
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from local.common import KEY_TO_LABEL, LANGS, REFERENCE_DIR, load_eval_bank_qids  # noqa: E402


def coverage() -> dict:
    qids = load_eval_bank_qids()
    out = {}
    for lang in LANGS:
        label = KEY_TO_LABEL[lang]
        have = [q for q in qids if (REFERENCE_DIR / str(q) / f"{q}_{label}_ans1.txt").is_file()]
        out[lang] = {"label": label, "have": len(have), "total": len(qids),
                     "missing": [q for q in qids if q not in set(have)]}
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--show-missing", default="")
    args = ap.parse_args()

    data = coverage()
    if args.json:
        print(json.dumps(data, ensure_ascii=False))
        return 0

    print(f"{'language':12s} {'have':>5s} / {'total':<5s}  bar")
    for lang, row in data.items():
        pct = row["have"] / row["total"]
        bar = "#" * int(pct * 30) + "." * (30 - int(pct * 30))
        print(f"{row['label']:12s} {row['have']:5d} / {row['total']:<5d}  [{bar}] {pct*100:5.1f}%")
    if args.show_missing:
        lang = args.show_missing
        print(f"\nmissing {lang}:", data[lang]["missing"][:50],
              "..." if len(data[lang]["missing"]) > 50 else "")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
