# -*- coding: utf-8 -*-
r"""从**结果数据**自动生成状态表 —— D6 要求的"数字不许手写"。

## 为什么需要它

用户第 6 条指出：`HANDOVER.md` 里手写的数字**已经漂移**。实测差异：

| 项 | 文档写的 | 实际 |
|---|---|---|
| 语料条数 | 2665 | **2622** |
| 二元一致率 | 97.90% | **97.89%** |
| `false_ac` 中 TLE | 41 | **40** |
| `false_ac` 中 WA | 47 | **48** |

手写数字**必然**漂移 —— 因为数据和代码都在变，而文档不会自动跟。
所以状态表改为**生成**：本脚本算完 → 写进 `STATUS.md` 的标记区。
`HANDOVER.md` 只引用 `STATUS.md`，不再自己写数字。

## 用法

    python -m local.tools.gen_status_table           # 打印
    python -m local.tools.gen_status_table --write   # 写入 STATUS.md 的标记区
    python -m local.tools.gen_status_table --check   # 与 STATUS.md 比对，不一致则非零退出

`--check` 供验收脚本（D5）调用：**状态表过期就失败**。
"""
from __future__ import annotations

import argparse
import json
import sqlite3
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))

from local.common import TESTCASES_DIR, load_ft_test_qids  # noqa: E402

DB = REPO / "local" / "dashboard" / "packages" / "server" / "data" / "local.db"
STATUS = REPO / "local" / "docs" / "reviews" / "20261009-fix-guards" / "STATUS.md"
BEGIN = "<!-- BEGIN GENERATED -->"
END = "<!-- END GENERATED -->"

# ft_test 当前口径
WHERE = "lc_origin='submissions' AND local_origin='all_models' AND klass<>'no_lc'"


def _git(*a: str) -> str:
    try:
        r = subprocess.run(["git", *a], cwd=str(REPO / "local"),
                           capture_output=True, text=True, timeout=30)
        return (r.stdout or "").strip()
    except Exception:  # noqa: BLE001
        return ""


def _image() -> str:
    try:
        r = subprocess.run(["docker", "image", "inspect", "local-judge:1",
                            "--format", "{{.Id}}"],
                           capture_output=True, text=True, timeout=30)
        return (r.stdout or "").strip()[:19]
    except Exception:  # noqa: BLE001
        return "（拿不到）"


def corpus_stats() -> dict:
    tot = 0
    n_prob = 0
    for q in load_ft_test_qids():
        p = TESTCASES_DIR / str(q) / "cases.json"
        if p.exists():
            tot += len(json.loads(p.read_text(encoding="utf-8")))
            n_prob += 1
    return {"problems": n_prob, "cases": tot}


def metrics() -> dict:
    if not DB.exists():
        return {}
    c = sqlite3.connect(f"file:{DB.as_posix()}?mode=ro", uri=True)
    try:
        row = c.execute(f"""SELECT
            COUNT(*),
            SUM(leetcode='Accepted' AND local='Accepted'),
            SUM(leetcode='Accepted' AND local<>'Accepted'),
            SUM(leetcode<>'Accepted' AND local='Accepted'),
            SUM(leetcode<>'Accepted' AND local<>'Accepted')
            FROM slots WHERE {WHERE}""").fetchone()
        N, TP, FN, FP, TN = (x or 0 for x in row)
        klass = dict(c.execute(
            f"SELECT klass, COUNT(*) FROM slots WHERE {WHERE} GROUP BY klass"))
        nolc = c.execute(
            "SELECT COUNT(*) FROM slots WHERE lc_origin='submissions' "
            "AND local_origin='all_models' AND klass='no_lc'").fetchone()[0]
        fa = dict(c.execute(
            f"SELECT leetcode, COUNT(*) FROM slots WHERE {WHERE} "
            f"AND klass='false_ac' GROUP BY leetcode"))
        fw = dict(c.execute(
            f"SELECT local, COUNT(*) FROM slots WHERE {WHERE} "
            f"AND klass='false_wa' GROUP BY local"))
        return {"N": N, "TP": TP, "FN": FN, "FP": FP, "TN": TN,
                "klass": klass, "no_lc": nolc, "false_ac_by_lc": fa,
                "false_wa_by_local": fw}
    finally:
        c.close()


def fingerprint() -> str:
    try:
        from local.gen_testcases.validate import fingerprint as fp
        return fp()
    except Exception:  # noqa: BLE001
        return "（拿不到）"


