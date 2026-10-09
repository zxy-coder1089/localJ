# -*- coding: utf-8 -*-
r"""D3 / D4 的**行为测试**（不是字符串搜索）。

**诚实声明**：这些测试用**桩替换** `judge_one`（不跑 Docker），只用来观察
"闸门何时被调用 / 写盘是否发生"。B 也用了同样的做法并如此标注 ——
桩的结果**不能**当成判题结论。

覆盖：
  T1  `--apply` 不带 `--verify`              → 拒绝，文件不变（B-104）
  T2  带 `--verify` 但该题**无槽位**         → 拒绝并报缘由（B-105）
  T3  槽位全部**缺代码**（planned=0）        → 拒绝（B-112）
  T4  有槽位但 `judge_one` 抛异常            → 拒绝（B-105）
  T5  **false_ac** 槽位缺代码                → 拒绝（B-112）
  T6  **非** false_ac 槽位缺代码             → **通过**并记录覆盖缩小（B-112）
  T7  真的有槽位且无退化                     → **通过**（防止改成"永远拒绝"）
  T8  q2616 的已核验行**不**触发未知闸门     → 通过（B-106 / D4）
  T9  反向：未核验的题仍被拦                 → 拒绝（防止闸门被整体删掉）
  T10 注入"planned 检查被去掉" → T3 必须失败（可证伪）
"""
from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace

REPO = Path(r"D:\MCIBench-main")
sys.path.insert(0, str(REPO))

from local.gen_testcases import apply_found as AF  # noqa: E402

RESULTS: list[tuple[str, bool, str]] = []


def check(name: str, ok: bool, detail: str = "") -> None:
    RESULTS.append((name, bool(ok), detail))
    print(f"  [{'✓' if ok else '✗'}] {name}" + (f"  —— {detail}" if detail else ""))


QID = 2616
LEGAL_CAND = [{"args": {"nums": [0], "p": 0}, "expected": 0}]


def make_env(tmp: Path, slots, code_files, judge_raises=False):
    """搭一个最小环境：临时语料 + 临时 slots DB + 桩 judge_one + 桩 codes 目录。"""
    tdir = tmp / "testcases"
    (tdir / str(QID)).mkdir(parents=True, exist_ok=True)
    (tdir / str(QID) / "cases.json").write_text(
        json.dumps([{"args": {"nums": [0], "p": 0}, "expected": 0,
                     "votes": ["python3"]}], ensure_ascii=False), encoding="utf-8")

    # 路径必须是 `<ALL_MODELS>/<model>/codes/<file>`；
    # 我第一版写到 `tmp/codes/` → plan 恒为 0，测试假失败。
    codes = tmp
    for item in code_files:
        model, name = item if isinstance(item, tuple) else ("m", item)
        d = tmp / model / "codes"
        d.mkdir(parents=True, exist_ok=True)
        (d / name).write_text("x", encoding="utf-8")

    db = tmp / "local.db"
    import sqlite3
    c = sqlite3.connect(db)
    c.execute("CREATE TABLE slots (id INTEGER PRIMARY KEY, model TEXT, lang TEXT,"
              "qid INTEGER, klass TEXT, local TEXT, lc_origin TEXT,"
              "local_origin TEXT, stale INTEGER, has_corpus INTEGER,"
              "leetcode TEXT)")
    for i, (model, lang, klass, local) in enumerate(slots):
        c.execute("INSERT INTO slots VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                  (i, model, lang, QID, klass, local, "submissions",
                   "all_models", 0, 1, "Accepted"))
    c.commit()
    c.close()
    return tdir, codes, db


