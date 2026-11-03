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
    for r in rows:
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
    print(f"插入 {len(ids)} 行 -> {manifest.name}")


if __name__ == "__main__":
    main()
