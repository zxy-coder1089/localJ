# -*- coding: utf-8 -*-
"""生成 500 题评测清单（8 语言参考解齐全的最新题库）。"""
import sqlite3
from pathlib import Path

ROOT = Path("D:/MCIBench-main")
main = sqlite3.connect("file:" + str(ROOT / "MCIBench-test/dashboard/packages/server/data/mcibench.db") + "?mode=ro", uri=True)
refs = {}
for qid, lang in main.execute('SELECT DISTINCT qid, language FROM "references"'):
    refs.setdefault(qid, set()).add(lang)
tc = sorted(int(d.name) for d in (ROOT / "local/testcases").iterdir() if (d / "meta.json").exists())
from local.common import CORE_LANGS  # noqa: E402

full = [q for q in tc if len(refs.get(q, ())) == len(CORE_LANGS)]

out = ROOT / "local" / "eval_bank.txt"
out.write_text("# 评测题库：8 语言参考解齐全（自有 100 + LiveCodeBench 400）\n# 由 tools/refresh_eval_bank.py 生成，共 %d 题\n" % len(full)
               + "\n".join(str(q) for q in full) + "\n", encoding="utf-8")
print(f"写入 {out}: {len(full)} 题")
print("前 5:", full[:5], "后 5:", full[-5:])
