# D1 / D3 / D5 设计：保护要能被行为测试证明

> 状态：**设计阶段**。等三个审查代理返回后实现。
> 共同原则（用户第 5 条）：**每条保护都必须有一条"故意破坏它就会失败"的行为测试**。
> 字符串搜索式的验收（"源码里有 allow_drop 就算有保护"）**不算**。

---

## D1 —— `validate.rebuild` 的丢弃保护

### 现状（我实测复现）
`validate.py:216-241`：
```python
for c in old:
    if not _c_check(qid, c):      # ← check() 返回"违规列表"，空=合法
        continue                  # ← 于是合法用例被跳过
    key = json.dumps(c.get("args"), ...)
    if key not in new_args:
        would_drop.append((qid, c))
```
**实测**：合法 `[[10,1]]` 被非法 `[[10,0]]` 替换，`--allow-drop` 未设 → `would_drop = 0` → 放行 ✗

### 修法

```python
# (b) 不允许丢掉当前语料里**合法**的用例（除非 --allow-drop）
for c in old:
    if _c_check(qid, c):          # 非法用例允许被丢弃 → 跳过
        continue
    if key(c) not in new_args:
        would_drop.append((qid, c))
```

### 写盘前必须再加的**整体校验**（现在完全没有）

```python
# (c) 写盘前：对**将要写入的每一份语料**做完整校验
problems = []
for qid, cases in corpus.items():
    # ① 每一条都合法
    bad = [(i, _c_check(qid, c)) for i, c in enumerate(cases) if _c_check(qid, c)]
    if bad:
        problems.append(f"q{qid}: {len(bad)} 条非法候选，例如 idx{bad[0][0]} {bad[0][1][0]}")
    # ② 该题有未核验约束 → 记录（是否阻止由 --allow-unparsed 决定）
    if _c_unparsed(qid) and not allow_unparsed:
        problems.append(f"q{qid}: 有 {len(_c_unparsed(qid))} 行未核验约束")
    # ③ 空语料
    if not cases:
        problems.append(f"q{qid}: 语料为空")
if problems:
    print(...)      # 全部列出
    sys.exit(3)     # **在任何写盘之前**退出
```

**关键顺序**：所有校验必须在**第一次 `atomic_save` 之前**完成。
现在的代码是"边判断边写"（(a) 源新鲜度 → (b) 丢弃检查 → 逐题写盘），
一旦中途 `sys.exit`，前面已经写进去的题就留下了 ✗

### 验收（行为测试）

| 测试 | 期望 |
|---|---|
| 合法 `[[10,1]]` 被非法 `[[10,0]]` 替换，未设 `--allow-drop` | **拒绝**，且**文件字节不变** |
| 同上但设 `--allow-drop` | 允许，且留下备份 |
| 候选里有非法用例 | **拒绝**（不写入任何一条） |
| 候选里有未核验约束的题，未设 `--allow-unparsed` | **拒绝** |
| 中途校验失败（模拟第 3 题非法） | **前 2 题也不得被写入** |
| 源 `differential.json` 比语料旧 | 拒绝（已有） |

---

## D3 —— `apply_found` 的强制复判与覆盖核对

### 现状（我实测复现）
- `if args.verify:` 是独立分支；**省略时直接进入写盘** ✗
- `verify_candidate` 在"该题无槽位"时 `slots=[]` → `res=[]` → 全部计数 0、`errors=0` → 门槛放行 ✗

### 修法

```python
# ① 正式发布**强制**复判
if args.apply and not args.verify and not args.no_verify:
    print("**--apply 现在强制要求 --verify**（防退化必须真的跑过）")
    sys.exit(2)
# 需要跳过的人显式写 --no-verify，并打印警告
if args.apply and args.no_verify:
    print("**警告：显式跳过了防退化复判**（--no-verify）")

# ② 预先固定验证集合，要求实际完成数匹配
plan = build_verify_plan(qid)          # 该题**应当**被验证的槽位清单
vr = verify_candidate(qid, cand, ..., plan=plan)
if vr.get("skipped"):
    refuse(f"验证未执行：{vr['skipped']}")           # 不再放行
if vr["planned"] == 0:
    refuse("该题没有任何可验证的槽位 —— 无验证对象，不得发布")
if vr["done"] != vr["planned"]:
    refuse(f"验证覆盖不足：计划 {vr['planned']}，实际 {vr['done']}，"
           f"缺失 {vr['missing']}，异常 {vr['errors']}")
if vr["broken"] or vr["regressed"]:
    refuse(...)
```

