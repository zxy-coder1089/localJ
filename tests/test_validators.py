# -*- coding: utf-8 -*-
r"""「任意合法答案」校验器的测试。

每个 checker 都配两类用例
------------------------
  1. **多种合法答案** —— 与语料里的参考答案不同，但题面明确允许
     （这正是修复前被判 WA 的那类）
  2. **接近正确但不合法** —— 只差一点，必须被拒
     （只测"接受合法"会漏掉"什么都接受"的退化校验器）

做法：造一份**固定返回某个答案**的 Python 提交，用单条用例去判。
这样测的是校验器本身，与模型行为、语料内容都无关。

用法
----
    python -m local.tests.test_validators
    python -m local.tests.test_validators -k q922
"""
from __future__ import annotations

import argparse
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from local.judge import judge_one  # noqa: E402

# (题号, 方法名, 参数名列表, 用例 args, 答案字面量, 期望合法?, 说明)
CASES: list[tuple] = [
    # ---------------- q922 sortArrayByParityII ----------------
    # 输入 [2,3,6,7]：参考答案是 [2,3,6,7]
    (922, "sortArrayByParityII", ["nums"], {"nums": [2, 3, 6, 7]},
     [6, 7, 2, 3], True, "题面允许任意合法数组；这是修复前被判 WA 的那个"),
    (922, "sortArrayByParityII", ["nums"], {"nums": [2, 3, 6, 7]},
     [2, 3, 6, 7], True, "参考答案本身"),
    (922, "sortArrayByParityII", ["nums"], {"nums": [2, 3, 6, 7]},
     [6, 3, 2, 7], True, "另一种合法排布"),
    (922, "sortArrayByParityII", ["nums"], {"nums": [2, 3, 6, 7]},
     [3, 2, 6, 7], False, "下标 0 放了奇数 —— 位置奇偶不满足"),
    (922, "sortArrayByParityII", ["nums"], {"nums": [2, 3, 6, 7]},
     [2, 3, 6], False, "长度不对"),
    (922, "sortArrayByParityII", ["nums"], {"nums": [2, 3, 6, 7]},
     [2, 3, 6, 8], False, "不是输入的重排（8 不在输入里）"),
    (922, "sortArrayByParityII", ["nums"], {"nums": [2, 3, 6, 7]},
     [0, 3, 6, 7], False, "改了元素值（0 不在输入里）"),

    # ---------------- q1317 getNoZeroIntegers ----------------
    # 输入 101：参考答案是 [2,99]
    (1317, "getNoZeroIntegers", ["n"], {"n": 101},
     [99, 2], True, "题面允许任意顺序；这是修复前被判 WA 的那个"),
    (1317, "getNoZeroIntegers", ["n"], {"n": 101},
     [2, 99], True, "参考答案本身"),
    (1317, "getNoZeroIntegers", ["n"], {"n": 101},
     [11, 90], False, "90 含 0，不是 No-Zero 整数"),
    (1317, "getNoZeroIntegers", ["n"], {"n": 101},
     [1, 100], False, "100 含 0"),
    (1317, "getNoZeroIntegers", ["n"], {"n": 101},
     [50, 51], False, "50 含 0"),
    (1317, "getNoZeroIntegers", ["n"], {"n": 101},
     [1, 99], False, "两数之和是 100，不是 101"),
    (1317, "getNoZeroIntegers", ["n"], {"n": 101},
     [2, 99, 0], False, "长度不是 2"),
    (1317, "getNoZeroIntegers", ["n"], {"n": 101},
     [0, 101], False, "0 不是正整数"),

    # ---------------- q2610 findMatrix ----------------
    # 输入 [1,3,4,1,2,3,1]：要求每行内元素互异，整体是输入的重排
    (2610, "findMatrix", ["nums"], {"nums": [1, 3, 4, 1, 2, 3, 1]},
     [[1, 3, 4, 2], [1, 3], [1]], True, "一种合法分组"),
    (2610, "findMatrix", ["nums"], {"nums": [1, 3, 4, 1, 2, 3, 1]},
     [[1, 2, 3, 4], [1, 3], [1]], True, "另一种合法分组（行内顺序不同）"),
    (2610, "findMatrix", ["nums"], {"nums": [1, 3, 4, 1, 2, 3, 1]},
     [[1], [1, 3], [1, 2, 3, 4]], True, "行序不同也合法"),
    # **行数太多** —— 题面第三个条件："行数应最少"（= 元素最大出现次数）。
    # 这一条第一版校验器漏了，实测导致 q2610 有 6 个槽位从 agrees 变成 false_ac。
    # 我的测试当时只测了"元素不对/行内重复"，恰好没覆盖这一类 —— 补上。
    (2610, "findMatrix", ["nums"], {"nums": [1, 3, 4, 1, 2, 3, 1]},
     [[1, 3], [1, 3], [1, 4], [2]], False,
     "多重集对、行内也互异，但 4 行 > 最少 3 行（1 出现 3 次）"),
    (2610, "findMatrix", ["nums"], {"nums": [1, 3, 4, 1, 2, 3, 1]},
     [[1], [3], [4], [1], [2], [3], [1]], False, "7 行，远多于最少 3 行"),
    (2610, "findMatrix", ["nums"], {"nums": [1, 2, 3, 4]},
     [[1, 2, 3, 4]], True, "全互异时 1 行就是最少"),
    (2610, "findMatrix", ["nums"], {"nums": [1, 2, 3, 4]},
     [[1, 2], [3, 4]], False, "全互异时拆成 2 行 —— 行数不是最少"),
    (2610, "findMatrix", ["nums"], {"nums": [1, 3, 4, 1, 2, 3, 1]},
     [[1, 1, 3, 4, 2], [3], [1]], False, "首行有重复的 1"),
    (2610, "findMatrix", ["nums"], {"nums": [1, 3, 4, 1, 2, 3, 1]},
     [[1, 3, 4, 2], [1, 3]], False, "元素少了（不是重排）"),
    (2610, "findMatrix", ["nums"], {"nums": [1, 3, 4, 1, 2, 3, 1]},
     [[1, 3, 4, 2], [1, 3], [1], [9]], False, "多出输入里没有的 9"),

    # ---------------- q1304 sumZero（已有校验器，一并回归）----------------
    (1304, "sumZero", ["n"], {"n": 3},
     [-1, 1, 0], True, "题面允许任意数组；修复前被判 WA"),
    (1304, "sumZero", ["n"], {"n": 3},
     [1, -1, 0], True, "参考答案本身"),
    (1304, "sumZero", ["n"], {"n": 3},
     [1, 2, 3], False, "和不为 0"),
    (1304, "sumZero", ["n"], {"n": 3},
     [1, 1, -2], False, "有重复元素"),
    (1304, "sumZero", ["n"], {"n": 3},
     [0, 0, 0], False, "和为 0 但有重复"),
]


