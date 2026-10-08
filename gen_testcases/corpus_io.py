# -*- coding: utf-8 -*-
r"""语料写盘的共享工具：**唯一备份** + **原子写** + **meta 同步**。

审查代理 B 的 B-012 要求「语料发布采用可回滚的暂存与原子替换，保存变更原因和原数据」。
这个模块把三件事收成一处，避免每个工具各写一份（B2-002 就是因为我用正则给
`clean_oob.py` 注入了 helper、而 `guarantees.py` 只拿到了调用、没有定义）。

用法：
    from local.gen_testcases.corpus_io import unique_backup, atomic_save, sync_meta
"""
from __future__ import annotations

import json
import shutil
from pathlib import Path


def unique_backup(path: Path, suffix: str) -> Path:
    """备份**只增不覆盖**，返回实际路径。

    原先是 `if not bak.exists(): copy2(...)` 或直接 `save_json(bak, ...)`，
    第二次运行时把**上一次的回滚点**覆盖掉，于是"删除前状态"只剩最近一次。
    现在加序号：`x.json.bak_pre_oob`、`x.json.bak_pre_oob.1`、…

    顺带把 mtime 设成"现在"（B2-007）：`shutil.copy2` 会继承源文件的旧 mtime，
    按 mtime 巡检新建的备份会**找不到它**（实测：10/9 建的备份显示 10/1）。
    """
    import os
    # B3-005：后缀一律按**字符串拼接**处理。
    # 此前写成 `path.with_suffix(suffix) if not suffix.startswith(".")`，实测：
    #   `.json.bak_constraints` -> `cases.json.json.bak_constraints`（.json 双写）
    #   非点号后缀（`json.bak`） -> ValueError: Invalid suffix
    #   空后缀                  -> `cases`（把扩展名也吃掉）
    # 现在只接受以 "." 开头的后缀，其余直接报错（宁可大声失败）。
    if not suffix.startswith("."):
        raise ValueError(f"备份后缀必须以点号开头，收到 {suffix!r}")
    bak = Path(str(path) + suffix)
    if bak.exists():
        i = 1
        while (alt := Path(f"{path}{suffix}.{i}")).exists():
            i += 1
        bak = alt
    shutil.copy2(path, bak)
    try:
        os.utime(bak, None)          # B2-007：不要继承源文件 mtime
    except OSError:
        pass
    return bak


def atomic_save(path: Path, data, indent: int = 1) -> None:
    """原子写：临时文件 + `os.replace`，中断不会留下半截语料。"""
    tmp = Path(str(path) + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=indent),
                   encoding="utf-8")
    tmp.replace(path)


def sync_meta(cases_path: Path, n_cases: int) -> bool:
    """把 `meta.json` 的 `n_cases` 同步成实际条数（B2-006）。

    此前 `scan_corpus`/`clean_oob`/`guarantees` 改了 `cases.json` 却不动 meta，
    实测 **47 题**的 `n_cases` 与实际不符（本批次又新造 2 条）。
    """
    mp = cases_path.parent / "meta.json"
    if not mp.exists():
        return False
    try:
        meta = json.loads(mp.read_text(encoding="utf-8"))
        if not isinstance(meta, dict):
            return False
        meta["n_cases"] = n_cases
        atomic_save(mp, meta)
        return True
    except Exception:  # noqa: BLE001
        return False
