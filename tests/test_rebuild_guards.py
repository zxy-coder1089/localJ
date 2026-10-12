# -*- coding: utf-8 -*-
r"""D1/D3 的**行为测试**（不是字符串搜索）。

审查代理 B 教的正确做法（我采纳）：**把模块常量指向 `%TEMP%` 副本、在进程内调用
被测函数** —— 确定性、无需 Docker、且不会与被测源码漂移。

覆盖：
  T1  合法用例被非法用例替换，未设 --allow-drop → 拒绝，且**文件字节不变**
  T2  旧非法用例被新合法用例替换 → **通过**（防止"两个方向都拒绝"）
  T3  候选里有非法用例 → 拒绝，且**一个文件都不写**
  T4  候选缺 expected → 拒绝
  T5  条数变化且全部合法 → **真的写进去**（B-102：原代码会 NameError）
  T6  空语料 → 拒绝
"""
from __future__ import annotations

import copy
import json
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace

REPO = Path(r"D:\MCIBench-main")
sys.path.insert(0, str(REPO))

from local.gen_testcases import validate as V  # noqa: E402

QID = 2616
# 题面 `0 <= p <= (nums.length)/2`：len=2 时 p<=1
LEGAL_1 = {"args": {"nums": [10, 20], "p": 1}, "expected": 10, "votes": ["python3"]}
LEGAL_2 = {"args": {"nums": [10, 20], "p": 0}, "expected": 0, "votes": ["python3"]}
ILLEGAL = {"args": {"nums": [10, 20], "p": 9}, "expected": 0, "votes": ["python3"]}

RESULTS: list[tuple[str, bool, str]] = []


def check(name: str, ok: bool, detail: str = "") -> None:
    RESULTS.append((name, bool(ok), detail))
    print(f"  [{'✓' if ok else '✗'}] {name}" + (f"  —— {detail}" if detail else ""))


def run_rebuild(old_cases, new_cases, tmp: Path, extra_args=()):
    """在临时目录里跑一次真正的 rebuild（把模块常量指向副本）。

    返回 (raised, exit_code, 语料文件内容, 各文件字节).
    """
    tdir = tmp / "testcases"
    (tdir / str(QID)).mkdir(parents=True, exist_ok=True)
    cpath = tdir / str(QID) / "cases.json"
    cpath.write_text(json.dumps(old_cases, ensure_ascii=False, indent=1),
                     encoding="utf-8")
    (tdir / str(QID) / "meta.json").write_text(
        json.dumps({"source": "x", "n_cases": len(old_cases)}), encoding="utf-8")

    diff = tmp / "differential.json"
    diff.write_text(json.dumps([{"qid": QID, "ok": True, "cases": new_cases}],
                               ensure_ascii=False), encoding="utf-8")
    # differential 必须比语料新（源新鲜度闸门）
    import os
    import time
    time.sleep(0.02)
    os.utime(diff, None)

    before = {p.name: p.read_bytes() for p in (tdir / str(QID)).iterdir()}

    saved = (V.TESTCASES_DIR, V.REPO_ROOT, V.load_ft_test_qids)
    V.TESTCASES_DIR = tdir
    V.REPO_ROOT = tmp
    V.load_ft_test_qids = lambda: [QID]
    args = SimpleNamespace(allow_stale_source=False, allow_drop=False,
                           strict_unparsed=False, **{})
    for a in extra_args:
        setattr(args, a, True)
    code = 0
    try:
        from unittest.mock import patch
        # Control-flow test only: execution is covered separately.
        with patch.object(V, "validate_expected", return_value={"test_stub": True}), \
             patch("local.gen_testcases.apply_found.verify_candidate", return_value={
                 "planned": 1, "executed": 1, "missing": 0, "judge_error": 0,
                 "broken": 0, "regressed": 0}):
            V.rebuild(diff, True, args)
    except SystemExit as e:
        code = e.code or 0
    except Exception as e:  # noqa: BLE001
        code = -1
        print(f"      （异常 {type(e).__name__}: {e}）")
    finally:
        V.TESTCASES_DIR, V.REPO_ROOT, V.load_ft_test_qids = saved
    after = {p.name: p.read_bytes() for p in (tdir / str(QID)).iterdir()}
    now = json.loads(cpath.read_text(encoding="utf-8")) if cpath.exists() else None
    return code, now, before, after


