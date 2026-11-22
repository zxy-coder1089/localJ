# -*- coding: utf-8 -*-
"""把判题通过的生成结果提升为参考解（写入 references 表）。"""
from __future__ import annotations

import argparse, json, sqlite3
from datetime import datetime
from pathlib import Path

ROOT = Path("D:/MCIBench-main")
DB = ROOT / "MCIBench-test/dashboard/packages/server/data/mcibench.db"
LANGS = ["C", "C++", "C#", "Golang", "Java", "JavaScript", "Python3", "Rust"]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", required=True)
    ap.add_argument("--qids", required=True, help="逗号分隔的题号")
    ap.add_argument("--apply", action="store_true")
    args = ap.parse_args()

    qids = [int(x) for x in args.qids.split(",") if x.strip()]
    res_root = ROOT / "local/results/all_models" / args.model / "results"
    con = sqlite3.connect(str(DB))
    existing = {(q, l) for q, l in con.execute('SELECT qid, language FROM "references"')}

    # 结果文件名用小写语言键（c/cpp/csharp/golang/...），references 表用显示名
    KEY2LABEL = {"c": "C", "cpp": "C++", "csharp": "C#", "golang": "Golang",
                 "java": "Java", "javascript": "JavaScript", "python3": "Python3", "rust": "Rust"}

    todo = []
    for qid in qids:
        d = res_root / str(qid)
        if not d.is_dir():
            continue
        for f in d.glob(f"{qid}_*_1.json"):
            key = f.name.split("_")[1]
            lang = KEY2LABEL.get(key)
            if not lang or (qid, lang) in existing:
                continue
            try:
                if json.loads(f.read_text(encoding="utf-8")).get("ac_status") != "Accepted":
                    continue
            except Exception:
                continue
            # 代码文件名用的是**显示名**（C++/C#/Golang...），不是小写键
            code_file = ROOT / f"local/results/all_models/{args.model}/codes/{qid}_{lang}_1.txt"
            if not code_file.exists():
                continue
            todo.append((qid, lang, code_file.read_text(encoding="utf-8")))

    print(f"可提升为参考解: {len(todo)} 条（覆盖 {len({q for q, _, _ in todo})} 题）")
    if not args.apply:
        return
    now = datetime.now().isoformat(timespec="seconds")
    for qid, lang, code in todo:
        con.execute('INSERT INTO "references" (qid, language, attempt_num, code) VALUES (?,?,?,?)',
                    (qid, lang, 1, code))
    con.commit()
    con.close()
    print(f"已写入 {len(todo)} 条参考解")


if __name__ == "__main__":
    main()
