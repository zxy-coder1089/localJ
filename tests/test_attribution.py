# -*- coding: utf-8 -*-
r"""判题基础设施的回归测试（合成提交，不依赖真实模型行为）。

存在的原因
----------
`auto_fuzz` 曾有一个严重错误：生成随机用例后**没有把用例传给 judge_one**。
judge_one 读的是磁盘上的旧语料，脚本却拿旧语料上的失败位置去索引随机用例
——报出的"分歧"基本是随机的。

多语言差分投票、约束检查都拦不住这种错误，因为它们检的是**用例内容**，
而错的是**用例与判定结果的对应关系**。所以这里测的是**归因**。

为什么用合成提交
----------------
若用真实模型的代码，测试结果会依赖它的具体 bug、语料内容、跨用例状态
——实测就踩过这个坑（一个用例单独跑通过、放进批次却失败）。
这里自己写一份**只在一个已知输入上答错**的 C 代码，归因是否正确就变得确定。

用法
----
    python -m local.tests.test_attribution
    python -m local.tests.test_attribution -k attr
"""
from __future__ import annotations

import argparse
import json
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from local.common import KEY_TO_LABEL, TESTCASES_DIR  # noqa: E402
from local.gen_testcases.differential import python_outputs  # noqa: E402
from local.judge import judge_one  # noqa: E402

QID = 2270
LANG = "c"

# 除了 [6,-5] 之外都算对；在 [6,-5] 上故意返回错值。
PLANTED = [99999, -99999]
FAKE_CODE = """int waysToSplitArray(int* nums, int numsSize) {
    if (numsSize == 2 && nums[0] == 99999 && nums[1] == -99999) return 999;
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

DECOYS = [
    {"args": {"nums": [1, 2]}},
    {"args": {"nums": [10, 4]}},
    {"args": {"nums": [2, 3, 1]}},
    {"args": {"nums": [0, 0]}},
    {"args": {"nums": [5, 5, 5]}},
]
PLANTED_CASE = {"args": {"nums": PLANTED}}


def _corpus() -> list[dict]:
    p = TESTCASES_DIR / str(QID) / "cases.json"
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else []


def _with_expected(cases: list[dict]) -> list[dict]:
    """给用例补上参考解算出的期望值（judge_one 要求每个用例带 expected）。"""
    outs = python_outputs(QID, cases, "docker")
    return [dict(c, expected=o) for c, o in zip(cases, outs) if o is not None]


def _write_fake(tmp: Path) -> Path:
    p = tmp / f"{QID}_{KEY_TO_LABEL[LANG]}_1.txt"
    p.write_text(FAKE_CODE, encoding="utf-8")
    return p


def _detect(cf: Path, corpus: list[dict], new_cases: list[dict]) -> dict | None:
    """与 auto_fuzz 里**同一条**归因逻辑：先确认旧语料通过，再判 旧+新。"""
    base = judge_one(cf, "gen", 1000, "docker", 20, cases_override=corpus)
    if base["ac_status"] != "Accepted":
        return {"skipped": "旧语料就不通过", "status": base["ac_status"]}
    allc = corpus + new_cases
    r = judge_one(cf, "gen", 1000, "docker", 20, cases_override=allc)
    if r["ac_status"] == "Accepted":
        return None
    k = r.get("total_correct")
    if not isinstance(k, int) or k < len(corpus) or k - len(corpus) >= len(new_cases):
        return {"skipped": f"失败位置 {k} 不在新用例区间", "status": r["ac_status"]}
    return {"idx": k, "offset": k - len(corpus),
            "case": new_cases[k - len(corpus)], "status": r["ac_status"]}


def test_attribution_exact(tmp: Path) -> None:
    """旧用例全过、新用例里只有第 4 个会失败 —— 必须精确报出 offset=3。"""
    cf = _write_fake(tmp)
    corpus = _with_expected(_corpus())
    batch = _with_expected(DECOYS[:3] + [PLANTED_CASE] + DECOYS[3:])
    want = 3
    got = _detect(cf, corpus, batch)
    assert got is not None, "应当报出分歧，却是 None"
    assert "skipped" not in got, f"被跳过：{got}"
    assert got["offset"] == want, (
        f"归因错误：期望 offset={want}，实际 {got['offset']}")
    assert got["case"]["args"]["nums"] == PLANTED, (
        f"报出的用例不对：{got['case']['args']}")
    print(f"    精确归因 OK：offset={got['offset']} nums={PLANTED}")


def test_no_false_positive(tmp: Path) -> None:
    """全是干扰用例 —— 必须报"无分歧"。"""
    cf = _write_fake(tmp)
    corpus = _with_expected(_corpus())
    got = _detect(cf, corpus, _with_expected(DECOYS))
    assert got is None, f"不该报分歧，却报了 {got}"
    print("    无误报 OK")


def test_baseline_fail_skips(tmp: Path) -> None:
    """旧语料本身不通过时必须**跳过**，不能把失败算到新用例头上。"""
    cf = _write_fake(tmp)
    broken = _with_expected(_corpus() + [PLANTED_CASE])
    got = _detect(cf, broken, _with_expected(DECOYS))
    assert got is not None and "skipped" in got, f"基线失败时应跳过，实际 {got}"
    print(f"    基线失败时跳过 OK：{got['skipped']}")


def test_override_is_effective(tmp: Path) -> None:
    """cases_override 必须真的替换语料 —— 这是归因成立的前提。

    早先的 bug 就是没传它：不传时读磁盘语料，传了才按给定用例判。
    """
    cf = _write_fake(tmp)
    only = _with_expected([PLANTED_CASE])
    r = judge_one(cf, "gen", 1000, "docker", 20, cases_override=only)
    assert r["ac_status"] != "Accepted", "植入的反例应当让这份代码失败"
    # 同一份代码在一条正确的用例上应当通过
    good = _with_expected([DECOYS[1]])
    r2 = judge_one(cf, "gen", 1000, "docker", 20, cases_override=good)
    assert r2["ac_status"] == "Accepted", (
        f"不该失败，实际 {r2['ac_status']}")
    print("    cases_override 生效 OK（反例=失败，正常=通过）")


TESTS = {
    "attr_exact": test_attribution_exact,
    "no_false_positive": test_no_false_positive,
    "baseline_fail_skips": test_baseline_fail_skips,
    "override_effective": test_override_is_effective,
}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("-k", default="", help="只跑名字含此串的测试")
    args = ap.parse_args()

    from local.harness.runner import docker_available
    ok, info = docker_available()
    print(f"docker: {ok} {info}")
    if not ok:
        sys.exit("需要 docker")

    passed = failed = 0
    with tempfile.TemporaryDirectory(prefix="ljtest_") as td:
        tmp = Path(td)
        for name, fn in TESTS.items():
            if args.k and args.k not in name:
                continue
            print(f"\n[{name}]", flush=True)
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