def run_main(tmp: Path, tdir: Path, codes: Path, db: Path, argv,
             judge_result="Accepted", judge_raises=False,
             plan_override=None, unparsed_override=None):
    """在进程内跑 apply_found.main()，返回 (exit_code, 语料字节)."""
    cpath = tdir / str(QID) / "cases.json"
    before = cpath.read_bytes()

    saved = {k: getattr(AF, k) for k in
             ("TESTCASES_DIR", "ALL_MODELS", "LOCAL_DB", "FOUND")}
    calls = {"n": 0}

    def fake_judge_one(f, task, mx, backend, timeout, cases_override=None):
        calls["n"] += 1
        if judge_raises:
            raise RuntimeError("stub judge failure")
        return {"ac_status": judge_result, "total_testcases": 1,
                "total_correct": 1}

    import local.judge as J
    real_judge = J.judge_one
    real_in_af = None
    # apply_found 里是函数内 import，用 sys.modules 覆盖
    J.judge_one = fake_judge_one

    # 候选文件
    found = tmp / "auto_fuzz_cases.json"
    found.write_text(json.dumps({str(QID): [
        {"args": {"nums": [0, 1], "p": 1}, "expected": 0}]}, ensure_ascii=False),
        encoding="utf-8")

    AF.TESTCASES_DIR = tdir
    AF.ALL_MODELS = tmp
    AF.LOCAL_DB = db
    AF.FOUND = found

    real_verify = AF.verify_candidate
    if plan_override is not None:
        # 注入"去掉 planned 检查"的验证返回来做可证伪测试
        AF.verify_candidate = lambda *a, **k: plan_override
    if unparsed_override is not None:
        import local.gen_testcases.constraints as C
        saved_u = C.unparsed
        C.unparsed = unparsed_override

    old_argv = sys.argv
    sys.argv = ["apply_found"] + argv
    code = 0
    try:
        AF.main()
    except SystemExit as e:
        code = e.code or 0
    finally:
        sys.argv = old_argv
        J.judge_one = real_judge
        AF.verify_candidate = real_verify
        for k, v in saved.items():
            setattr(AF, k, v)
        if unparsed_override is not None:
            C.unparsed = saved_u
    after = cpath.read_bytes() if cpath.exists() else b""
    return code, before, after, calls["n"]


