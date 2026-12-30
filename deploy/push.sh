#!/usr/bin/env bash
# 一键把当前代码更新到 Ubuntu 服务器并重启服务（Linux/macOS）
# 用法: ./deploy/push.sh <服务器> <用户名>（或设置 CW_SERVER / CW_USER）
set -euo pipefail

SERVER="${1:-${CW_SERVER:-}}"
USER_NAME="${2:-${CW_USER:-}}"
if [ -z "$SERVER" ] || [ -z "$USER_NAME" ]; then
  echo "[错误] 请指定服务器与用户名：./deploy/push.sh <服务器> <用户名>，或设置 CW_SERVER / CW_USER"
  exit 1
fi
PORT="${SSH_PORT:-22}"
KEY="${SSH_KEY:-$HOME/.ssh/campus_wall_deploy}"

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
STAMP="$(date +%Y%m%d-%H%M%S)"
PKG="/tmp/campus-wall-$STAMP.tar.gz"
REMOTE="/tmp/campus-wall-$STAMP.tar.gz"

if [ ! -f "$KEY" ]; then
  ALT="$(dirname "$ROOT")/.deploy-keys/campus_wall_deploy"
  if [ -f "$ALT" ]; then
    KEY="$ALT"
  else
    echo "[错误] 未找到部署私钥。请用 SSH_KEY=/path/to/key 指定。"
    exit 1
  fi
fi

echo "[1/3] 打包项目 ..."
tar -czf "$PKG" -C "$ROOT" \
  --exclude=.venv --exclude=data \
  --exclude=.git --exclude=__pycache__ \
  --exclude='*.pyc' --exclude=server.log .
trap 'rm -f "$PKG"' EXIT

SSH_OPTS=(-o BatchMode=yes -o ConnectTimeout=10 -o StrictHostKeyChecking=accept-new)

echo "[2/3] 上传代码包 ..."
scp -P "$PORT" "${SSH_OPTS[@]}" -i "$KEY" "$PKG" "$USER_NAME@$SERVER:$REMOTE"

echo "[3/3] 远程更新并重启 ..."
ssh -p "$PORT" "${SSH_OPTS[@]}" -i "$KEY" \
  "$USER_NAME@$SERVER" "sudo /opt/campus-wall/deploy/update.sh $REMOTE; rc=\$?; rm -f $REMOTE; exit \$rc"

echo "更新完成: http://$SERVER:3000/"