def main() -> None:
    # T1：合法被非法替换 → 拒绝 + 字节不变
    with tempfile.TemporaryDirectory(prefix="ljd1_") as d:
        tmp = Path(d)
        code, now, before, after = run_rebuild([LEGAL_1], [ILLEGAL], tmp)
        check("T1 合法被非法替换 → 拒绝", code != 0, f"exit={code}")
        check("T1 文件字节不变", before == after,
              "有文件被改" if before != after else "无变化")

    # T2：旧非法被新合法替换 → 通过
    with tempfile.TemporaryDirectory(prefix="ljd1_") as d:
        tmp = Path(d)
        code, now, before, after = run_rebuild([ILLEGAL], [LEGAL_1], tmp)
        check("T2 旧非法→新合法 → 通过", code == 0, f"exit={code}")
        check("T2 且真的写进去了", now == [LEGAL_1], f"{now}")

    # T3：候选含非法 → 一个都不写
    with tempfile.TemporaryDirectory(prefix="ljd1_") as d:
        tmp = Path(d)
        code, now, before, after = run_rebuild([LEGAL_2], [LEGAL_1, ILLEGAL], tmp)
        check("T3 候选含非法 → 拒绝", code != 0, f"exit={code}")
        check("T3 一个文件都不写", before == after)

    # T4：缺 expected → 拒绝
    no_exp = {"args": {"nums": [10, 20], "p": 1}, "expected": None,
              "votes": ["python3"]}
    with tempfile.TemporaryDirectory(prefix="ljd1_") as d:
        tmp = Path(d)
        code, now, before, after = run_rebuild([LEGAL_1], [no_exp], tmp)
        check("T4 缺 expected → 拒绝", code != 0, f"exit={code}")

    # T5：条数变化且全合法 → 真的写进去（B-102 的回归）
    with tempfile.TemporaryDirectory(prefix="ljd1_") as d:
        tmp = Path(d)
        code, now, before, after = run_rebuild([LEGAL_1],
                                               [LEGAL_1, LEGAL_2], tmp)
        check("T5 条数变化且全合法 → 通过（无 NameError）", code == 0,
              f"exit={code}")
        check("T5 且写入了 2 条", isinstance(now, list) and len(now) == 2,
              f"{len(now) if now else 0} 条")

    # T6：空候选 → 该题**被跳过**，旧语料必须保留（不是被清空）
    #
    # 我第一版把期望写成"拒绝（exit != 0）"，那是**错的**：
    # `rebuild` 在源头就 `if not r.get("cases"): skipped; continue`，
    # 空候选**根本不进 corpus** → 该题保留旧语料 ✓ 这本身是安全行为，
    # 正确的验收是"旧语料没被清空"。改成断言这一点。
    with tempfile.TemporaryDirectory(prefix="ljd1_") as d:
        tmp = Path(d)
        code, now, before, after = run_rebuild([LEGAL_1], [], tmp)
        check("T6 空候选 → 旧语料未被清空", now == [LEGAL_1],
              f"现在是 {now}")
        check("T6 且文件字节不变", before == after)

    # T7：**注入反向判断** —— 测试必须能被证伪（规范 8）
    #
    # 做法（审查代理 B 的建议）：不改真文件，而是给**可注入的**闸门函数
    # `validate.would_drop_legal(old, new, qid, check_fn=…)` 传一个反向的
    # check_fn（合法→返回非空），等价于把判断改回 `if not _c_check(...)`。
    # 若此时仍"检出 1 条"，说明测试测不到方向。
    from local.gen_testcases.constraints import check as real_check
    inv = lambda q, c: [] if real_check(q, c) else ["injected-bug"]
    n_ok = len(V.would_drop_legal([LEGAL_1], [ILLEGAL], QID,
                                  check_fn=real_check))
    n_inv = len(V.would_drop_legal([LEGAL_1], [ILLEGAL], QID, check_fn=inv))
    check("T7 正确方向检出 1 条", n_ok == 1, f"{n_ok} 条")
    check("T7 注入反向判断后检不出（测试可被证伪）", n_inv == 0,
          f"{n_inv} 条（若为 1 说明 T1 测不到方向）")

    print()
    p = sum(1 for _, ok, _ in RESULTS if ok)
    f = len(RESULTS) - p
    print(f"=== {p} 通过 / {f} 失败 ===")
    sys.exit(1 if f else 0)


if __name__ == "__main__":
    main()
