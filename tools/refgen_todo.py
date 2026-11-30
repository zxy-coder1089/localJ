# -*- coding: utf-8 -*-
"""列出还缺参考解的 (题目, 语言) 组合，供 Agent 批量生成。

参考解目录：MCIBench-test/solutions/reference/<qid>/<qid>_<Label>_ans1.txt
（load_reference 就是按这个路径取的）

用法：
    python -m local.tools.refgen_todo                       # 默认只看 cangjie/arkts
    python -m local.tools.refgen_todo --langs all           # 全部 10 种语言
    python -m local.tools.refgen_todo --out local/refgen_todo.txt
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from local.common import KEY_TO_LABEL, LANGS, REFERENCE_DIR, load_eval_bank_qids  # noqa: E402


def missing(langs: list[str]) -> list[tuple[int, str]]:
    todo: list[tuple[int, str]] = []
    for qid in load_eval_bank_qids():
        for lang in langs:
            path = REFERENCE_DIR / str(qid) / f"{qid}_{KEY_TO_LABEL[lang]}_ans1.txt"
            if not path.is_file():
                todo.append((qid, lang))
    return todo


def main() -> int:
    ap = argparse.ArgumentParser(description="list problems without a reference solution")
    ap.add_argument("--langs", default="cangjie,arkts",
                    help="逗号分隔的语言 key，或 all（默认 cangjie,arkts）")
    ap.add_argument("--out", default="")
    args = ap.parse_args()

    langs = list(LANGS) if args.langs.strip() == "all" else [
        x.strip() for x in args.langs.split(",") if x.strip()]
    unknown = [x for x in langs if x not in LANGS]
    if unknown:
        print(f"unknown language keys: {unknown}", file=sys.stderr)
        return 2

    todo = missing(langs)
    lines = [f"{q},{lang}" for q, lang in todo]
    if args.out:
        Path(args.out).write_text("\n".join(lines) + ("\n" if lines else ""), encoding="utf-8")
        print(f"{len(lines)} tasks -> {args.out}")
    else:
        print("\n".join(lines))
    for lang in langs:
        n = sum(1 for _, l in todo if l == lang)
        print(f"{lang}: {n} missing / {len(load_eval_bank_qids())}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
