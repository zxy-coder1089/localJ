# Ubuntu 部署说明

## 需要什么

| 项 | 说明 |
|---|---|
| 系统 | Ubuntu 22.04 / 24.04，root 权限 |
| 磁盘 | 至少 8 GB（判题镜像约 2.7 GB） |
| 内存 | 建议 2 GB 以上；判题时 Docker 会占用一部分 |
| 网络 | 能访问模型 API（如果不跑生成，可只做本地判题） |

## 三个动作

1. 上传本目录到服务器，例如 /root/mcibench-bundle/；
2. 执行：sudo bash install.sh
   （Windows 打包的 tar 不保留可执行位，用 bash 调用即可，脚本内部会给二进制补 chmod +x）
3. 在腾讯云控制台 → 防火墙，放行 **TCP 8090**。

然后访问 http://<公网IP>:8090/ 。

## 会做什么

install.sh 依次：装 python3-numpy 与 docker → 复制到 /opt/mcibench → 用 local/docker 构建判题镜像 local-judge:1 → 注册并启动 systemd 服务 → 自检 /api/v1/lab/health。

## 注意

- **判题镜像是现构建的**，与开发机上的冻结镜像 sha256 不同（内容一致、构建时间不同）。若要严格一致，需要传 docker save 的归档。
- 数据库是全新的：/opt/mcibench/data 下会自动生成 local.db、lab.sqlite3。历史任务与统计不会带过来。
- 模型凭据需要在本机的配置或界面里重新录入。
- 认证默认关闭；启用前先执行：
  sudo -u root /opt/mcibench/mcibench-server -config /opt/mcibench/config/config.yaml
  然后用 cmd/admin bootstrap 建账号（见仓库里的部署说明）。

## 打包时的已知瑕疵

MCIBench-test/solutions/reference/1806/1806_JavaScript_ans1.txt 在 Windows 上用 tar 打包时反复报
「Can't add archive to itself」而未被纳入（33,636 个文件中缺 1 个）。该题的 ans2 变体在包内，且 q1806
不在准入目录（132 题）内，对判题没有影响。若需要完整参考集，单独 scp 这一个文件即可。
