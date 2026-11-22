# MCIBench 本地判题仪表盘

这是**本地判题层**的可视化界面。它从 `MCIBench-test/dashboard` 复制而来并做了改造，
但**与主仪表盘完全独立**：端口、数据库、路由、视图都不共用，两者可以同时运行。

| | 主仪表盘 | 本仪表盘 |
|---|---|---|
| 端口 | 8080（前端 5173） | **8090** |
| 数据库 | `mcibench.db`（LeetCode 提交） | **`local.db`（本地判题 + 对拍）** |
| 回答的问题 | 模型在 LeetCode 上的表现如何 | **本地判题器与 LeetCode 判得一样吗** |

## 为什么需要它

本地判题层的意义在于「不用提交 LeetCode 也能评测」，但那只有在**本地判与 LeetCode 判
一致**时才成立。这个仪表盘就是用来盯住这个一致性的：

| 分类 | 含义 | 该做什么 |
|---|---|---|
| `agrees` | 两边判定相同 | —— |
| `false_ac` | **本地 AC、LeetCode 非 AC** | 本地用例太弱，**补**用例 |
| `false_wa` | **本地非 AC、LeetCode AC** | 本地太严或判题器有缺陷，**改**语料/比较语义 |
| `same_neg` | 两边都不过（类型可能不同） | 多为环境/编译差异 |
| `no_corpus` | 该题不在本地评测集内 | 无法对拍，应排除 |

## 页面

- **平台介绍**（`/`）—— 进入系统前的独立封面，介绍六项平台特色、四步评测流程与 Code-MUE 行为评估；提供可切换的机制示例及评价边界说明。详见 `../docs/平台介绍页说明.md`。

- **生成与质量评测** —— 模型配置和评测任务增删改查；选择题目、模型及目标语言，生成多候选代码，显示本地验证、Code-MUE 行为不确定性、行为中心候选、跨语言一致性和转译保持率。任务支持取消、复制、重命名和 JSON 导出。

- **总览**（`/dashboard`）—— 关键数字、分类口径、分类分布饼图、差异最多的题目、语料修复摘要
- **一致性分析** —— 按模型 / 语言 / 题目三个维度拆解 `false_ac` 与 `false_wa`
- **对拍槽位** —— 配对槽位的明细分页，可按题/模型/语言/任务/分类筛选
- **题目与语料** —— 题目列表与本地语料条数，可只看 100 题评测集或本次修过语料的题
- **语料修复** —— 本次工作对 21 道题语料的修复清单与实测效果
- **模型** —— 单个模型的分语言一致性

## 启动

交互评测需要 Python 3.12、numpy 和已有的 `local-judge:1` Docker 镜像。服务端配置 `lab.enabled: true` 后，Go 服务自动管理一个仅绑定本机的 Python 子服务。`lab.python_path` 必须指向安装了 `local/lab/requirements.txt` 的解释器；`lab.workspace_root` 指向仓库根目录。页面入口为 <http://127.0.0.1:8090/lab>。

模型 API 密钥可在模型配置中输入，或通过服务端环境变量引用。密钥只保存在本机 `data/lab.sqlite3`，API 查询及结果导出不会返回密钥；该数据库已加入 Git 忽略。历史对拍库 `local.db` 和交互评测库相互独立，重新导入历史结果不会覆盖任务。

部署到本机之外需要另行增加用户认证；当前交互管理入口只接受本机 Host 和受支持的本地浏览器 Origin。

```bash
# 1) 生成数据库（可重复运行，会重建 local.db）
cd <仓库根目录>
python -m local.dashboard.scripts.import_local_results

# 2) 构建前端
cd local/dashboard/packages/web
npm install
npm run build

# 3) 启动后端（它会一并托管上面构建好的前端）
cd ../server
go build -o local-dashboard-server.exe ./cmd/server
./local-dashboard-server.exe
```

打开 <http://127.0.0.1:8090/>

开发前端时可以不构建：把 `packages/server/config/config.yaml` 的 `web.dist_path`
置空并启动后端，然后 `cd packages/web && npm run dev`（Vite 端口 5199，
已配置把 `/api` 代理到 8090）。

## 覆盖全部模型

主库 `submissions` 里有 **15 个模型**在 FT_test 100 题上的判定，但本地判题结果
此前只有 3 个（那是覆盖度审计抽样过的 run）。所以本仪表盘以主库的**全部模型**为
骨架，本地判定随判随填：

```bash
# 看有哪些模型、各有多少代码、判了多少
python -m local.dashboard.scripts.judge_all_models --list

# 全量跑本地判题（11 个模型 × 800 槽位 = 8768，约 4-5 小时）
python -m local.dashboard.scripts.judge_all_models --all --max_workers 2

# 只跑某几个模型 / 抽样计时
python -m local.dashboard.scripts.judge_all_models --models gpt-4o --limit 24
```

判题**可断点续跑**：已有结果文件的槽位直接跳过，中断后重跑即可接着来。

判题是长任务，跑的过程中可以用增量刷新让仪表盘看到进度（不必停服务）：

```bash
python -m local.dashboard.scripts.import_local_results --incremental
```

还没有本地判定的槽位分类为 `pending`，首页 KPI 会单独显示「待本地判定」，
所以一眼能看出覆盖到哪了。一致率的分母**不含** `pending`（否则会被稀释）。

## 数据来源

`scripts/import_local_results.py` 汇总五处，**全部只读**：

| 来源 | 用途 |
|---|---|
| 主库 `submissions` | **骨架**：全部模型在 FT_test 上的 LeetCode 判定 |
| 主库 `problems` | 题库元数据（标题/难度/基准标记） |
| `local/results/all_models/` | `judge_all_models` 产出的本地判定 |
| `SFT_Full/Submit_Result/*_local/` | 早期单模型的本地判定 |
| `local/results/historical_audit/judged_cache.jsonl` | 对拍缓存（含非 FT_test 的题） |
| `local/testcases/<qid>/cases.json` | 本地语料条数 |

前两项来自**主仪表盘的库**。导入器用 `file:...?immutable=1` 打开，
这样 SQLite 连 `-wal`/`-shm` 边车文件都不会创建，原目录不留任何痕迹。
（用 `mode=ro` 仍会留下这两个文件——虽然主库内容不变，也不该在别人目录里留东西。）

模型名要在两边对齐才不会把同一个模型算成两个：对拍缓存的 run 名是
`G_baseline_Qwen3-8B_...`，主库是 `qwen3-8b`，`G_sft_Qwen3-1-7B_...` 对应
`qwen3-1.7b-g-sft`。`model_from_run()` 负责这个映射。

## 与原仪表盘的关系

复制时**排除了** `database/`（124 MB 的 LeetCode 库归档）、`deploy/`、
`docker-compose.prod.yml` 等本仪表盘用不到的内容，并替换了后端 handler/model
与前端视图。**原仪表盘的任何文件都未被修改或删除。**
