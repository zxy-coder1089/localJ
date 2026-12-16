# MySQL 实验路径依赖

本路径只用于独立 lab，不替换正式判题器或修改 `local-judge:1`。

| 依赖 | 版本、来源与许可证 | 使用方式 |
|---|---|---|
| PyMySQL | 1.1.2；[源码](https://github.com/PyMySQL/PyMySQL/tree/v1.1.2)；MIT | 使用未修改的官方 wheel，负责认证、MySQL 协议和有类型的结果解码。完整许可证见同目录 `PyMySQL-1.1.2-LICENSE.txt`。 |
| MySQL Community Server | 8.0.36；[官方 Docker 构建来源](https://github.com/docker-library/mysql)、[MySQL 源码](https://github.com/mysql/mysql-server/tree/mysql-8.0.36)；GPL-2.0（镜像还含各自许可的系统组件） | 使用官方独立容器镜像，以仓库摘要固定；不复制服务端代码进入本项目。 |

PyMySQL 官方 wheel：

```text
https://files.pythonhosted.org/packages/7c/4c/ad33b92b9864cbde84f259d5df035a6447f91891f5be77788e2a3892bce3/pymysql-1.1.2-py3-none-any.whl
SHA-256: e6b1d89711dd51f8f74b1631fe08f039e7d76cf67a42a323d3178f0f25762ed9
```

`tools/prepare_mysql_runtime.py` 验证镜像中的服务版本和 wheel 指纹后生成 `lab/data/mysql_runtime.json`；每次实际执行再次验证，结果冻结镜像摘要、服务版本、客户端指纹、执行器指纹、SQL mode、collation、预算和 schema 推断限制。依赖未准备完成时保留代码并报告判题未完成，不退回 SQLite 冒充原生 MySQL。
