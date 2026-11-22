# -*- coding: utf-8 -*-
"""把生成的参考解候选写入 gen_codes（供判题），并预留回滚清单。"""
from __future__ import annotations

import argparse, json, sqlite3
from datetime import datetime
from pathlib import Path

ROOT = Path("D:/MCIBench-main")
DB = ROOT / "MCIBench-test/dashboard/packages/server/data/mcibench.db"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--file", required=True)
    ap.add_argument("--model", required=True)
    args = ap.parse_args()

    d = json.loads(Path(args.file).read_text(encoding="utf-8"))
    rows = d["results"]
    con = sqlite3.connect(str(DB))
    max_id = con.execute("SELECT COALESCE(MAX(id),0) FROM gen_codes").fetchone()[0]
    now = datetime.now().isoformat(timespec="seconds")
    ids = []
    updated = 0
    for r in rows:
        # (qid, model, language, attempt) 上有唯一约束：已有行就更新代码，
        # 否则插入。补空生成/补语言时同一对可能已经存在。
        existing = con.execute(
            "SELECT id FROM gen_codes WHERE qid=? AND model_name=? AND language=? AND attempt_num=1",
            (r["problem_id"], args.model, r["target_lang"])).fetchone()
        if existing:
            con.execute("UPDATE gen_codes SET code=? WHERE id=?", (r["code"], existing[0]))
            ids.append(existing[0])
            updated += 1
        else:
            cur = con.execute(
                "INSERT INTO gen_codes (qid, model_name, language, attempt_num, code, file_path, created_at) "
                "VALUES (?,?,?,?,?,?,?)",
                (r["problem_id"], args.model, r["target_lang"], 1, r["code"], "", now))
            ids.append(cur.lastrowid)
    con.commit()
    con.close()
    manifest = ROOT / f"local/results/{args.model.replace('.', '_')}_inserted.json"
    manifest.write_text(json.dumps({"model": args.model, "ids": ids, "max_id_before": max_id,
                                    "count": len(ids), "at": now}, ensure_ascii=False), encoding="utf-8")
    print(f"写入 {len(ids)} 行（其中更新已有 {updated}） -> {manifest.name}")


if __name__ == "__main__":
    main()
