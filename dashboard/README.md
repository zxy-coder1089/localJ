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

- **总览** —— 关键数字、分类口径、分类分布饼图、差异最多的题目、语料修复摘要
- **一致性分析** —— 按模型 / 语言 / 题目三个维度拆解 `false_ac` 与 `false_wa`
- **对拍槽位** —— 配对槽位的明细分页，可按题/模型/语言/任务/分类筛选
- **题目与语料** —— 题目列表与本地语料条数，可只看 100 题评测集或本次修过语料的题
- **语料修复** —— 本次工作对 21 道题语料的修复清单与实测效果
- **模型** —— 单个模型的分语言一致性

## 启动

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

## 数据来源

`scripts/import_local_results.py` 汇总四处，**全部只读**：

| 来源 | 用途 |
|---|---|
| `local/results/historical_audit/judged_cache.jsonl` | 对拍槽位（本地判 vs LeetCode 判）——核心数据 |
| `SFT_Full/Submit_Result/*_local/` | 本地判题器直接产出的 9 字段结果 |
| `local/testcases/<qid>/cases.json` | 本地语料条数 |
| `MCIBench-test/dashboard/.../mcibench.db` | 题库元数据（标题/难度/基准标记） |

最后一项是**主仪表盘的库**。导入器用 `file:...?immutable=1` 打开，
这样 SQLite 连 `-wal`/`-shm` 边车文件都不会创建，原目录不留任何痕迹。
（用 `mode=ro` 仍会留下这两个文件——虽然主库内容不变，也不该在别人目录里留东西。）

## 与原仪表盘的关系

复制时**排除了** `database/`（124 MB 的 LeetCode 库归档）、`deploy/`、
`docker-compose.prod.yml` 等本仪表盘用不到的内容，并替换了后端 handler/model
与前端视图。**原仪表盘的任何文件都未被修改或删除。**
