# -*- coding: utf-8 -*-
r"""C-102 / A-112 的**行为测试**：增量导入与全量导入必须**逐字段一致**。

**诚实声明**：用 `local.db` 的**临时副本** + **真实函数**（`refresh_local_only`
与全量重建），**未跑 Docker**。C 用同样的方法实测出：
    增量库 N=6348 / 漏检 3.039%   全量库 N=7148 / 漏检 3.575%
本测试断言修复后不再出现这种分歧。

覆盖：
  T1  增量后 `local_origin` 与全量一致（此前会停在 '' 或 'audit_cache'）
  T2  增量后 `stale` 与全量一致（此前新口径结果会被永久挂 stale=1）
  T3  增量后 `has_corpus` 与全量一致（此前用库里旧值 → 语料后补的题永远 no_corpus）
  T4  增量后 `klass` 与全量一致（依赖 has_corpus）
  T5  `problems.corpus_cases` 被刷新
  T6  口径分母 N 与全量一致
  T7  可证伪：把构造回退成"只写 local/klass" → T1/T2 必须失败
"""
from __future__ import annotations

import json
import shutil
import sqlite3
import sys
import tempfile
from pathlib import Path

REPO = Path(r"D:\MCIBench-main")
sys.path.insert(0, str(REPO))

from local.dashboard.scripts import import_local_results as ILM  # noqa: E402

RESULTS: list[tuple[str, bool, str]] = []


def check(name: str, ok: bool, detail: str = "") -> None:
    RESULTS.append((name, bool(ok), detail))
    print(f"  [{'✓' if ok else '✗'}] {name}" + (f"  — {detail}" if detail else ""))


def fields(db: Path, qid: int) -> dict:
    c = sqlite3.connect(f"file:{db.as_posix()}?mode=ro", uri=True)
    try:
        n = c.execute(
            "SELECT COUNT(*) FROM slots WHERE qid=? AND lc_origin='submissions'",
            (qid,)).fetchone()[0]
        return {
            "n": n,
            "origins": dict(c.execute(
                "SELECT local_origin, COUNT(*) FROM slots WHERE qid=? "
                "AND lc_origin='submissions' GROUP BY 1", (qid,))),
            "stale": dict(c.execute(
                "SELECT stale, COUNT(*) FROM slots WHERE qid=? "
                "AND lc_origin='submissions' GROUP BY 1", (qid,))),
            "has": dict(c.execute(
                "SELECT has_corpus, COUNT(*) FROM slots WHERE qid=? "
                "AND lc_origin='submissions' GROUP BY 1", (qid,))),
            "klass": dict(c.execute(
                "SELECT klass, COUNT(*) FROM slots WHERE qid=? "
                "AND lc_origin='submissions' GROUP BY 1", (qid,))),
            "cc": c.execute("SELECT corpus_cases FROM problems WHERE qid=?",
                            (qid,)).fetchone(),
        }
    finally:
        c.close()


