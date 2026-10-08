# -*- coding: utf-8 -*-
r"""逐槽位导出 —— **重判/重导入之前的强制步骤**。

为什么需要它
------------
审查代理 C 的复核发现（N2 / P1）：

    批次 1 我只重判了 11 题，之后聚合口径是
        agrees 6855→6871 (+16)、false_wa 59→47 (−12)、same_neg 130→126 (−4)
    +12 能归因到 C-004，但**另外约 4 行 `same_neg→agrees` 无法定位** ——
    因为批次前的活状态有一部分只存在于 `local.db-wal`，而 00:57 的全量重建
    （`OUT_DB.unlink()`）把它覆盖了；仓库里没有 local.db 备份，也没有逐槽位导出。

结果就是「只改了这 12 个槽位」这句**无法认证**。规范 7.3 要求指标可重算、
变更可追溯，所以教训是：**动数据之前先留痕**。

用法
----
    # 重判前
    python -m local.dashboard.scripts.export_slots --tag before-batch2
    # …重判、重导入…
    # 之后
    python -m local.dashboard.scripts.export_slots --tag after-batch2
    # 逐槽位 diff（新增/消失/状态变化）
    python -m local.dashboard.scripts.export_slots --diff before-batch2 after-batch2

导出到 `local/results/slot_snapshots/<tag>.csv`，列：
    model,qid,lang,cand,lc_origin,local_origin,stale,leetcode,local,has_corpus,klass

**注意（C 的副产物发现）**：`local.db` 被 git 跟踪，但指标依赖 `-wal`，
所以仓库里的 blob **不等于**当时的活库（C 实测 blob 是 agrees 6852/false_wa 62，
活库是 6855/59）。任何"从 git blob 复算指标"都会得到错数 —— 这也是本工具要
把导出写成独立 CSV（而不是依赖 db 文件本身）的原因。
"""
from __future__ import annotations

import argparse
import csv
import sqlite3
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
DB = REPO / "local" / "dashboard" / "packages" / "server" / "data" / "local.db"
OUT_DIR = REPO / "local" / "results" / "slot_snapshots"

COLS = ["model", "qid", "lang", "cand", "lc_origin", "local_origin",
        "stale", "leetcode", "local", "has_corpus", "klass"]
KEY = ["model", "qid", "lang", "cand"]


def _conn() -> sqlite3.Connection:
    # 只读打开；**必须让 sqlite 看到 WAL**，否则读到的是旧快照
    if not DB.exists():
        sys.exit(f"找不到 {DB}")
    c = sqlite3.connect(f"file:{DB.as_posix()}?mode=ro", uri=True)
    c.row_factory = sqlite3.Row
    return c


def export(tag: str) -> Path:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    p = OUT_DIR / f"{tag}.csv"
    c = _conn()
    rows = c.execute(
        f"select {','.join(COLS)} from slots order by "
        f"{','.join(KEY)}").fetchall()
    with p.open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(COLS)
        for r in rows:
            w.writerow([r[k] if r[k] is not None else "" for k in COLS])
    # 顺带把聚合口径也留痕（同一连接、同一时刻）
    agg = dict(c.execute(
        "select klass, count(*) from slots where lc_origin='submissions' "
        "and local_origin='all_models' group by klass"))
    print(f"已导出 {len(rows)} 行 -> {p}")
    print(f"  聚合（ft_test 口径）: {agg}")
    print(f"  合计 {sum(agg.values())}")
    return p


def load(tag: str) -> dict[tuple, dict]:
    p = OUT_DIR / f"{tag}.csv"
    if not p.exists():
        sys.exit(f"找不到快照 {p}；先跑 --tag {tag}")
    out = {}
    with p.open(encoding="utf-8") as f:
        for r in csv.DictReader(f):
            out[tuple(r[k] for k in KEY)] = r
    return out


def diff(t1: str, t2: str) -> int:
    a, b = load(t1), load(t2)
    only_a = sorted(set(a) - set(b))
    only_b = sorted(set(b) - set(a))
    changed = []
    for k in sorted(set(a) & set(b)):
        if a[k]["klass"] != b[k]["klass"] or a[k]["local"] != b[k]["local"]:
            changed.append((k, a[k], b[k]))
    print(f"=== {t1} -> {t2} ===")
    print(f"  新增槽位 {len(only_b)}，消失槽位 {len(only_a)}，状态变化 {len(changed)}")
    if only_a[:8]:
        print(f"  消失示例: {only_a[:8]}")
    if only_b[:8]:
        print(f"  新增示例: {only_b[:8]}")
    by_pair: dict[tuple, int] = {}
    for _, x, y in changed:
        by_pair[(x["klass"], y["klass"])] = by_pair.get((x["klass"], y["klass"]), 0) + 1
    print("  状态迁移:")
    for (ka, kb), n in sorted(by_pair.items(), key=lambda kv: -kv[1]):
        print(f"    {ka:<12} -> {kb:<12} {n}")
    print("  明细:")
    for k, x, y in changed:
        print(f"    {k[0][:26]:<28} q{k[1]:<6} {k[2]:<10} "
              f"{x['klass']:<10}({x['local'][:16]}) -> "
              f"{y['klass']:<10}({y['local'][:16]})")
    return len(changed)


def main() -> None:
    ap = argparse.ArgumentParser(description="逐槽位导出/对比（重判前必做）")
    ap.add_argument("--tag", help="导出为这个标签")
    ap.add_argument("--diff", nargs=2, metavar=("BEFORE", "AFTER"))
    a = ap.parse_args()
    if a.tag:
        export(a.tag)
    if a.diff:
        n = diff(*a.diff)
        print(f"\n（共 {n} 个槽位状态变化；此输出应写入验证日志）")
    if not a.tag and not a.diff:
        ap.print_help()


if __name__ == "__main__":
    main()