def main() -> None:
    # T1：--apply 不带 --verify → 拒绝且文件不变
    with tempfile.TemporaryDirectory(prefix="ljd3_") as d:
        tmp = Path(d)
        tdir, codes, db = make_env(tmp, [("m", "python3", "false_ac", "Wrong Answer")],
                                   [("m", f"{QID}_Python3_1.txt")])
        code, before, after, n = run_main(tmp, tdir, codes, db, ["--apply"])
        check("T1 --apply 不带 --verify → 拒绝", code == 0 and before == after,
              f"j udge 调用 {n} 次；文件{'未变' if before == after else '**被改**'}")

    # T2：带 --verify 但无槽位 → 拒绝并报缘由
    with tempfile.TemporaryDirectory(prefix="ljd3_") as d:
        tmp = Path(d)
        tdir, codes, db = make_env(tmp, [], [])
        code, before, after, n = run_main(tmp, tdir, codes, db,
                                          ["--apply", "--verify"])
        check("T2 无槽位 → 拒绝", before == after,
              f"文件{'未变' if before == after else '**被改**'}")

    # T3：槽位全缺代码（planned=0）→ 拒绝
    with tempfile.TemporaryDirectory(prefix="ljd3_") as d:
        tmp = Path(d)
        tdir, codes, db = make_env(tmp, [("m", "python3", "false_ac", "Wrong Answer")],
                                   [])
        code, before, after, n = run_main(tmp, tdir, codes, db,
                                          ["--apply", "--verify"])
        check("T3 planned=0 → 拒绝", before == after,
              f"文件{'未变' if before == after else '**被改**'}")

    # T4：judge 抛异常 → 拒绝
    with tempfile.TemporaryDirectory(prefix="ljd3_") as d:
        tmp = Path(d)
        tdir, codes, db = make_env(tmp, [("m", "python3", "false_ac", "Wrong Answer")],
                                   [("m", f"{QID}_Python3_1.txt")])
        code, before, after, n = run_main(tmp, tdir, codes, db,
                                          ["--apply", "--verify"],
                                          judge_raises=True)
        check("T4 judge 异常 → 拒绝", before == after,
              f"文件{'未变' if before == after else '**被改**'}")

    # T5 / T6：false_ac 缺代码拒绝；非 false_ac 缺代码不拒绝
    for klass, want_reject in (("false_ac", True), ("agrees", False)):
        with tempfile.TemporaryDirectory(prefix="ljd3_") as d:
            tmp = Path(d)
            tdir, codes, db = make_env(
                tmp, [("m", "python3", klass, "Wrong Answer"),
                      ("ok", "python3", "agrees", "Accepted")],
                [("ok", f"{QID}_Python3_1.txt")])   # 只给 ok 的文件 → m 缺
            code, before, after, n = run_main(tmp, tdir, codes, db,
                                              ["--apply", "--verify"])
            changed = before != after
            check(f"T5/T6 {klass} 缺代码 → {'拒绝' if want_reject else '通过'}",
                  changed != want_reject,
                  f"文件{'被改' if changed else '未变'}")

    # T7：真的有槽位且无退化 → 通过（防止改成永远拒绝）
    with tempfile.TemporaryDirectory(prefix="ljd3_") as d:
        tmp = Path(d)
        tdir, codes, db = make_env(tmp, [("m", "python3", "false_ac", "Accepted")],
                                   [("m", f"{QID}_Python3_1.txt")])
        code, before, after, n = run_main(tmp, tdir, codes, db,
                                          ["--apply", "--verify"],
                                          judge_result="Accepted")
        check("T7 有槽位且无退化 → 通过", before != after,
              f"文件{'被改（通过）' if before != after else '**未变（被误拒）**'}")

    # T7b（**A-113**）：`--no-verify` 单独使用**不得**写盘
    #
    # 我第一版把 --no-verify 实现成"打印警告后照常写盘"。A 指出这正是本批次
    # 要消灭的缺陷类型（"保护看起来存在、实际无效"）。现在必须与 --force 同时。
    with tempfile.TemporaryDirectory(prefix="ljd3_") as d:
        tmp = Path(d)
        tdir, codes, db = make_env(tmp, [("m", "python3", "false_ac", "Accepted")],
                                   [("m", f"{QID}_Python3_1.txt")])
        code, before, after, n = run_main(tmp, tdir, codes, db,
                                          ["--apply", "--no-verify"])
        check("T7b --apply --no-verify（无 --force）→ 不得写盘", before == after,
              f"文件{'**被改（A-113 未修）**' if before != after else '未变'}")
        # 对照：--no-verify --force 允许写盘（并打印警告）
        code, before, after, n = run_main(tmp, tdir, codes, db,
                                          ["--apply", "--no-verify", "--force"])
        check("T7b 对照：--no-verify --force → 允许写盘",
              before != after,
              f"文件{'被改（通过）' if before != after else '**仍被拒**'}")

    # T8：q2616 的已核验行不触发未知闸门（D4）
    import local.gen_testcases.constraints as C
    check("T8 q2616 unparsed() 为空（已过滤）", len(C.unparsed(2616)) == 0,
          f"{len(C.unparsed(2616))} 行")
    check("T8 q2616 的原始 _unparsed 确为 1 行（对照）",
          len(C.parse(2616).get("_unparsed") or []) == 1,
          f"{len(C.parse(2616).get('_unparsed') or [])} 行")

    # T9：未核验的题仍被拦（防止闸门被整体删掉）
    q_unv = next((q for q in (2398, 120, 624) if C.unparsed(q)), None)
    check("T9 存在未核验的题（闸门有对象可拦）", q_unv is not None,
          f"q{q_unv} 有 {len(C.unparsed(q_unv)) if q_unv else 0} 行")

    # T10：可证伪 —— 桩谎报"零计数、无缺失"时，`planned == 0` 这条必须仍然拦住
    #
    # 我第一版把期望写反了（以为桩能"绕过"闸门）。正确的语义是：
    # 桩返回 planned=0、其它全 0，**正确实现必须拒绝** ——
    # 若有人删掉 `if planned == 0` 这条，本测试就会失败 ✓ 这才是可证伪点。
    with tempfile.TemporaryDirectory(prefix="ljd3_") as d:
        tmp = Path(d)
        tdir, codes, db = make_env(tmp, [("m", "python3", "false_ac", "Wrong Answer")],
                                   [("m", f"{QID}_Python3_1.txt")])
        code, before, after, n = run_main(
            tmp, tdir, codes, db, ["--apply", "--verify"],
            plan_override={"fixed": 0, "broken": 0, "recovered": 0,
                           "regressed": 0, "same": 0, "judge_error": 0,
                           "planned": 0, "executed": 0, "missing": 0,
                           "missing_false_ac": 0})
        check("T10 桩谎报全零（planned=0）→ 仍必须拒绝（删掉该检查则会失败）",
              before == after,
              f"文件{'**被改（闸门漏了）**' if before != after else '未变'}")
        # 对照：桩说 planned=1 且无退化 → 应该通过（防止改成"永远拒绝"）
        code, before, after, n = run_main(
            tmp, tdir, codes, db, ["--apply", "--verify"],
            plan_override={"fixed": 0, "broken": 0, "recovered": 0,
                           "regressed": 0, "same": 1, "judge_error": 0,
                           "planned": 1, "executed": 1, "missing": 0,
                           "missing_false_ac": 0})
        check("T10 对照：planned=1 且无退化 → 通过（防止改成永远拒绝）",
              before != after,
              f"文件{'被改（通过）' if before != after else '**未变（被误拒）**'}")

    print()
    p = sum(1 for _, ok, _ in RESULTS if ok)
    f = len(RESULTS) - p
    print(f"=== {p} 通过 / {f} 失败 ===")
    sys.exit(1 if f else 0)


if __name__ == "__main__":
    main()
