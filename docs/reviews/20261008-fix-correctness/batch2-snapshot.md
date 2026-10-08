# 批次 2 快照 snapshot 20261009-021333（检查入口真正接通 + 约束补全）

对应发现：**B-001 / B-002 / B-005 / B-006 / B-007 / B-008 / B-010 / B-011**
（外加 B-003 的门槛部分、B-009 的旁路、B-012 的可回滚部分）。

## 快照身份

| 项 | 值 |
|---|---|
| 仓库 | `D:\MCIBench-main\local` |
| HEAD | `b37558d`（未提交） |
| 快照时间 | 2026-10-09 02:13:33 |
| 语料 | **2665 条**（本批次从 2669 移出 4 条真违例） |

| 哈希（SHA-256 前 16） | 文件 |
|---|---|
| `0e0d5cf29d47b75a` | `gen_testcases/constraints.py` |
| `9b4dc0e2e1b199a9` | `gen_testcases/auto_fuzz.py` |
| `8d5e42bb26ebce56` | `gen_testcases/apply_found.py` |
| `45c71d0377549d50` | `gen_testcases/scan_corpus.py` |
| `dd1eee09043a8382` | `gen_testcases/scale_expand.py` |
| `318325d516ad02cb` | `gen_testcases/clean_oob.py` |
| `59cecfd63fbc5a59` | `gen_testcases/guarantees.py` |
| `53452f02b7a8787c` | `tests/test_constraints.py` |
| `d3b42819825755ac` | `tests/test_rule_enforcement.py`（新增） |

## 本批次变更

### B-006 字符集从未生效 → 已修（**中途我自己造出 57 条误拒**）
- **两处独立缺陷**：`parse` 里 `_charset` 先初始化为 `None`，之后又用 `setdefault`
  赋值（键已存在 → **永不生效**）；且 `check` 根本不读它。
- 修 1：改为赋值 + **跨行取并集**（题面可能分行描述，如 q1935 的空格在另一行）。
- 修 2：`check` 对 str / List[str] 参数执行字符集校验。
- **修 2 上线后实测 100 题现有语料冒出 57 条误拒** —— 审查代理 B-006 警告过
  "CHARSETS 首个匹配语义一旦启用会对 q2288/q2390/q1935 误拒"，**警告成真**。
  根因：我只读到了 "lowercase English letters" 这一截，漏了
  `and stars *`（q2390）、`, ' ', and '$'`（q2288）、`separated by a single space`
  （q1935/q2129）、以及 `uppercase and lowercase`（q2129，我的模式要求两词相邻）。
- 修 3：枚举补全（星号、空格、引号字面量），大小写**单独**匹配。
  **57 → 0 误拒**，只剩 3 题 4 条**真违例**。

### B-002 语料违反题面保证 → 已修
- 实现唯一性检查（**三条不同规则**，我第一版把前两条合成一条，导致 q1298 检不出）：
  - `All values of X[i] are unique.` → 行内元素唯一（q1298）
  - `All X[i] are unique.` → 各行互异（q2225）
  - `Each element in X is unique.` → 全局元素唯一（q2332）
- 移出 4 条真违例（q2138 ×2 s 含空格、q2225 ×1 重复行、q2332 ×1 重复元素）。
- **变更清单逐条落盘**：`local/results/corpus_changes/scan_corpus-20261009-020255.json`
  （含 qid / args / 原因 / 备份名 / 来源），满足规范 7.2「删除用例前必须能逐条解释」。
- **未实现**：q1298 的 `Each box is contained in one box at most.`（措辞特殊）
  仍留在 `_unparsed`，由**发布闸门**拦截。诚实做法：没实现就不假装检查了。

### B-001 未知约束被当作合法 → 已修（**分三层，不是把未知当违规**）
- `check()` 默认 `strict_unparsed=False` —— 只报**实际检查出来**的违规。
  **我第一版默认 True，被自测立刻抓到**：那会让 40 道题的**全部**用例判不通过，
  `scan_corpus --apply` 会把它们的语料删光。
- 「有未知约束」走独立通道 `unparsed(q)`。
- **发布闸门**：`apply_found` 与 `scan_corpus --apply`/`scale_expand --apply`
  见 `unparsed(q)` 非空就**拒绝发布**（除非 `--allow-unparsed`）。
  实测 100 题中 **40 题**会被拦。
- `apply_found` 里那个 dead import（`_c_check`/`_c_parse` 被 import 却从未使用）
  现在真正用上了。

### B-005 生成器与检查器两套解析器 → 已修
- 不再重写，而是让 `auto_fuzz.parse_rules` **合并** `constraints.parse`：
  结构开关取并集、数值区间取**更严**的一侧。
