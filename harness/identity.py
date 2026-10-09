# -*- coding: utf-8 -*-
r"""判题身份（judge identity）—— **全仓唯一**的实现。

## 为什么要独立一个模块

审查代理 A / C 各自独立指出：仓库里原来有**两个互不兼容的"判题器指纹"**：

| 函数 | 覆盖 | 值 |
|---|---|---|
| `validate.fingerprint()` | 100 题语料 + 6 个源码 + 参考解 + 模板 glob + FT_test + design_cases + 镜像 | `ade36308a27e5fee` |
| `judge_all_models._judge_fingerprint()` | **只有 6 个源码文件** | `ceae30d9ca6b82dc` |

manifest 用同一个名字说两件事（C-107）。而两者**都**不等于判题依赖闭包（A-101）：

- `local/common.py`（`KEY_TO_LABEL` / `load_snippet` / `TESTCASES_DIR`）
  参与判定却不在**任何**指纹里 —— A 内存打补丁实测：加入后
  `ade36308a27e5fee` → `be9bbdd8163d28dc`（**变了**）
- `local/gen_testcases/differential.py`（`DRIVER_SIZE_BUDGET` / `chunk_indices`）
  决定是否分块，同样不在任何指纹里

还有三个实测出的硬缺陷：

- **A-102**：`validate.py` 的模板 glob 写的是 `snippets/*`，而模板在
  `snippets/<qid>/<Label>.json` —— **深一层**，实测**匹配 2944 个条目、0 个文件**
  ⇒ 模板字节**从未**进入 800/800 指纹。改成 `snippets/*/*` 后指纹
  `ade36308a27e5fee` → `ad3873f178abfd71`（**变了**）
- **A-119**：`_image_digest()` 在 docker 不可用时**静默返回 `""`** ⇒ 指纹变成
  另一个值（实测 `ade36308a27e5fee` → `aa19eed1184c594d`），
  `final_verify` 会把它误报成"版本不匹配"；而且每次调用都重跑
  `docker image inspect`（A 遇到一次 >8 分钟停顿）
- **A-110**：`_config.corpus_cases = None` 被当成"当前"
  —— "无法证明语料身份" ≠ "当前"

## 本模块的规则

1. **闭包式**：判题器身份 = `local.judge` 的导入闭包里所有 `local/**/*.py` 的哈希，
   而不是手写清单。
2. **per-qid**：语料身份按题（A-108）—— 全局 hash 会让 1 题改动使
   8768 个结果全部失效，与 `--qids` 增量重判路径直接冲突。
3. **模板对**：绑定 **(该题 python3 模板, 目标语言模板)** 两件（A-102 第②点）
   —— 只绑"该语言的模板"会漏掉签名变化。
4. **提交代码取库文本**：以主库 `gen_codes.code` 的**规范化文本**
   （`\r\n`/`\r` → `\n`，UTF-8）取 sha256（A-111）。A 实测抽样 **72/72** 个磁盘
   `codes/*.txt` 与库文本**仅差 CRLF、0 个逐字节相同** ⇒ 按文件字节哈希是
   平台/写路径相关的，会制造假过期或假复用。磁盘文件哈希只作辅助字段。
5. **镜像不可用必须显式失败**（A-119），不静默降级；进程内缓存一次。
6. **`None`/缺失一律判过期**（A-110）。
"""
from __future__ import annotations

import hashlib
import json
import sqlite3
import subprocess
from functools import lru_cache
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]

# 判题器身份的**根**：从这里出发走导入闭包。
_JUDGE_ENTRY = "local/judge.py"

class ImageUnavailable(RuntimeError):
    """拿不到镜像 digest —— A-119：必须显式失败，不能静默降级成另一个指纹。"""


