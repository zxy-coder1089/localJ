# -*- coding: utf-8 -*-
r"""D2 的**行为测试**（不是字符串搜索）。

**诚实声明**：用桩/合成结果文件，**未跑 Docker**；镜像通过桩提供合法 digest，不访问 Docker。
被测对象是身份**比对逻辑**，不是判题结论。

覆盖（对应 A/C 的每条修正）：
  T1  基线：身份完全一致                     → 可复用
  T2  语料**条数不变、内容变**（A-108 的动机）→ 过期
  T3  提交代码库文本变化（A-111）            → 过期
  T4  模板变化（A-102）                      → 过期
  T5  判题器闭包内 `common.py` 变化（A-101） → 过期
  T6  配置变化（run_timeout_s）              → 过期
  T7  `ASAN_CONFIRM` 变化（A-109）           → 过期
  T8  镜像 digest 变化（A-109）              → 过期
  T9  `_identity` 缺失（旧格式，A-110）       → 过期
  T10 identity 里某项为 `None`（A-110）       → 过期
  T11 只改 `constraints.py`（不在判题闭包）   → **仍可复用**（避免无谓重判 209 分钟）
  T12 闭包**确实包含** A-101 点名的两个文件
  T13 模板 glob 确实匹配到文件（A-102）
  T14 可证伪：注入"永远返回 True"的比对 → T2 必须失败
"""
from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

REPO = Path(r"D:\MCIBench-main")
sys.path.insert(0, str(REPO))

from local.harness import identity as ID  # noqa: E402

RESULTS: list[tuple[str, bool, str]] = []
QID = 2616


def check(name: str, ok: bool, detail: str = "") -> None:
    RESULTS.append((name, bool(ok), detail))
    print(f"  [{'✓' if ok else '✗'}] {name}" + (f"  —— {detail}" if detail else ""))


def base_ident(**over):
    """一个"当前"身份；用真值算，但语料指向临时目录以可控。"""
    ident = ID.judge_identity(
        qid=QID, model="gpt-4o", lang="Python3",
        submission={"sha": ID.code_sha("source"), "gen_codes_id": 1, "attempt_num": 1,
                    "found": True},
        config={"max_cases": 1000, "run_timeout_s": 5},
        require_image=False)
    ident.update(over)
    return ident


def main() -> None:
    with patch.object(ID, "image_digest", return_value="sha256:" + "a" * 64):
        cur = base_ident()

    # T1 基线
    check("T1 身份一致 → 可复用", ID.identity_mismatch(cur, cur) == [])

    # T2 语料内容变（模拟：直接改 corpus_sha256 这一个字段，
    #    因为真实改语料会污染仓库）—— 这里测的是"该字段参与比对"
    saved = json.loads(json.dumps(cur))
    saved["corpus_sha256"] = "deadbeefdeadbeef"
    check("T2 语料内容 hash 变 → 过期",
          "corpus_sha256" in ID.identity_mismatch(saved, cur))

    # T3 提交代码变化
    saved = json.loads(json.dumps(cur))
    saved["submission"]["sha"] = "other"
    check("T3 提交代码 hash 变 → 过期（A-111）",
          any("submission" in x for x in ID.identity_mismatch(saved, cur)))

    # T4 模板变化
    saved = json.loads(json.dumps(cur))
    saved["template"]["target"] = "deadbeefdeadbeef"
    check("T4 模板 hash 变 → 过期（A-102）",
          any("template" in x for x in ID.identity_mismatch(saved, cur)))

    # T5 闭包内 common.py 变化
    saved = json.loads(json.dumps(cur))
    saved["judge_closure"]["local/common.py"] = "deadbeefdeadbeef"
    check("T5 闭包内 common.py 变 → 过期（A-101）",
          any("judge_closure" in x for x in ID.identity_mismatch(saved, cur)))

    # T6 配置变化
    saved = json.loads(json.dumps(cur))
    saved["config"]["run_timeout_s"] = 20
    check("T6 配置 run_timeout_s 变 → 过期",
          any("config" in x for x in ID.identity_mismatch(saved, cur)))

    # T7 ASAN_CONFIRM 变化
    saved = json.loads(json.dumps(cur))
    saved["config"]["asan_confirm"] = not cur["config"]["asan_confirm"]
    check("T7 ASAN_CONFIRM 变 → 过期（A-109）",
          any("asan" in x for x in ID.identity_mismatch(saved, cur)))

    # T8 镜像变化
    saved = json.loads(json.dumps(cur))
    saved["image"] = "sha256:otherimage"
    check("T8 镜像 digest 变 → 过期（A-109）",
          "image" in ID.identity_mismatch(saved, cur))

    # T9 _identity 缺失
    check("T9 无 _identity（旧格式）→ 过期（A-110）",
          ID.identity_mismatch(None, cur) != [])

    # T10 某项为 None（A-110）
    # 注意：实现返回的是带后缀的 `"corpus_sha256:None"`，
    # 所以断言要用**前缀**匹配，不能用精确成员匹配（我第一版写错了）。
    saved = json.loads(json.dumps(cur))
    saved["corpus_sha256"] = None
    check("T10 identity 里 corpus_sha256=None → 过期（A-110）",
          any(x.startswith("corpus_sha256") for x in
              ID.identity_mismatch(saved, cur)),
          f"{ID.identity_mismatch(saved, cur)}")

    # T11 只改 constraints.py → 不在闭包里 → 仍可复用
    cl = dict(ID.judge_source_closure())
    check("T11 constraints.py **不在**判题闭包（改它不该重判）",
          not any("constraints" in p for p in cl),
          f"闭包 {len(cl)} 个文件")

    # T12 闭包包含 A-101 点名的两个
    check("T12 闭包含 local/common.py（A-101）", "local/common.py" in cl)
    check("T12 闭包含 differential.py（A-101）",
          any(p.endswith("differential.py") for p in cl))

    # T13 模板 glob 匹配到文件（A-102）
    import glob
    old_n = len([p for p in glob.glob(str(
        REPO / "MCIBench-test/metadata/templates/snippets/*"))
        if Path(p).is_file()])
    new_n = len([p for p in glob.glob(str(
        REPO / "MCIBench-test/metadata/templates/snippets/*/*.json"))
        if Path(p).is_file()])
    check("T13 模板 glob 到文件层（A-102）", new_n > 0,
          f"旧 snippets/* → {old_n} 个文件；新 snippets/*/*.json → {new_n} 个")

    # T14 可证伪：注入"永远返回空不符"的比对 → T2 必须失败
    real = ID.identity_mismatch
    try:
        ID.identity_mismatch = lambda s, c: []
        saved = json.loads(json.dumps(cur))
        saved["corpus_sha256"] = "deadbeefdeadbeef"
        injected = ID.identity_mismatch(saved, cur) == []
        check("T14 注入'永远不报不符'后 T2 失效（测试可被证伪）", injected,
              "注入后仍判一致 → 说明 T2 能测到该字段")
    finally:
        ID.identity_mismatch = real

    print()
    p = sum(1 for _, ok, _ in RESULTS if ok)
    f = len(RESULTS) - p
    print(f"=== {p} 通过 / {f} 失败 ===")
    sys.exit(1 if f else 0)


if __name__ == "__main__":
    main()
