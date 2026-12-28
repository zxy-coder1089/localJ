# MCIBench 展示服务

从 `dashboard/packages/web` 运行 `npm ci` 和 `VITE_SHOWCASE=1 npm run build-only`（POSIX shell），将 `dist/` 的内容放入私有目录的 `web/`。常规管理看板继续使用默认构建和 `cmd/server`。

在同一私有目录提供经审核的 `archive.json.gz`。解压后为 JSON，`Data` 将允许访问的 API 路径映射到响应对象，如 `/api/v1/eval/batches`、`/api/v1/eval/metrics?batch=<批次>` 和 `/api/v1/eval/qids?batch=<批次>`。仅放入允许登录用户查看的字段。可选的 `Trans` 按批次、题号列出模型名，详情另从本地翻译结果目录读取。无授权时省略该字段。

在 `local/dashboard/packages/server` 下执行以下命令，首次创建账号时从标准输入读取一行密码。请通过安全的输入方式提供密码。服务默认监听本机 28496 端口，对外监听需指定 `-cert` 和 `-key`。

```sh
go build -o showcase ./cmd/showcase
./showcase -dir /path/to/private -create reader
./showcase -dir /path/to/private
```

## 可选的稳定性矩阵队列

仅适用于 Linux 下固定的 `stab10_all_v2` 批次。提供工作区根目录 `MCIBENCH_ROOT`（含 `local/`）、判题镜像和 Lab 依赖。冻结 `local/results/batches/stab10_all_v2.status.json` 和 `local/results/runs/stab10_all_v2/candidates.db`，后者可用 `MCIBENCH_MATRIX_DB` 指定。将这两个文件经核实的 SHA-256 分别写入 `matrix/snapshot.json` 的 `status_sha256` 和 `db_sha256`，将状态文件的 100 个整数题号按原顺序写入 `matrix/matrix-ids.json`。快照的 qids 响应也需提供相同的 `data` 列表。

单独运行 `python3 cmd/showcase/matrix/worker.py`，为服务增加 `-matrix-store /绝对路径/matrix/matrix_store.py`。两者需共享可写的 `matrix/db/matrices/`。仅 worker 需要 Docker 权限。读取缓存不会触发计算，显式请求按题排队，使用 3 个并发任务，每组 5 份候选、5 个探针。结果通过校验后才替换缓存。快照、账号库和运行数据均需另行准备。