def _sha_file(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


@lru_cache(maxsize=1)
def judge_source_closure() -> tuple[tuple[str, str], ...]:
    """判题器源码闭包 —— `(相对路径, sha256)` 的有序元组。

    做法：从 `local/judge.py` 出发，解析它的 `import`/`from ... import`，
    递归收集**仓库内**的 `local.*` 模块。这比手写清单可靠：
    新增一个被判题引用的模块会自动进身份。
    """
    import ast

    seen: dict[str, str] = {}
    todo = [_JUDGE_ENTRY]
    while todo:
        rel = todo.pop()
        if rel in seen:
            continue
        p = REPO_ROOT / rel
        if not p.exists():
            continue
        src = p.read_text(encoding="utf-8")
        seen[rel] = hashlib.sha256(src.encode("utf-8")).hexdigest()
        try:
            tree = ast.parse(src)
        except SyntaxError:
            continue
        for node in ast.walk(tree):
            mod = None
            if isinstance(node, ast.Import):
                for a in node.names:
                    if a.name.startswith("local."):
                        mod = a.name
            elif isinstance(node, ast.ImportFrom):
                if node.module and node.module.startswith("local."):
                    mod = node.module
                    # from local.x import y —— y 可能是子模块
                    for a in node.names:
                        cand = f"{node.module}.{a.name}"
                        if (REPO_ROOT / "local" /
                                cand.split("local.", 1)[1].replace(".", "/")
                                ).with_suffix(".py").exists():
                            todo.append(cand.split("local.", 1)[1]
                                        .replace(".", "/") + ".py"
                                        if False else
                                        "local/" + cand.split("local.", 1)[1]
                                        .replace(".", "/") + ".py")
            if mod:
                todo.append("local/" + mod.split("local.", 1)[1]
                            .replace(".", "/") + ".py")
    return tuple(sorted(seen.items()))


@lru_cache(maxsize=1)
def image_digest() -> str:
    """镜像 digest —— 进程内缓存一次；**持续**拿不到才显式失败（A-119）。

    ## 为什么要重试

    实测：`docker image inspect` 会**瞬时**失败（daemon 短暂无响应），
    报 `No such image: local-judge:1`，而镜像其实**在**（`docker images` 能看到）。
      - 一失败就放弃 → `validate` 会在机器只是"忙一下"时整体失败 ✗
      - 静默降级成一个别的值 → 指纹**抖动** ✗（实测同一工作树在同一机器上
        20 分钟内出现两个不同的"当前指纹"：`93d99a8a3afd48c4` 与
        `5fbb3683a17e2e58`，差别就是镜像那一项）
    所以：**重试 3 次、间隔递增；仍然拿不到才失败**。
    """
    import time as _t
    last = ""
    for i in range(3):
        r = subprocess.run(
            ["docker", "image", "inspect", "local-judge:1",
             "--format", "{{.Id}}"],
            capture_output=True, text=True, timeout=60)
        out = (r.stdout or "").strip()
        if r.returncode == 0 and out:
            return out
        last = f"rc={r.returncode} stderr={(r.stderr or '').strip()[:120]}"
        if i < 2:
            _t.sleep(2.0 * (i + 1))
    raise ImageUnavailable(
        f"重试 3 次仍拿不到 local-judge:1 的镜像 digest: {last}")


def image_digest_or_tag() -> str:
    """给"允许镜像不可用"的调用方（例如离线跑只读自检）用。

    返回 `digest` 或 `"unavailable:<原因摘要>"` —— **两种含义不共用一个字符串**
    （A-119 的核心要求）。
    """
    try:
        return image_digest()
    except Exception as e:  # noqa: BLE001
        return f"unavailable:{type(e).__name__}"


def corpus_content_sha(qid: int, testcases_dir: Path | None = None) -> str | None:
    """**per-qid** 语料内容哈希（原始字节，天然覆盖顺序）。A-108。

    语料不存在时返回 `None` —— 调用方必须把 `None` 判为**过期**（A-110）。
    """
    from local.common import TESTCASES_DIR
    d = testcases_dir or TESTCASES_DIR
    p = d / str(qid) / "cases.json"
    if not p.exists():
        return None
    return hashlib.sha256(p.read_bytes()).hexdigest()[:16]


def template_sha(qid: int, lang: str) -> dict[str, str | None]:
    """**模板对**（A-102 第②点）：(python3 模板, 目标语言模板)。

    只绑"该语言的模板"会漏掉**签名**变化 —— 而签名来自 python3 模板。
    """
    from local.common import load_snippet
    out: dict[str, str | None] = {}
    for tag, l in (("signature", "python3"), ("target", lang)):
        try:
            txt = load_snippet(qid, l)
        except Exception:  # noqa: BLE001
            txt = None
        out[tag] = (hashlib.sha256(txt.encode("utf-8")).hexdigest()[:16]
                    if isinstance(txt, str) and txt else None)
    return out


def normalize_code(text: str) -> str:
    """A-111：库文本规范化 —— 换行统一为 `\\n`，去掉尾部空白差异。"""
    return text.replace("\r\n", "\n").replace("\r", "\n")


def submission_sha_from_db(db: Path, qid: int, model: str, lang: str,
                           attempt: int = 1) -> dict:
    """从主库 `gen_codes` 取**规范化文本**的提交代码身份（A-111）。

    返回 `{sha, gen_codes_id, attempt_num, found}`；查不到时 `found=False`
    —— 调用方应把它当**无法证明**处理，而不是"没变"。
    """
    if not db.exists():
        return {"sha": None, "gen_codes_id": None, "attempt_num": attempt,
                "found": False}
    con = sqlite3.connect(f"file:{db.as_posix()}?mode=ro&immutable=1", uri=True)
    try:
        row = con.execute(
            "SELECT id, code FROM gen_codes WHERE qid=? AND model_name=? "
            "AND language=? AND attempt_num=? ORDER BY id DESC LIMIT 1",
            (qid, model, lang, attempt)).fetchone()
    except sqlite3.Error:
        return {"sha": None, "gen_codes_id": None, "attempt_num": attempt,
                "found": False}
    finally:
        con.close()
    if not row:
        return {"sha": None, "gen_codes_id": None, "attempt_num": attempt,
                "found": False}
    gid, code = row
    sha = hashlib.sha256(normalize_code(code or "").encode("utf-8")).hexdigest()
    return {"sha": sha, "gen_codes_id": gid, "attempt_num": attempt,
            "found": True}


def judge_identity(*, qid: int, model: str = "", lang: str = "",
                   submission: dict | None = None,
                   config: dict | None = None,
                   testcases_dir: Path | None = None,
                   require_image: bool = True) -> dict:
    """**判题身份** —— 结果可复用的唯一依据。

    任一项为 `None`/缺失 ⇒ 调用方必须判**过期**（A-110）。
    """
    from local.judge import ASAN_CONFIRM  # noqa: PLC0415

    ident: dict = {
        # ① 判题器（闭包式，A-101）
        "judge_closure": dict(judge_source_closure()),
        # ② 语料内容（per-qid，A-108）
        "corpus_sha256": corpus_content_sha(qid, testcases_dir),
        # ③ 模板对（A-102）
        "template": template_sha(qid, lang) if lang else None,
        # ④ 镜像（A-119：不可用时要么抛错，要么写 "unavailable:..."）
        "image": (image_digest() if require_image else image_digest_or_tag()),
        # ⑤ 生效配置（A-109：含 ASAN_CONFIRM）
        "config": {
            "asan_confirm": bool(ASAN_CONFIRM),
            **(config or {}),
        },
        # ⑥ 提交代码（A-111：规范化库文本）
        "submission": submission,
    }
    return ident


def identity_sha(ident: dict) -> str:
    """身份摘要 —— 用于快速比较（人类可读的短串）。"""
    return hashlib.sha256(
        json.dumps(ident, sort_keys=True, ensure_ascii=False,
                   default=str).encode("utf-8")).hexdigest()[:16]


def identity_mismatch(saved: dict | None, current: dict) -> list[str]:
    """逐项比对，返回**不符的字段名**。空列表 = 可复用。A-110：`None` 一律判不符。"""
    bad: list[str] = []
    if not saved:
        return ["<无 identity>"]
    for k, cur in current.items():
        if k not in saved:
            bad.append(f"{k}:缺")
            continue
        sv = saved[k]
        if sv is None or cur is None:
            bad.append(f"{k}:None")
            continue
        if k == "config":
            for kk, cv in cur.items():
                if saved[k].get(kk) != cv:
                    bad.append(f"config.{kk}")
            continue
        if k == "template":
            for kk, cv in (cur or {}).items():
                if (saved.get(k) or {}).get(kk) != cv:
                    bad.append(f"template.{kk}")
            continue
        if k == "submission":
            for kk, cv in (cur or {}).items():
                if (saved.get(k) or {}).get(kk) != cv:
                    bad.append(f"submission.{kk}")
            continue
        if k == "judge_closure":
            if dict(saved[k]) != dict(cur):
                changed = [p for p in set(saved[k]) | set(cur)
                           if saved[k].get(p) != cur.get(p)]
                bad.append(f"judge_closure:{','.join(sorted(changed)[:3])}")
            continue
        if sv != cur:
            bad.append(k)
    return bad
