# -*- coding: utf-8 -*-
r"""A-001 的回归测试：**完成判定只看退出码 42**，不看 stdout。

背景
----
原先 `map_status` 判 Accepted 的条件是「退出码 0 且 stdout 最后一行 == "OK"」。
提交与驱动**同进程**，所以提交自己 `print("OK"); exit(0)` 就能在**零用例验证**的
情况下拿到 Accepted —— 审查代理 A 实测 T4，主代理复现 `Accepted 1/1`。
当时注释里写的"取最后一行避免用户代码自己打印 OK"是错的：那只防住"中途打印"，
防不住"把 OK 当最后一行"。

现在：驱动跑完全部用例后以**约定退出码 42** 退出；`map_status` 只认 `rc == 42`；
退出码 0（程序正常结束但没跑完）落回 Runtime Error。

覆盖三件事
----------
1. **正向**：8 种语言的参考解都真的以 42 退出（验证 42 能透出
   `docker run` → `exec /usr/bin/time -v` → 程序这条链路；主代理曾把这条列为
   不确定处，实测 8/8 通过）
2. **负向**：伪造完成（打印驱动标记后 exit(0)）必须**不再是 AC**
3. **反向**：提前 exit(0)（不含标记）也必须是 RE，不能被当成"正常结束"

用法
----
    python -m local.tests.test_completion_signal
"""
from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from local.common import (KEY_TO_LABEL, TESTCASES_DIR,  # noqa: E402
                          load_reference, load_snippet)
from local.harness.render import (extract_plain_entry,  # noqa: E402
                                  render_plain_driver)
from local.harness.runner import RC_DONE, run_submission  # noqa: E402
from local.harness.typespec import parse_python_snippet  # noqa: E402

QID = 922
LANGS = ["python3", "c", "cpp", "java", "csharp", "golang", "rust", "javascript"]


def _cases() -> list[dict]:
    return json.loads((TESTCASES_DIR / str(QID) / "cases.json")
                      .read_text(encoding="utf-8"))


def _run(lang: str, code: str) -> tuple[str, int]:
    sig = parse_python_snippet(load_snippet(QID, "python3"))
    entry = extract_plain_entry(lang, load_snippet(QID, lang))
    cases = _cases()
    drv = render_plain_driver(lang, sig, entry, cases, code, QID)
    r = run_submission(lang, drv, limit=len(cases), backend="docker",
                       run_timeout_s=20)
    return r.status, r.exit_code


def test_all_languages_exit_42() -> None:
    """正向：8 种语言的参考解都必须以 42 退出（42 要能透出容器）。"""
    bad = []
    for lang in LANGS:
        st, rc = _run(lang, load_reference(QID, lang))
        if st != "Accepted" or rc != RC_DONE:
            bad.append((lang, st, rc))
    assert not bad, (
        f"这些语言没有以 {RC_DONE} 退出：{bad}\n"
        "说明完成标记在链路上丢失（docker run / time / 程序本身）")
    print(f"    8/8 语言以 rc={RC_DONE} 退出且 Accepted OK")


def test_forged_completion_blocked() -> None:
    """负向：打印驱动标记后 exit(0) 必须**不再是 Accepted**。

    python3 版复现的是审查代理 A 的 T4；javascript/golang 是主代理补的语言覆盖。
    """
    forged = {
        "python3": ('import sys\n'
                    'class Solution:\n'
                    '    def sortArrayByParityII(self, nums):\n'
                    '        print("OK")\n'
                    '        sys.exit(0)\n'),
        "javascript": ('var sortArrayByParityII = function(nums) {\n'
                       '    console.log("OK"); process.exit(0);\n};\n'),
    }
    for lang, code in forged.items():
        st, rc = _run(lang, code)
        assert st != "Accepted", (
            f"**{lang} 的伪造完成仍被判 Accepted**（rc={rc}）—— "
            f"完成判定又回到了可伪造的通道")
    print(f"    伪造完成被挡住 OK：{list(forged)}")


def test_plain_early_exit_is_re() -> None:
    """反向：提前 exit(0)（不含任何标记）必须是 Runtime Error。

    退出码 0 现在表示"程序正常结束但驱动没跑完"，不能算通过。
    """
    code = ('import sys\n'
            'class Solution:\n'
            '    def sortArrayByParityII(self, nums):\n'
            '        sys.exit(0)\n')
    st, rc = _run("python3", code)
    assert st == "Runtime Error", (
        f"提前 exit(0) 应为 Runtime Error，实际 {st}（rc={rc}）")
    print(f"    提前 exit(0) -> Runtime Error OK（rc={rc}）")


TESTS = {
    "exit_42_all_langs": test_all_languages_exit_42,
    "forged_blocked": test_forged_completion_blocked,
    "early_exit_re": test_plain_early_exit_is_re,
}


def main() -> None:
    from local.harness.runner import docker_available
    ok, info = docker_available()
    print(f"docker: {ok} {info}   RC_DONE={RC_DONE}")
    if not ok:
        sys.exit("需要 docker")
    passed = failed = 0
    with tempfile.TemporaryDirectory(prefix="ljrc_"):
        for name, fn in TESTS.items():
            print(f"\n[{name}]")
            try:
                fn()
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