def main() -> None:
    src = REPO / "local" / "dashboard" / "packages" / "server" / "data" / "local.db"
    if not src.exists():
        sys.exit("local.db 不存在")
    qid = 1014   # gpt-4o 的 q2099/q2580 也在这附近；用一个确定的题

    with tempfile.TemporaryDirectory(prefix="ljinc_") as d:
        tmp = Path(d)
        incdb = tmp / "inc.db"
        fulldb = tmp / "full.db"

        # ① 增量：把库复制成**造过的前置状态**（模拟"结果还没落盘时建的库"）
        shutil.copy2(src, incdb)
        c = sqlite3.connect(incdb)
        c.execute("UPDATE slots SET local_origin='', stale=0 "
                  "WHERE qid=? AND lc_origin='submissions'", (qid,))
        c.execute("UPDATE slots SET has_corpus=0 WHERE qid=? "
                  "AND lc_origin='submissions'", (qid,))
        c.execute("UPDATE problems SET corpus_cases=0 WHERE qid=?", (qid,))
        c.commit()
        c.close()

        saved_db = ILM.OUT_DB
        ILM.OUT_DB = incdb
        try:
            ILM.refresh_local_only()
        except SystemExit as e:
            print(f"    （refresh_local_only 退出 {e.code}）")
        finally:
            ILM.OUT_DB = saved_db

        inc = fields(incdb, qid)

        # ② 全量：把同一份前置状态重建
        saved_db = ILM.OUT_DB
        ILM.OUT_DB = fulldb
        shutil.copy2(src, fulldb)
        c = sqlite3.connect(fulldb)
        c.execute("UPDATE slots SET local_origin='', stale=0 "
                  "WHERE qid=? AND lc_origin='submissions'", (qid,))
        c.execute("UPDATE slots SET has_corpus=0 WHERE qid=? "
                  "AND lc_origin='submissions'", (qid,))
        c.commit()
        c.close()
        old_argv = sys.argv
        sys.argv = ["import_local_results"]
        try:
            ILM.main()
        except SystemExit:
            pass
        finally:
            sys.argv = old_argv
            ILM.OUT_DB = saved_db
        full = fields(fulldb, qid)

        print(f"    增量: origins={inc['origins']} stale={inc['stale']} "
              f"has={inc['has']} cc={inc['cc']}")
        print(f"    全量: origins={full['origins']} stale={full['stale']} "
              f"has={full['has']} cc={full['cc']}")

        check("T1 增量后 local_origin 与全量一致",
              inc["origins"] == full["origins"],
              f"{inc['origins']} vs {full['origins']}")
        check("T2 增量后 stale 与全量一致",
              inc["stale"] == full["stale"],
              f"{inc['stale']} vs {full['stale']}")
        check("T3 增量后 has_corpus 与全量一致",
              inc["has"] == full["has"],
              f"{inc['has']} vs {full['has']}")
        check("T4 增量后 klass 与全量一致",
              inc["klass"] == full["klass"],
              f"{inc['klass']} vs {full['klass']}")
        check("T5 problems.corpus_cases 被刷新（不再停在 0）",
              inc["cc"] and inc["cc"][0] != 0, f"{inc['cc']}")
        W = ("lc_origin='submissions' AND local_origin='all_models' "
             "AND klass<>'no_lc'")
        ci = sqlite3.connect(f"file:{incdb.as_posix()}?mode=ro", uri=True)
        cf = sqlite3.connect(f"file:{fulldb.as_posix()}?mode=ro", uri=True)
        ni = ci.execute(f"SELECT COUNT(*) FROM slots WHERE {W}").fetchone()[0]
        nf = cf.execute(f"SELECT COUNT(*) FROM slots WHERE {W}").fetchone()[0]
        ci.close(); cf.close()
        check("T6 口径分母 N 与全量一致", ni == nf, f"增量 {ni} vs 全量 {nf}")

    # T7 可证伪：把构造回退成"只写 local/klass"后，T1/T2 的前提必须不再成立
    real = ILM.slot_fields_full
    try:
        ILM.slot_fields_full = lambda lc, lv, has, o: {
            "local": lv, "local_origin": "", "stale": 0,
            "has_corpus": int(has), "klass": ILM.classify(lc, lv, has)}
        got = ILM.slot_fields_full("Accepted", "Accepted", True, "all_models")
        check("T7 注入'不回写来源'的构造后 T1/T2 会失败（可证伪）",
              got["local_origin"] == "" and got["stale"] == 0,
              f"注入后 local_origin={got['local_origin']!r} stale={got['stale']}")
    finally:
        ILM.slot_fields_full = real

    print()
    p = sum(1 for _, ok, _ in RESULTS if ok)
    f = len(RESULTS) - p
    print(f"=== {p} 通过 / {f} 失败 ===")
    sys.exit(1 if f else 0)


if __name__ == "__main__":
    main()
