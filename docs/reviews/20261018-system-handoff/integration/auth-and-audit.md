# 认证、权限与任务审计：运行记录（2026-10-18）

> 性质：隔离实例的真实 HTTP 记录。不是发布验收，也不是全链路浏览器验收。
> 构建：b8dc7b5a…（认证与审计）；验收实例使用独立数据库与独立端口。

## 一、环境

| 实例 | 端口 | auth | lab | 数据库 |
|---|---|---|---|---|
| 生产 | 8090 | 关闭 | 开启 | 生产 lab.sqlite3 |
| 认证验收 | 8091 | **开启** | 关闭 | 临时 auth.sqlite3 |
| 认证 + lab | 8092 | **开启** | **开启** | 临时 auth.sqlite3 + **lab.sqlite3 副本** |

管理员由 cmd/admin -command bootstrap 创建，密码随机生成只打印一次。

## 二、认证矩阵（8091，auth 开启、lab 关闭）

| # | 请求 | 期望 | 实测 |
|---|---|---|---|
| 1 | GET /version（公开） | 200 | 200 |
| 2 | GET /slots（无会话） | 401 | 401 |
| 3 | POST /auth/login（错误密码） | 401 | 401 |
| 4 | POST /auth/login（正确） | 200 + HttpOnly/SameSite=Lax | 200，两项均具备 |
| 5 | GET /auth/me | 200 admin | 200 admin |
| 6 | GET /slots（带会话） | 200 | 200 |
| 7 | GET /auth/users（管理员） | 200 | 200 |
| 8 | POST /auth/users（建评测员） | 201 | 201 |
| 9 | 评测员登录 | 200 | 200 |
| 10 | 评测员 GET /auth/users | 403 | 403 |
| 11 | 评测员 POST /lab/models | 403 | 403 |
| 12 | 跨站写（Origin: http://evil.example） | 403 | 403 |
| 13 | 管理员停用评测员 | 200 | 200 |
| 14 | 停用后原会话 GET /auth/me | 401 | 401 |
| 15 | 停用账号登录 | 403 | 403 |
| 16 | 退出 | 200 | 200 |
| 17 | 退出后原会话 | 401 | 401 |
| 18 | GET /auth/audit | 有记录且无凭据 | 有记录，无 password/token 字样 |
| 19 | 停用最后一个管理员 | 409 | 409 |

## 三、认证开启 + lab 业务 + 任务审计（8092）

~~~text
1. GET /lab/health 无会话                200   （公开）
2. GET /lab/jobs  无会话                 401
3. POST /auth/login                      200
4. GET /lab/jobs  带会话                 200   97 个任务
5. POST /lab/jobs/{id}/run               409   只有草稿可运行（合法拒绝，且被审计）
6. POST /lab/jobs/{id}/resume            409   冻结语料快照缺失（合法阻断，且被审计）
7. POST /lab/jobs/cefd3411.../rejudge    201   spec.operator = admin
8. GET /auth/audit?limit=5               3 条
~~~

审计实测条目（原始字段）：

~~~text
admin | POST /api/v1/lab/jobs/cefd3411.../rejudge | jobs/cefd3411... | http:201
admin | login                                   |                  | ok
admin | POST /api/v1/lab/jobs/f76ce235.../resume | jobs/f76ce235... | http:409
admin | POST /api/v1/lab/jobs/f76ce235.../run    | jobs/f76ce235... | http:409
~~~

要点：

- **被拒绝的请求同样留痕**（409 也记录），因此"谁试图做了什么"可追。
- 审计不记录请求正文、密码、令牌；结果字段只写 http 状态码。
- 任务 spec 里保存 operator，供报告与页面展示来源。

## 四、操作人可信链路

~~~text
浏览器 --(cookie)--> Go 接入层
                     1. StripIdentityHeaders：删除浏览器自带的 X-Operator / X-User 等 8 个头
                     2. 校验会话 -> 得到 user
                     3. 注入 X-Operator: <username>
                     4. 转发到 Python worker（附带私有 worker token）
Python worker --> 只接受携带私有 token 的请求，因此 X-Operator 必来自本进程
              --> 写入 spec.operator
~~~

Python 侧**不**校验该头是否被伪造：它根本收不到外部请求。这条依赖关系写在
local/lab/server.py 的注释里。

## 五、本次未覆盖

- 浏览器内的完整点击链路（本记录全部为 HTTP 层）。
- 认证开启下的生成/翻译/判题全流程（8092 只做到任务列举、被拒绝的 run/resume、成功的 rejudge）。
- 会话重启行为未单独取证；实现上会话存在 SQLite，重启不失效。
- 密码策略仍只有长度 ≥12，没有复杂度校验与首登强制改密。

## 六、复现命令

~~~powershell
go run ./cmd/admin -command bootstrap -config .\config\config.yaml
.\local-dashboard-server.exe -config <临时 config.yaml>
~~~