def _submission(method: str, params: list[str], answer) -> str:
    """固定返回 answer 的 Python 提交。"""
    return (
        "class Solution:\n"
        f"    def {method}(self, {', '.join(params)}):\n"
        f"        return {answer!r}\n"
    )


def _judge(tmp: Path, qid: int, code: str, case: dict) -> tuple[str, str]:
    # 文件名用**标签**（Python3），不是语言键（python3）——parse_code_filename 认标签。
    p = tmp / f"{qid}_Python3_1.txt"
    p.write_text(code, encoding="utf-8")
    r = judge_one(p, "gen", 1000, "docker", 20, cases_override=[case])
    return r["ac_status"], (r["_meta"].get("error") or "")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("-k", default="")
    args = ap.parse_args()

    from local.harness.runner import docker_available
    ok, info = docker_available()
    print(f"docker: {ok} {info}")
    if not ok:
        sys.exit("需要 docker")

    # expected 必须由**参考解**算出：驱动渲染期望值时要按返回类型生成字面量，
    # 随手给个 0（而方法返回 List[int]）会让驱动渲染失败、报成 Compile Error。
    # 校验器本身不比对 expected，但驱动仍会生成它。
    from local.gen_testcases.differential import python_outputs

    passed = failed = 0
    with tempfile.TemporaryDirectory(prefix="ljval_") as td:
        tmp = Path(td)
        cur = None
        for qid, method, params, case_args, answer, want_ok, why in CASES:
            if args.k and args.k not in f"q{qid}":
                continue
            if qid != cur:
                print(f"\n===== q{qid} =====")
                cur = qid
            outs = python_outputs(qid, [{"args": case_args}], "docker")
            exp = outs[0] if outs else None
            if exp is None:
                print(f"  ? 参考解算不出期望，跳过：{case_args}")
                continue
            st, err = _judge(tmp, qid, _submission(method, params, answer),
                             {"args": case_args, "expected": exp})
            got_ok = st == "Accepted"
            mark = "✓" if got_ok == want_ok else "✗"
            if got_ok == want_ok:
                passed += 1
            else:
                failed += 1
            kind = "合法" if want_ok else "非法"
            print(f"  {mark} 期望{kind} 实际{st:<14} {str(answer):<28} {why}")
            if mark == "✗":
                print(f"       驱动错误: {err[:260]}")
    print(f"\n=== {passed} 通过 / {failed} 失败 ===")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
