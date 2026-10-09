# 审查代理 A / C 报告要点（snapshot 20261009-0900）

A（`165578ce`，判题语义与运行）：**20 条发现（13 P1 / 7 P2）**
C（`2e0ed07d`，评估口径与版本证据）：**10 条发现（5 P1 / 5 P2）**

两者的实验都在 `%TEMP%`（A 用 `mci_probe\probe{1..12}.py`，C 用 `%TEMP%\d2exp`、
`inc2`、`d5mut`），仓库文件未改动（A 报告语料摘要前后一致 `26b018d9881b7255`）。

---

## 一、直接推翻我已完成工作的发现

### A-102 / P1 —— **模板内容根本不在 800/800 指纹里**（我上一批次的 C-003 修复是假的）
`validate.py` 的 `_FINGERPRINT_EXTRA_GLOBS` 用 `snippets/*`，而模板在
`snippets/<qid>/<Label>.json` —— **深一层**，`p.is_file()` 恒为假 →
实测 **匹配 2944 个条目、0 个文件**。把模式改成 `snippets/*/*` 后指纹
`ade36308a27e5fee` → `ad3873f178abfd71`（**变了**）⇒ 模板字节此前完全不在哈希里。
**影响**：`golden_check.json` 的 800/800 对"模板改了"不敏感。

### A-101 / P1 —— "判题器身份"不是依赖闭包
`local/common.py`（`KEY_TO_LABEL`/`load_snippet`）与
`local/gen_testcases/differential.py`（`DRIVER_SIZE_BUDGET`/`chunk_indices`）
**参与判定却不在任何指纹里**。A 内存打补丁实测：加入后
`ade36308a27e5fee` → `be9bbdd8163d28dc`（**变了**）。
另外 manifest 的"指纹内文件"清单**少列 5 类输入**：
`typespec.py`、`dataio.py`、`design_cases.py`、`FT_test.txt`、参考解 glob、镜像。

### A-106 / P1 —— 我在 manifest 里写的 D3 验收式**不可实现且恒真**
`sum(counts) == len(plan)`：`counts` 是 dict → `sum()` 迭代键 → `int + str` **TypeError**
（且含 `"baseline": "same_process"` 字符串）；若只取 6 个分类键，则
`ThreadPoolExecutor.map` 保序保长、`run()` 必返回 6 个之一 → **恒真**。

### A-107 / P1 —— plan 必须限定 `local_origin='all_models'`
A 实测：22 个候选题的 **174 个缺代码槽位全部来自 `audit_cache`**（qwen3-1.7b-g-sft），
且在主库 `gen_codes`（attempt=1）里 **174/174 absent** → 按构造不可验证。
**已修**：查询加上 `AND local_origin='all_models'`。
另外指出 `verify_slots()`（`apply_found.py:42-71`）是**死代码**且硬编码
`run_timeout_s=20`、只查 `klass='false_ac'` —— 若把强制复判接到它上面就会
复现已判 P1 的 B-004 跨代比较。

### A-113 / P1 —— 我把 `--no-verify` 写成"警告后照常写盘" ✗
A 指出这正是本批次要消灭的缺陷类型。**已修**：现在必须
`--no-verify` **与** `--force` **同时**才写盘，且要把"本次未复判"落进 meta。

### C-103 / P1 —— `final_verify.py` 的 9 条字符串检查，**20 个变异全部 PASS**
C 逐字复刻那 9 条的谓词，对真实文件与变异副本各跑一次：
```
真实 apply_found/scan_corpus/scale_expand/guarantees/clean_oob -> PASS ×5
变异：只含注释子串、无任何逻辑的空文件                        -> PASS ×5
变异 B1：第 227 行判断方向对调                                -> PASS   ✗
变异 B2：allow_drop 分支里 sys.exit(3) 换成 pass              -> PASS   ✗
变异 B3：原子替换换成直接写（字符串只留注释里）               -> PASS   ✗
变异 C1：_result_is_current 开头插入 return True              -> PASS   ✗
变异 C2/C3：out["_meta"] = m 改成 pass / 注释                 -> PASS ×2 ✗
—— 共 20 项，全部 PASS
```
即这 9 条对"实现是否有效"的**判别力为 0**。而脚本当前实跑 **33/0**，
所以这 9 项全在报"通过"。