def golden_stats() -> dict:
    p = REPO / "local" / "results" / "golden_check.json"
    if not p.exists():
        return {"lines": 0, "accepted": 0, "fingerprints": []}
    n = acc = 0
    fps = set()
    for line in p.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        d = json.loads(line)
        n += 1
        fps.add(d.get("fingerprint"))
        if d.get("status_full") == "Accepted":
            acc += 1
    return {"lines": n, "accepted": acc, "fingerprints": sorted(x for x in fps if x)}


def render() -> str:
    cs = corpus_stats()
    m = metrics()
    g = golden_stats()
    fp = fingerprint()
    L: list[str] = []
    A = L.append
    A("| 项 | 值 | 来源 |")
    A("|---|---|---|")
    A(f"| 仓库 HEAD | `{_git('rev-parse', '--short', 'HEAD') or '?'}` | git |")
    A(f"| 工作区 | {'干净' if not _git('status', '--porcelain') else '**有未提交改动**'} | git |")
    A(f"| 镜像 | `{_image()}` | docker |")
    A(f"| 语料 | **{cs['cases']} 条** / {cs['problems']} 题 | 遍历 `testcases/*/cases.json` |")
    A(f"| 判题器指纹 | `{fp}` | `validate.fingerprint()` |")
    A(f"| `golden_check.json` | {g['lines']} 条，`status_full=Accepted` **{g['accepted']}** | 逐行解析 |")
    A(f"| 记录里的指纹 | {g['fingerprints'] or '（无）'} | 同上 |")
    if m:
        N = m["N"]
        A(f"| 可比槽位 N | **{N}** | `{WHERE}` |")
        A(f"| 2×2 | TP={m['TP']} FN={m['FN']} FP={m['FP']} TN={m['TN']} | SQL |")
        A(f"| 精确一致率 | **{m['TP'] and (m['klass'].get('agrees', 0) / N * 100):.2f}%** "
          f"= {m['klass'].get('agrees', 0)}/{N} | SQL |")
        A(f"| 二元一致率 | **{(m['TP'] + m['TN']) / N * 100:.2f}%** "
          f"= ({m['TP']}+{m['TN']})/{N} | SQL |")
        A(f"| 漏检率 | **{m['FP'] / (m['FP'] + m['TN']) * 100:.3f}%** "
          f"= {m['FP']}/({m['FP']}+{m['TN']}) | SQL |")
        A(f"| 误拒率 | **{m['FN'] / (m['TP'] + m['FN']) * 100:.3f}%** "
          f"= {m['FN']}/({m['TP']}+{m['FN']}) | SQL |")
        A(f"| klass 分布 | {m['klass']} | SQL |")
        A(f"| `no_lc` | {m['no_lc']} | SQL |")
        A(f"| `false_ac` 按 LC 判定 | {m['false_ac_by_lc']} | SQL |")
        A(f"| `false_wa` 按本地判定 | {m['false_wa_by_local']} | SQL |")
    return "\n".join(L)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--write", action="store_true")
    ap.add_argument("--check", action="store_true")
    a = ap.parse_args()
    body = render()

    if a.check:
        if not STATUS.exists():
            sys.exit(f"{STATUS} 不存在")
        t = STATUS.read_text(encoding="utf-8")
        if BEGIN not in t or END not in t:
            sys.exit(f"{STATUS} 缺少生成标记")
        cur = t.split(BEGIN, 1)[1].split(END, 1)[0].strip()
        if cur != body.strip():
            print("**状态表已过期**（数据变了但 STATUS.md 没重新生成）")
            print("请跑：python -m local.tools.gen_status_table --write")
            sys.exit(1)
        print("状态表与当前数据一致 ✓")
        return

    if a.write:
        STATUS.parent.mkdir(parents=True, exist_ok=True)
        old = STATUS.read_text(encoding="utf-8") if STATUS.exists() else ""
        head = old.split(BEGIN, 1)[0] if BEGIN in old else (
            "# 最终版本状态表（**自动生成，不要手改**）\n\n"
            "> 本表由 `python -m local.tools.gen_status_table --write` 生成。\n"
            "> 手写数字**必然漂移**（用户第 6 条：文档写 2665，实际 2622）——\n"
            "> 所以 `HANDOVER.md` 不写数字，只引用本表；验收脚本用 `--check` 断言它没过期。\n\n")
        tail = ("\n\n" + old.split(END, 1)[1].lstrip("\n")) if END in old else "\n"
        STATUS.write_text(f"{head}{BEGIN}\n{body}\n{END}{tail}", encoding="utf-8")
        print(f"已写入 {STATUS}")
    else:
        print(body)


if __name__ == "__main__":
    main()
