# -*- coding: utf-8 -*-
"""参考解来源台账：查询与校验。"""
from __future__ import annotations

import argparse, json, sqlite3
from pathlib import Path

ROOT = Path("D:/MCIBench-main")
LEDGER = ROOT / "local/results/reference_provenance.json"
DB = ROOT / "MCIBench-test/dashboard/packages/server/data/mcibench.db"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true", help="核对台账里的参考解是否仍在库中")
    args = ap.parse_args()

    doc = json.loads(LEDGER.read_text(encoding="utf-8"))
    entries = doc["entries"]
    from collections import Counter
    by_tool = Counter(e["validated_by"] for e in entries.values())
    by_lang = Counter(k.split(":")[1] for k in entries)
    print(f"台账生成于 {doc['generated_at']}，共 {len(entries)} 条")
    print("按工具:", dict(by_tool))
    print("按语言:", dict(by_lang))

    if args.check:
        con = sqlite3.connect("file:" + str(DB) + "?mode=ro", uri=True)
        have = {(q, l) for q, l in con.execute('SELECT qid, language FROM "references"')}
        missing = [k for k in entries if (int(k.split(":")[0]), k.split(":")[1]) not in have]
        print(f"库中缺失: {len(missing)}" + (f" {missing[:5]}" if missing else " ✓"))


if __name__ == "__main__":
    main()