### C-105 / P1 —— **同一 scope 下至少 4 个不同分母**，C-002 要重开
| 位置 | 分母 |
|---|---|
| `metrics()` / `GetAgreement` | `klass<>'no_lc'` → **7148** |
| **`GetModelStats`（模型详情页）** | **无 klass 过滤 → 7168** |
| `byProblem`（题目页）| `has_corpus=1`，无 klass 过滤 |
| **`GetProblem`（题目详情页）** | **完全无 scope 过滤** |

实测后果：9 个模型里 **6 个**在"一致性页"与"模型详情页"显示两个一致率
（最多差 **0.70 pp**）；题目详情页 100 题合计返回**现役 7168 / 非现役 12077（62.8%）**，
单题典型"现役 72 / 非现役 124"，而 payload 里**没有** `lc_origin/local_origin/stale`
字段供前端标注。

### C-102 / P1 —— 用**真实函数**跑的增量/全量对比
C 用 SQLite backup 把 `local.db` 复制到临时库、跑**真实的** `refresh_local_only()`，
再与**真实的**全量重建逐槽位比对：
```
增量库: N=6348  TP=3538 FN=46 FP=84 TN=2680  漏检 3.039%  误拒 1.283%
全量库: N=7148  TP=4192 FN=47 FP=104 TN=2805 漏检 3.575%  误拒 1.109%
```
场景②更严重：**新口径结果被永久挂上 `stale=1`/`audit_cache`**，默认口径看不到。
场景③：`has_corpus` 用库里旧值 → 题目页显示"该题不在本地评测集内"，
总览里 `agrees` 18269→17498、`no_corpus` 1891→2691。

---

## 二、其余 P1

| 编号 | 内容 |
|---|---|
| **A-103** | `validate.py:259` `skipped_unparsed` NameError（= B-102）**已修** |
| **A-104** | D1 三道闸门都不覆盖 `expected`（2622 条 100% 带 expected）**已修**（我加了 expected 校验）|
| **A-105** | unparsed 闸门会拦死 47/100 题（= B-113）**已修**（改为按题记录）|
| **A-108** | 语料 hash 必须 **per-qid** ✗ 全局 hash 会让 1 题改动使 8768 个结果全部失效，与 `--qids` 增量路径直接冲突 |
| **A-109** | `ASAN_CONFIRM`/`--no_asan` 与 **Docker 镜像**不在身份里 ✗（`judge_all_models._judge_fingerprint` 不含镜像，而 `validate.fingerprint()` 含 → 两套口径）|
| **A-110** | `_config.corpus_cases = None` 被当成"当前" ✗（"无法证明语料身份" ≠ "当前"）|
| **A-111** | **提交代码 hash 必须取库里 `gen_codes.code` 的规范化文本** ✗ A 实测抽样 **72/72** 个磁盘文件与库文本**仅差 CRLF、0 个逐字节相同** |
| **A-112** | 导入端**完全不读**身份字段 ✗（`load_local_all_models` 无条件入索引）|
| **C-101** | = 我的 D2；另发现 `_config.attempt` **写入但从不比对** ✗ |

## 三、P2

