# 本轮基线（2026-10-18）

只读采集；不含凭据。SQLite 使用 backup API 一致性复制（含 WAL）。

| 项 | 值 |
|---|---|
| 采集时间 (UTC) | 2026-10-18T10:47:51.434691+00:00 |
| 服务构建 | `2fbad19d5276d744` |
| 镜像 | `sha256:806c29c20527d8b3` |
| 正式判题器闭包 | 25 个文件 |
| 根仓库 HEAD | `510d73195b1d` |
| 根仓库脏文件 | 55（未跟踪 45） |
| local 仓库 HEAD | `ee85f7bfb740` |
| local 仓库脏文件 | 206（未跟踪 184） |
| 可比槽位 | 7148 |
| FP / FN | 70 / 43 |
| lab 任务 | {"cancelled": 1, "completed": 308, "draft": 3, "failed": 50, "interrupted": 10} |
| 活动任务 | 无 |
| 题包 / MySQL 门禁 | 124 / 51 |
| 已发布语料 | 100 题 / 2624 用例 |
| 一致性备份 | local\docs\reviews\20261018-system-handoff\baseline\backup\lab-20261018T104753Z.sqlite3（372 任务，integrity=ok） |

## 与 2026-10-15 基线的一致性

- 闭包文件数：old 25 → now 25
- 闭包变化：无
- 镜像未变：True
- comparable_slots：old 7148 / now 7148（一致 True）
- fp：old 70 / now 70（一致 True）
- fn：old 43 / now 43（一致 True）
- tp：old 4196 / now 4196（一致 True）
- tn：old 2839 / now 2839（一致 True）
