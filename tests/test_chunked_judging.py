# -*- coding: utf-8 -*-
r"""分块判题路径的回归测试。

背景
----
语料的用例是作为**源码字面量**嵌进驱动的，所以语料一大驱动就大，编译会 OOM。
于是 `judge.py` 在语料超过 `DRIVER_SIZE_BUDGET` 时把用例切成多块分别判。
但那条路径此前与主路径**不等价**，评审指出了四点，代码里全部确认：

  1. **ASan 确认 pass 被整个跳过** —— ASan 块在主路径末尾，而分块路径已经 return。
     后果：同一份 C/C++ 代码"语料够大就绕过越界检测"。
  2. **耗时/内存只记最后一块** —— `out` 取的是循环里最后一个 `res`。
  3. **每块各自拿到完整超时预算** —— 总时限被放大 len(groups) 倍，
     同一份代码会因分块与否而 TLE/AC 不同。
  4. **每块是独立进程** —— 模型若有全局/静态状态，行为与单进程跑完不同。

1–3 已修；4 无法在不放弃分块的前提下消除，改为在结果里标明
（`_meta.chunk_state_reset`）并保存各块明细（`_meta.chunk_detail`）。

这个测试**强制分块**（临时调小预算）来验证 1–3。
不然当前语料已无题分块（预算提到 6 MB 后），这条路径就没人测了。
"""
from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import local.judge as J  # noqa: E402
from local.common import KEY_TO_LABEL, TESTCASES_DIR, load_reference  # noqa: E402
from local.gen_testcases.differential import chunk_indices  # noqa: E402

QID = 2270          # 语料 4.17 MB，天然会分块
LANG = "cpp"


def _judge(code: str, tmp: Path) -> dict:
    p = tmp / f"{QID}_{KEY_TO_LABEL[LANG]}_1.txt"
    p.write_text(code, encoding="utf-8")
    return J.judge_one(p, "gen", 1000, "docker", 5)


def _cases() -> list[dict]:
    return json.loads((TESTCASES_DIR / str(QID) / "cases.json")
                      .read_text(encoding="utf-8"))


class _SmallBudget:
    """临时把预算调小，强制走分块路径。"""

    def __init__(self, budget: int):
        self.budget = budget

    def __enter__(self):
        self.old = J.DRIVER_SIZE_BUDGET
        J.DRIVER_SIZE_BUDGET = self.budget
        return self

    def __exit__(self, *a):
        J.DRIVER_SIZE_BUDGET = self.old
        return False


def test_chunked_path_is_used() -> None:
    """先确认测试的前提成立：调小预算后确实分块。"""
    cases = _cases()
    groups = chunk_indices(cases, 200_000)
    assert len(groups) > 1, "预算 200 KB 下应当分块"
    print(f"    前提 OK：{len(cases)} 条切成 {len(groups)} 块")


def test_chunked_verdict_matches_unchunked(tmp: Path) -> None:
    """分块与不分块必须给**相同**的判定（参考解应两边都 AC）。"""
    code = load_reference(QID, LANG)
    whole = _judge(code, tmp)
    with _SmallBudget(200_000):
        parts = _judge(code, tmp)
    assert whole["ac_status"] == parts["ac_status"], (
        f"判定不一致：不分块 {whole['ac_status']} vs 分块 {parts['ac_status']}")
    assert whole["state"] == parts["state"] == "SUCCESS", "必要检查未完成，不能视为参考解通过"
    assert parts["_meta"].get("chunks", 1) > 1, "没走分块路径"
    print(f"    判定一致 OK：{whole['ac_status']}（分块 {parts['_meta']['chunks']} 块）")


def test_chunk_meta_recorded(tmp: Path) -> None:
    """各块明细与状态重置标记必须写进结果。"""
    code = load_reference(QID, LANG)
    with _SmallBudget(200_000):
        r = _judge(code, tmp)
    assert r["_meta"].get("chunks", 1) > 1, "没走分块路径"
    detail = r["_meta"].get("chunk_detail")
    assert detail and len(detail) == r["_meta"]["chunks"], (
        f"chunk_detail 缺失或长度不对：{detail}")
    assert r["_meta"].get("chunk_state_reset") is True, "缺少状态重置标记"
    assert all("timeout_s" in c and "runtime_ms" in c for c in detail), \
        f"各块明细字段不全：{detail[0]}"
    print(f"    明细 OK：{len(detail)} 块，"
          f"超时 {[c['timeout_s'] for c in detail]}s")


def test_runtime_is_accumulated(tmp: Path) -> None:
    """耗时必须是**各块之和**，不是最后一块。"""
    code = load_reference(QID, LANG)
    with _SmallBudget(200_000):
        r = _judge(code, tmp)
    detail = r["_meta"]["chunk_detail"]
    s = sum(c["runtime_ms"] for c in detail)
    got = float(r["runtime"].split()[0])
    # 允许四舍五入误差
    assert abs(got - s) <= max(2.0, s * 0.05), (
        f"耗时不是各块之和：记录 {got} ms，各块合计 {s:.1f} ms")
    print(f"    耗时累加 OK：记录 {got:.0f} ms = 各块和 {s:.1f} ms")