| 编号 | 内容 |
|---|---|
| **A-114** | exit(42) 与 D2/D3 无新增可利用面（推导链），但"实际完成数匹配"数的是**执行过的槽位数**而非判定可信度 → 建议在 `_meta` 标 `completion: exit42-unauthenticated` |
| **A-115** | `_verified_lines` 是**精确字符串**匹配 → 题面重抓/归一化变化会让 q2616 静默重新被拦；q1277 的行含 **NBSP**（`1 <= arr[0].length\xa0<= 300`）证明这类字符串携带不可见字符 |
| **A-116** | **我 design 文档的"72.96 s / 8.32 ms 每个"错了 85–165 倍**；A 实测全量 8768 文件读+sha256 = **0.44 s（热）/0.86 s（首次）**。真正贵的是 `docker image inspect`（A 遇到一次 >8 分钟停顿，20 s 超时 × 多次调用、**无记忆化**）|
| **A-117** | manifest 的"工作区干净（0 个条目）"与实测不符（当时有 4 个未跟踪文件）；且 D5 计划**原地修改上一批次**的 `final_verify.py`，与本批次"记录分目录"的原则冲突 |
| **A-118** | 我的 D5 设计里 `LJ_TESTCASES_DIR` 会成为**语料写盘后门** ✗；把 `validate.py` 复制到 `%TEMP%` 会改变 `parents[2]` 的 `sys.path` 语义 ✗；文本替换式注入可能静默失效 → 必须**断言注入生效**且测试是**差分**的 |
| **A-119** | `_image_digest()` 在 docker 不可用时**静默返回 `""`** → `fingerprint()` 变成另一个值（实测 `ade36308a27e5fee` → `aa19eed1184c594d`），`final_verify` 会误报"版本不匹配"；且每次调用都重跑 `docker image inspect` |
| **A-120** | `validate.py:271-273` 用 cwd 相对路径取 `_seed`（= B-111）**已修** |
| **C-104** | `final_verify.py:191` 把 **800 写死**（规范 §8 禁止）；且未报告 31 个 `NO_VOTE` |
| **C-106** | HANDOVER 有 **7 组互斥陈述** + 3 个错数字（详见下）|
| **C-107** | 仓库里有两个互不兼容的"判题器指纹"：`validate.fingerprint()`=`ade36308a27e5fee`（含语料/参考解/模板/镜像）与 `judge_all_models._judge_fingerprint()`=`ceae30d9ca6b82dc`（只 6 个源码文件）；manifest 用同一个名字说两件事 |
| **C-108** | `slot_snapshots/*.csv` 每份 **19130 行**，而当前 `local.db` 有 **21136** 个槽位（差 115 行）→ 快照只能做**差分**，不能复现绝对数字。（可用部分已复现 HANDOVER 的"只变 3 个槽位"，逐字吻合 ✓）|
| **C-109** | `local_handlers.go:57-58` 的注释内嵌了一份过期 2×2（写 `TP=4180 FN=59`、`2675 条双方同类型失败`，实测 `TP=4192 FN=47`、**2684**）—— 逻辑本身实时计算，不影响输出，但注释会被后续审查者引用 |
| **C-110** | `judge_meta` 只有 `finished_at`、无 `started_at` → "209.3 分钟"只能反推（C 算得 189.55 分钟首末差 + 首模型 19.75 分钟 = 自洽，但**无记录可核**）|

## 四、C 对 HANDOVER 的 7 组矛盾（逐条给行号）

| # | 一侧 | 另一侧 | 事实 |
|---|---|---|---|
| 1 | L13「提交后完全干净（0 个条目）」| L43「HEAD `b37558d`，本会话所有工作均未提交」；L51「未提交是刻意的」| HEAD = `79d53ed`；`b37558d` 是**祖先且落后 5 个提交** |
| 2 | L118「语料 **2622**」| L45「**2652**」；L22「2658 → **2623**」；L207「恢复（**2652**）」| 实测 **2622** |
| 3 | L162「最近一次运行 **30 通过 / 3 失败**」| L237「`final_verify.py` **33/0**」| C 实跑 **33/0**（退出码 0）|
| 4 | L46/94/105「800/800、指纹匹配」| L24-26「提交的 golden_check 是**残缺 766 行**」；L168「766 条、指纹不匹配」| 现状 800 行、指纹 = 当前树 |
| 5 | L118「全量重判 209.3 分钟**已完成**」| L180「**C-007 未做**」| 结果与 `judge_meta` 证明**已做** |
| 6 | L48「槽位快照 **7 份**」；L236「逐槽位 diff **9 次**」| — | 实际 **13 个**文件 |
| 7 | L49「语料变更 **4 份**」| — | 实际 **5 个** |

**关于「2665」**：A-116 指出它**不在** `HANDOVER.md` 里，而在
`docs/交接文档.md:49`（该文件另有 L92 写 97.89% —— **同一仓库两份文档给了
97.89 与 97.90 两个值**）。我最初把出处记错了。

## 五、A / C 明确说"未执行"的部分（不得当成已验证）

- **A**：未跑任何 Docker 判题；所有涉及 `judge_one`/`map_status` 的结论都是**代码推导**；
  未在真实 `differential.json` 上跑 `rebuild`（只在 `%TEMP%` 合成语料上跑到 NameError）；
  `_verified_lines` 的格式脆弱性只做了静态 + NBSP 实测；`gen_codes` 缺失只查了 `attempt=1`；
  CRLF 结论只在抽样 72 个文件上验证；未审 `dashboard/`。
- **C**：未跑 Docker；**未重跑 `validate`**；`209.3 分钟` 的开始时刻、`800/800 ×2`、
  `validate 800/800 ×3`、单测 `13+43` 这些计数**未独立复核**；
  `_split.json` 的生成时机未核对；**增量缺陷当前是潜伏的**（现状 21136 个槽位在
  6 个字段上全一致、0 处不符）—— C 明确要求**不要**写成"已经污染了现有数字"。
