#!/usr/bin/env bash
# Install MCIBench on Ubuntu. Run as root from the unpacked bundle:
#   sudo ./install.sh
set -euo pipefail

TARGET=/opt/mcibench
BUNDLE="$(cd "$(dirname "$0")" && pwd)"

echo "==> 安装系统依赖"
export DEBIAN_FRONTEND=noninteractive
apt-get update
apt-get install -y --no-install-recommends ca-certificates curl python3 python3-numpy docker.io
systemctl enable --now docker

echo "==> 复制文件到 $TARGET"
mkdir -p "$TARGET/data"
cp -a "$BUNDLE/mcibench-server" "$TARGET/"
cp -a "$BUNDLE/web" "$TARGET/"
cp -a "$BUNDLE/local" "$TARGET/"
cp -a "$BUNDLE/MCIBench-test" "$TARGET/"
mkdir -p "$TARGET/config"
cp -a "$BUNDLE/config/config.yaml" "$TARGET/config/"
chmod +x "$TARGET/mcibench-server"

echo "==> 构建判题镜像（首次约需数分钟）"
if docker image inspect local-judge:1 >/dev/null 2>&1; then
  echo "    已存在 local-judge:1，跳过"
else
  docker build -t local-judge:1 "$TARGET/local/docker"
fi

echo "==> 安装 systemd 服务"
cp -a "$BUNDLE/mcibench.service" /etc/systemd/system/mcibench.service
systemctl daemon-reload
systemctl enable mcibench
systemctl restart mcibench
sleep 3
systemctl --no-pager --lines=5 status mcibench || true

echo "==> 自检"
curl -fsS "http://127.0.0.1:8090/api/v1/lab/health" && echo
echo "完成。对外访问需要在腾讯云防火墙放行 8090 端口。"