`build_verify_plan(qid)`：从 `slots` 表取 `lc_origin='submissions'` 的槽位，
解析出 `(model, lang)`，并**检查代码文件是否存在** ——
不存在的进 `missing`（算覆盖不足），而不是悄悄丢掉 ✓

### 验收（行为测试）

| 测试 | 期望 |
|---|---|
| `--apply` 不带 `--verify` | **拒绝写盘**（退出码非 0） |
| `--apply --verify`，该题**无槽位** | **拒绝**并报"无验证对象"，**不是**全零通过 |
| `--apply --verify`，某槽位代码文件缺失 | 拒绝并报"覆盖不足：缺失 N" |
| `--apply --verify`，`judge_one` 抛异常 | 拒绝并报"异常 N" |
| `--apply --verify`，真的没有退化 | **通过**（这是唯一该通过的情形）|
| `--apply --verify`，有 `broken`/`regressed` | 拒绝 |

---

## D5 —— `final_verify.py` 改为行为测试

### 现状
`final_verify.py:155-170` 等：`flag in t and "allow_unparsed" in t and has_gate`
—— **只要源码里出现这些字符串就判通过** ✗

它能发现：文件被删、旗标改名
**发现不了**：D1 那种反向判断、保护只在某旗标下生效、失败时文件是否真的不变

### 修法
把每条字符串式检查换成**在临时目录里真实跑一遍**：

```python
def test_rebuild_refuses_to_drop_legal():
    """用临时语料 + 合成 differential 跑真实 rebuild，断言：
       ① 返回非 0 ② 语料文件字节不变"""
    with tmp_corpus(old_cases=[LEGAL], new_cases=[ILLEGAL]) as (tmp, diff):
        before = read_bytes(tmp)                 # 记录写前字节
        rc = run(["python", "-m", "local.gen_testcases.validate",
                  "rebuild", "--yes", "--differential", str(diff)],
                 env=override_testcases_dir(tmp))
        assert rc != 0, "应该拒绝"
        assert read_bytes(tmp) == before, "**文件被改了**"

def test_cache_invalidated_by_content_change():
    """同条数、不同内容 → _result_is_current 必须为 False"""

def test_apply_refuses_without_verify():
    """--apply 不带 --verify → 非 0 且文件不变"""

def test_apply_refuses_on_zero_coverage():
    """该题无槽位 → 拒绝且打印原因"""
```

**为了让测试真的能注入故障**，需要一个可覆盖 `TESTCASES_DIR` 的入口
（现在的 `rebuild` 用模块级全局）。拟加环境变量
`LJ_TESTCASES_DIR`（只在测试里设）✓

### 自证：脚本必须能发现 D1

必须有一条测试：**把 `validate.py` 里那行改回反向**（`if not _c_check(...)`），
然后 `final_verify` **必须失败** ✓ 这是"验收脚本本身可信"的唯一证明 ✓

实现方式：在 `%TEMP%` 里复制一份 `validate.py`、注入反向判断、
用 `LJ_TESTCASES_DIR` 指向它、跑 `test_rebuild_refuses_to_drop_legal` → 期望**失败** ✓

---

## 需要审查代理回答

1. **D1 的写盘原子性**：`rebuild` 是逐题 `atomic_save`。把它改成
   "全部校验通过后再逐题写"够不够？还是应该"先写全部到暂存目录、最后整体 rename"？
   （后者更彻底，但要处理 100 个目录的 rename）
2. **D3 的 `build_verify_plan`**：哪些槽位该进 `plan`？
   我的方案是 `lc_origin='submissions'` 的全部；**代码文件缺失**的算 `missing`
   （→ 覆盖不足 → 拒绝）。但"模型×语言"里本来就没有提交的槽位是不是不该算？
3. **D5 的注入测试**：把被测源码复制到 `%TEMP%` 并注入故障 ——
   这样测的是"副本"，不是"真文件"。是否可以接受？有没有更可靠的做法？