- 实测：生成器与检查器的数值不一致处 **19 道题 → 0**。

### B-007 `_lenof` 取十进制位数 / `min_v_from` 死键 → 已修
- **正确修法是"整数取它的值"**（`_lenval`），不是"不可比"：
  我第一版返回 `None`，反而让 q624 的 `arrays.length=1 != m.length=None` 变成误报。
- `min_v_from` → `min_v`（此前无人读取，`0 <= p` 从未生效；
  实测 `check(2616, p=-1)` 现在返回 `p=-1 < 0`）。

### B-008 `len_from` 不执行 / 行长度丢下界 → 已修（`len_from` 已消费）

### B-010 `_sorted` 零覆盖 → 已修
- 改为**按行**检查（q624 唯一的列表参数是 `List[List[int]]`，此前被
  `all(isinstance(x, int))` 守卫排除 → 行序违例检不出）。
- 实测 `check(624, {"arrays": [[3,1]]})` 现在返回违规。

### B-011 测试抓不到 q2140 回归 → 已修
- `tests/test_constraints.py` 增加 3 条**回归守卫**（brainpower=100000 合法、
  points=100001 非法、以及被误删的那条用例本身）。
- 新增 `tests/test_rule_enforcement.py`（5 个用例覆盖字符集/唯一性/长度/按行有序/未知通道）。

### B-003 验证缺失当零退化（门槛部分）→ 已修
- `verify_candidate` 把"代码文件缺失"与"judge 抛异常"计为 **`errors`**（此前被 `if r` 丢掉）。
- 门槛从 `broken > fixed`（**按数量抵消**）改为 `broken > 0 or regressed > 0 or errs > 0`。
- 验证**没跑成**时也拒绝入库。

### B-009 `scale_expand --apply` 旁路 → 已修
- 接入约束检查（违约束候选拒绝）+ 未知约束闸门 + **唯一备份** + **原子写**。
- 实测 q1014 的规模生成器产出 5 个候选，其中 1 个违约束 → 现在会被拒。

### B-012 可回滚（部分）→ 已修
- `scan_corpus`：变更清单落盘 + 备份加序号（不再覆盖）+ 原子写。
- `clean_oob` / `guarantees`：备份改为**只增不覆盖**（`_lj_unique_backup`）+ 原子写。
- `apply_found`：备份唯一 + 原子写 + **同步 `meta.json` 的 `n_cases`**（此前 46 题不符）。
- **未做**：`validate.py` 的 rebuild 备份策略（属批次 4 的版本证据范围）。

## 已执行的验证（全部在**本快照**上）

| 验证 | 计划 | 执行 | 通过 | 失败 | 跳过 |
|---|---|---|---|---|---|
| `tests/test_constraints.py` | 4 | 4 | **4** | 0 | 0 |
| `tests/test_rule_enforcement.py`（新增） | 5 | 5 | **5** | 0 | 0 |
| `tests/test_corpus_versioning.py` | 4 | 4 | 4 | 0 | 0 |
| 现有语料误拒检查（2669 条） | 2669 | 2669 | **0 误拒** | 0 | — |
| `scan_corpus` 复查 | 100 题 | 100 | **0 非法** | 0 | 0 |
| `auto_fuzz` dry-run（q922/q2616） | 2 题 | 2 | 通过 | 0 | 0 |
| `clean_oob` / `guarantees` dry-run | 100 题 | 100 | 通过 | 0 | 0 |
| 生成器/检查器规则一致性 | 100 题 | 100 | **0 不一致**（原 19） | 0 | 0 |
| B-002 清理后重判（q2138/q2225/q2332） | 3 题 | 3 | 完成 | 0 | 0 |
| **逐槽位 diff**（`before-b2-cleanup` → `after-b2-cleanup`） | — | — | **1 处变化，已定位** | — | — |

**逐槽位 diff 的结果**（N2 教训：必须能定位每一处变化）：
```
same_neg -> agrees  1 处
  glm-4  q2332  java：Compile Error -> Wrong Answer
原因：该槽位的 CE 是**瞬时**的（重判时 CE 重试修好），与语料删除无关。
```

## 未验证 / 遗留

- **未跑全量参考解矩阵**：本批次改的是 `gen_testcases/`（语料侧）与语料内容，
  不改判题器；但语料变了（2669→2665），**受影响的 3 题已重判**，其余题不受影响。
- **q1298 的跨行全局唯一性未实现**（措辞特殊），由发布闸门拦截。
- `meta.json` 的 46 题 `n_cases` 不符**只在 apply_found 写盘时同步**，
  历史遗留值未批量修正。
- 批次 3/4 的其余项未做。
