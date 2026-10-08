# -*- coding: utf-8 -*-
r"""「程序没跑完不能判通过」的回归测试。

背景
----
`map_status` 原来只看退出码：

    if run_rc == 0:
        return "Accepted", None

驱动的用例循环若被用户代码打断（`exit(0)`、提前 `return` 出 main），
进程同样以 0 退出，但**一个用例都没验证过**。实测 q922 的提交写成

    int* sortArrayByParityII(int* nums, int numsSize, int* returnSize) {
        exit(0);
    }

（不产出任何答案、26 条用例一条没跑）曾被判 **Accepted 26/26**。

修复后 AC 必须同时满足：退出码 0 **且** 驱动打印了完成标记 "OK"（取最后一行）。
判 Runtime Error 而非 Wrong Answer —— 与 LeetCode 一致：它的 runner 拿不到
返回值，属于运行异常。

这里用**合成提交**测，不依赖真实模型：
  - 中途 exit(0)          -> 必须非 Accepted
  - 提前 return 不填结果   -> 必须非 Accepted
  - 参考解                 -> 必须 Accepted（防止修过头）
"""
from __future__ import annotations

import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from local.common import KEY_TO_LABEL, load_reference  # noqa: E402
from local.judge import judge_one  # noqa: E402

QID = 922
LANG = "c"

EXIT_MIDWAY = """#include <stdlib.h>
int* sortArrayByParityII(int* nums, int numsSize, int* returnSize) {
    exit(0);
}
"""
RETURN_EARLY = """int* sortArrayByParityII(int* nums, int numsSize, int* returnSize) {
    return nums;
}
"""


def _judge(code: str, tmp: Path) -> dict:
    p = tmp / f"{QID}_{KEY_TO_LABEL[LANG]}_1.txt"
    p.write_text(code, encoding="utf-8")
    return judge_one(p, "gen", 1000, "docker", 20)


def test_exit_midway_not_accepted(tmp: Path) -> None:
    r = _judge(EXIT_MIDWAY, tmp)
    assert r["ac_status"] != "Accepted", (
        f"中途 exit(0) 不该判 Accepted，实际 {r['ac_status']} "
        f"({r.get('total_correct')}/{r.get('total_testcases')})")
    print(f"    中途 exit(0) -> {r['ac_status']} OK")


def test_return_early_not_accepted(tmp: Path) -> None:
    r = _judge(RETURN_EARLY, tmp)
    assert r["ac_status"] != "Accepted", (
        f"提前 return 不该判 Accepted，实际 {r['ac_status']}")
    print(f"    提前 return -> {r['ac_status']} OK")


def test_reference_still_accepted(tmp: Path) -> None:
    """防止修过头：参考解必须仍然 Accepted。"""
    code = load_reference(QID, LANG)
    assert code, "取不到参考解"
    r = _judge(code, tmp)
    assert r["ac_status"] == "Accepted", (
        f"参考解必须 Accepted，实际 {r['ac_status']} "
        f"({r.get('total_correct')}/{r.get('total_testcases')})")
    print(f"    参考解 -> Accepted {r.get('total_correct')}/"
          f"{r.get('total_testcases')} OK")


TESTS = {
    "exit_midway": test_exit_midway_not_accepted,
    "return_early": test_return_early_not_accepted,
    "reference_ok": test_reference_still_accepted,
}


def main() -> None:
    from local.harness.runner import docker_available
    ok, info = docker_available()
    print(f"docker: {ok} {info}")
    if not ok:
        sys.exit("需要 docker")
    passed = failed = 0
    with tempfile.TemporaryDirectory(prefix="ljearly_") as td:
        tmp = Path(td)
        for name, fn in TESTS.items():
            print(f"\n[{name}]")
            try:
                fn(tmp)
                passed += 1
            except AssertionError as e:
                print(f"    **失败**：{e}")
                failed += 1
            except Exception as e:  # noqa: BLE001
                print(f"    **异常**：{type(e).__name__}: {e}")
                failed += 1
    print(f"\n=== {passed} 通过 / {failed} 失败 ===")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
