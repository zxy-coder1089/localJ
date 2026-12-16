# 认证环境下的判题闭环：运行记录（2026-10-18）

> 实例：8093，auth 开启 + lab 开启，lab 库为生产库副本。
> 覆盖：鉴权 → 任务列表 → 任务详情 → 零模型复判 → 反例实际值 → 中英文报告 → 恢复阻断。

## 逐步骤记录

| # | 请求 | 结果 |
|---|---|---|
| 1 | GET /version（公开） | 200 |
| 2 | GET /lab/jobs（无会话） | **401** |
| 3 | POST /auth/login | 200，会话建立 |
| 4 | GET /lab/jobs（带会话） | 200，98 个任务 |
| 5 | GET /lab/jobs/{id} | 200；组3 q3436/mysql 判定 Wrong Answer（13/14）；答案依据 reviewed_sql_controller_and_executed_oracles，参考语言 python3/sqlite/mysql |
| 6 | POST /lab/jobs/{id}/rejudge（零模型） | **201**；继承答案依据 True；执行入口 portable_json |
| 7 | POST /lab/jobs/{新}/run | 202 |
| 8 | 轮询结果 | **completed**，判定 **Wrong Answer 13/14**，**模型调用 0** |
| 9 | 反例 | case=14，**actual_source=collected**，实际值已采集 |
| 10 | 报告 zh / en | 200；6605 / 6927 字节；答案依据与首个失败用例探针全中 |
| 11 | POST /lab/jobs/{failed}/resume | **409**：冻结语料快照缺失，重建语料需模型调用与累计预算 |

## 关键证据

1. **复判全程零模型**：model_calls=0，答案依据从父任务继承，执行入口按冻结接口解析。
2. **反例是真实值**：不是"未采集"，而是采集到的 mysql 结果集（columns/rows）。
3. **中英文报告都带溯源**：答案依据块 + 首个失败用例块同时存在。
4. **恢复阻断有具体理由**，不是笼统失败。

## 本次未覆盖

- 真实模型生成与两种翻译：环境无模型配置与凭据（见交付状态文档）。
- 浏览器内点击（本记录全部为 HTTP 层，与页面调用同一批接口）。