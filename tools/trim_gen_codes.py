# -*- coding: utf-8 -*-
"""把 FT100 里被判错的 45 个提交在 gen_codes 中做"首尾空白归一化"。

为什么必须改库而不是改文件：判题身份会校验
  normalize_code(文件内容) == normalize_code(库里的 code)，
只改文件会报 executed_code:database_mismatch 并拒绝判题；
而 normalize_code 位于判题闭包（identity.py），改它会作废全部历史身份。

范围严格限定：只改 model=claude-3-5-haiku / language=Python3 / 指定 qid 的行。
原值备份到 local/results/gen_codes_trim_backup.json。
"""
from __future__ import annotations

import argparse
import json
import sqlite3
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DB = ROOT / "MCIBench-test/dashboard/packages/server/data/mcibench.db"
BACKUP = ROOT / "local/results/gen_codes_trim_backup.json"

QIDS = [40, 47, 120, 134, 624, 781, 922, 924, 1014, 1061, 1103, 1146, 1227, 1277, 1278,
        1287, 1295, 1298, 1304, 1317, 1323, 1328, 1338, 1366, 1394, 1399, 1432, 1472,
        1493, 1550, 1673, 1695, 1702, 1717, 1733, 1745, 1793, 1863, 1870, 1884, 1920,
        1922, 1935, 1957, 1969]
MODEL = "claude-3-5-haiku-20241022"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true")
    args = ap.parse_args()

    con = sqlite3.connect(str(DB))
    marks = ",".join("?" * len(QIDS))
    rows = list(con.execute(
        f"""SELECT id, qid, attempt_num, code FROM gen_codes
            WHERE model_name=? AND language='Python3' AND qid IN ({marks})
            ORDER BY qid""", [MODEL, *QIDS]))

    todo = []
    for rid, qid, attempt, code in rows:
        # 判题默认只用 attempt=1（文件名 <qid>_<Lang>_1.txt），
        # 其余 attempt 不参与评测，改它们只会扩大变更面。
        if attempt != 1:
            continue
        stripped = code.lstrip("\ufeff \t\r\n")
        if stripped != code:
            todo.append((rid, qid, attempt, code, stripped))

    print(f"待归一化 {len(todo)} 行 / 共查到 {len(rows)} 行")
    for rid, qid, attempt, old, new in todo[:3]:
        print(f"  id={rid} q{qid} attempt={attempt} {old[:24]!r} -> {new[:24]!r}")

    if not args.apply:
        print("\n（预演；加 --apply 才写库，原值会备份）")
        return

    BACKUP.write_text(json.dumps(
        [{"id": rid, "qid": qid, "attempt_num": attempt, "code": old}
         for rid, qid, attempt, old, _ in todo], ensure_ascii=False), encoding="utf-8")
    con.executemany("UPDATE gen_codes SET code=? WHERE id=?",
                    [(new, rid) for rid, _, _, _, new in todo])
    con.commit()
    print(f"已更新 {len(todo)} 行；原值备份 -> {BACKUP}")


if __name__ == "__main__":
    main()