def test_timeout_budget_not_multiplied(tmp: Path) -> None:
    """总超时预算不得因分块而放大。

    使用累计实测执行预算后，每块拿到的是总预算减去已测执行时间，所以：
      - 每个授予的预算都 <= 单块预算
      - 授予值是**非递增**的（截止时间在走）
      - 各块实际运行时间之和 <= 单块预算（超时不会攒）
    预算耗尽后不再启动下一块；不足一秒时使用实际剩余预算。

    注意**墙钟**会因分块而变长（每块都要重新编译，实测 12 块共 27.7s）——
    那是开销，不是超时口径，不影响 TLE 判定。
    """
    with _SmallBudget(200_000):
        r = _judge(load_reference(QID, LANG), tmp)
    detail = r["_meta"]["chunk_detail"]
    budget = 5          # _judge 传的 run_timeout_s
    assert len(detail) > 1, "没走分块路径"

    shares = [c["timeout_s"] for c in detail]
    assert all(s <= budget for s in shares), f"有块拿到超过预算的时间：{shares}"
    assert all(a >= b for a, b in zip(shares, shares[1:])), \
        f"授予值不是非递增的（总截止时间模型应如此）：{shares}"

    run_sum = sum(c["runtime_ms"] for c in detail) / 1000.0
    assert run_sum <= budget + 0.5, (
        f"各块运行时间之和 {run_sum:.1f}s 超过单块预算 {budget}s")
    print(f"    预算未放大 OK：授予 {shares[0]}s→{shares[-1]}s（非递增，"
          f"上限 {budget}s），各块运行合计 {run_sum:.2f}s")


OOB_C = """int waysToSplitArray(int* nums, int numsSize) {
    if (nums[-1] == 123456789) return -1;
    long long total = 0;
    for (int i = 0; i < numsSize; i++) total += nums[i];
    long long left = 0; int cnt = 0;
    for (int i = 0; i < numsSize - 1; i++) {
        left += nums[i];
        if (left >= total - left) cnt++;
    }
    return cnt;
}
"""


def test_asan_applies_when_chunked(tmp: Path) -> None:
    """**分块路径也必须跑 ASan 确认** —— 这是评审指出的最严重的一条。

    ASan 块原本在主路径末尾，而分块路径已经 `return out`，于是同一份 C/C++
    代码"语料够大就绕过越界检测"。这里用一个越界读 nums[-1] 的提交验证：
    不分块判 RE，强制分块也必须判 RE（修复前会判 Accepted）。
    """
    p = tmp / f"{QID}_C_1.txt"
    p.write_text(OOB_C, encoding="utf-8")
    whole = J.judge_one(p, "gen", 1000, "docker", 5)
    assert whole["ac_status"] == "Runtime Error", (
        f"不分块时越界读应判 RE，实际 {whole['ac_status']}")
    assert whole["_meta"].get("asan") == "undefined behaviour detected", \
        "不分块时应由 ASan 检出"

    with _SmallBudget(200_000):
        parts = J.judge_one(p, "gen", 1000, "docker", 5)
    assert parts["_meta"].get("chunks", 1) > 1, "没走分块路径"
    assert parts["ac_status"] == "Runtime Error", (
        f"**分块时越界读被漏判**：{parts['ac_status']}（应为 Runtime Error）"
        "—— ASan 确认 pass 没有在分块路径上运行")
    assert parts["_meta"].get("asan") == "undefined behaviour detected", \
        "分块时未由 ASan 检出"
    print(f"    ASan 在分块路径生效 OK：{parts['_meta']['chunks']} 块仍判 RE")


TESTS = {
    "chunked_used": test_chunked_path_is_used,
    "verdict_same": test_chunked_verdict_matches_unchunked,
    "chunk_meta": test_chunk_meta_recorded,
    "runtime_sum": test_runtime_is_accumulated,
    "timeout_budget": test_timeout_budget_not_multiplied,
    "asan_when_chunked": test_asan_applies_when_chunked,
}


def main() -> None:
    from local.harness import runner
    from local.harness.identity import image_digest
    runner.DOCKER_IMAGE = image_digest()
    from local.harness.runner import docker_available
    ok, info = docker_available()
    print(f"docker: {ok} {info}")
    if not ok:
        sys.exit("需要 docker")
    passed = failed = 0
    with tempfile.TemporaryDirectory(prefix="ljchunk_") as td:
        tmp = Path(td)
        for name, fn in TESTS.items():
            print(f"\n[{name}]")
            try:
                fn(tmp) if fn is not test_chunked_path_is_used \
                    else fn()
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
