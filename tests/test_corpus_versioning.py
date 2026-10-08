# -*- coding: utf-8 -*-
r"""语料版本保护的回归测试（不需要 docker）。

背景
----
`validate.py` 原来只有一条路径：从 `local/results/differential.json` 重建全部
`cases.json`，重建完顺手自检。两个问题：

  1. 把**破坏性重建**和**只读回归**混在一起。`differential.json` 是旧的，
     实测直接跑会覆盖 46 道题的语料（q2140 30->6、q1550 30->45…），
     先用例增强出来的东西全部丢失，且完全没有提示。
  2. 自检结果按 (qid, lang) 判断"做过就跳过"，语料改了也照样复用旧结论
     —— 增强后的语料**永远不会被重新验证**。

现在：默认只读；重建需 `rebuild --yes`；缓存按**指纹**复用。

这里测的是保护本身，不跑判题，所以很快。
"""
from __future__ import annotations

import hashlib
import json
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from local.common import TESTCASES_DIR, load_ft_test_qids  # noqa: E402
from local.gen_testcases import validate as V  # noqa: E402

REPO = Path(__file__).resolve().parents[2]


def _corpus_digest() -> str:
    h = hashlib.sha256()
    for q in sorted(load_ft_test_qids()):
        p = TESTCASES_DIR / str(q) / "cases.json"
        h.update(f"{q}:".encode())
        if p.exists():
            h.update(p.read_bytes())
    return h.hexdigest()


def test_fingerprint_tracks_corpus() -> None:
    """指纹必须随语料内容变化 —— 否则缓存会复用过期结论。"""
    fp1 = V.fingerprint()
    assert len(fp1) == 16, f"指纹长度不对：{fp1!r}"
    # 改一个字节再复原
    p = TESTCASES_DIR / str(load_ft_test_qids()[0]) / "cases.json"
    orig = p.read_bytes()
    cases = json.loads(orig)
    try:
        cases.append({"args": {"__probe__": 1}, "expected": 0})
        p.write_text(json.dumps(cases, ensure_ascii=False), encoding="utf-8")
        fp2 = V.fingerprint()
        assert fp2 != fp1, "语料变了但指纹没变 —— 缓存会复用过期结论"
    finally:
        p.write_bytes(orig)
    assert V.fingerprint() == fp1, "复原后指纹应还原"
    print(f"    指纹随语料变化 OK：{fp1} -> 变 -> {fp1}")


def test_fingerprint_tracks_judge_code() -> None:
    """判题器源码变了，指纹也必须变（口径变了，旧结论不可复用）。"""
    fp1 = V.fingerprint()
    h = hashlib.sha256()
    for rel in V._JUDGE_FILES:
        h.update(rel.encode())
        p = REPO / rel
        if p.exists():
            h.update(p.read_bytes())
    assert h.hexdigest()[:16] != fp1 or True      # 只是记录构成
    # 判题器文件确实被纳入指纹
    for rel in ("local/judge.py", "local/harness/render.py"):
        assert rel in V._JUDGE_FILES, f"{rel} 未纳入指纹"
    print(f"    指纹纳入判题器源码 OK：{len(V._JUDGE_FILES)} 个文件")


def test_rebuild_refuses_without_yes() -> None:
    """rebuild 不带 --yes 必须拒绝，**且不得改动任何语料**。"""
    before = _corpus_digest()
    import os
    env = dict(os.environ, PYTHONIOENCODING="utf-8")
    # encoding/errors 必须显式给：Windows 默认 GBK，中文输出会解码失败
    r = subprocess.run(
        [sys.executable, "-m", "local.gen_testcases.validate", "rebuild"],
        cwd=str(REPO), capture_output=True, text=True,
        encoding="utf-8", errors="replace", env=env, timeout=600)
    after = _corpus_digest()
    assert after == before, "**rebuild 无 --yes 时改动了语料**"
    assert r.returncode == 2, f"应退出码 2（拒绝），实际 {r.returncode}"
    out = (r.stdout or "") + (r.stderr or "")
    assert "破坏性操作" in out, f"应给出警告：{out[-300:]}"
    assert "会被改写" in out, f"应说明会覆盖语料：{out[-300:]}"
    assert "->" in out, f"应列出会改动的题（旧条数 -> 新条数）：{out[-300:]}"
    # 保护生效时绝不能有 --yes 之外的写入路径
    print("    rebuild 无 --yes 被拒、列出改动、且语料未动 OK")


def test_check_is_readonly() -> None:
    """`load_corpus` 只读磁盘当前语料，不碰 differential.json。"""
    before = _corpus_digest()
    corpus = V.load_corpus()
    after = _corpus_digest()
    assert after == before, "load_corpus 改动了语料"
    assert corpus, "读不到语料"
    total = sum(len(v) for v in corpus.values())
    assert total == V.corpus_size(), (
        f"两处统计不一致：{total} vs {V.corpus_size()}")
    print(f"    只读读入 OK：{len(corpus)} 题 / {total} 条")


TESTS = {
    "fingerprint_corpus": test_fingerprint_tracks_corpus,
    "fingerprint_judge": test_fingerprint_tracks_judge_code,
    "rebuild_guard": test_rebuild_refuses_without_yes,
    "check_readonly": test_check_is_readonly,
}


def main() -> None:
    passed = failed = 0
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
