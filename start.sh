#!/usr/bin/env bash
# 校园墙 Ubuntu / Linux 启动脚本
# 用法: ./start.sh   前台启动 Web 服务（Ctrl+C 停止）
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$ROOT"

for arg in "$@"; do
  case "$arg" in
    -h|--help)
      echo "用法: ./start.sh"
      echo "  前台启动 Web 服务（Ctrl+C 停止）"
      exit 0
      ;;
    *)
      echo "未知参数: $arg（使用 --help 查看用法）"
      exit 2
      ;;
  esac
done

need_cmd() { command -v "$1" >/dev/null 2>&1; }

# 生产部署的配置优先（与 systemd 的 EnvironmentFile 同一份文件）
ENV_FILE="${CAMPUS_WALL_ENV:-/etc/campus-wall/campus-wall.env}"
if [ -f "$ENV_FILE" ] && [ -r "$ENV_FILE" ]; then
  echo "[信息] 加载配置: $ENV_FILE"
  set -a
  # shellcheck disable=SC1090
  . "$ENV_FILE"
  set +a
else
  echo "[信息] 未找到可读的 $ENV_FILE，使用开发默认配置"
  : "${SESSION_SECRET:=dev-only-session-secret}"
  : "${ADMIN_PASSWORD:=admin123}"
  export SESSION_SECRET ADMIN_PASSWORD
fi

PY=""
pick_python() {
  # 1) 项目虚拟环境（Linux 结构为 .venv/bin/python）
  if [ -x "$ROOT/.venv/bin/python" ] && \
     "$ROOT/.venv/bin/python" -c 'import flask, bcrypt' >/dev/null 2>&1; then
    PY="$ROOT/.venv/bin/python"
    return 0
  fi
  # 2) 系统 python3 且已装依赖
  if need_cmd python3 && python3 -c 'import flask, bcrypt' >/dev/null 2>&1; then
    PY="python3"
    return 0
  fi
  return 1
}

if ! pick_python; then
  if ! need_cmd python3; then
    echo "[错误] 未找到 python3。请先安装："
    echo "  sudo apt update && sudo apt install -y python3 python3-venv python3-pip"
    exit 1
  fi
  echo "[1/3] 创建虚拟环境 .venv ..."
  if ! python3 -m venv "$ROOT/.venv"; then
    echo "[错误] 创建虚拟环境失败。Ubuntu 通常需要先安装 venv 模块："
    echo "  sudo apt install -y python3-venv"
    exit 1
  fi
  PY="$ROOT/.venv/bin/python"
  echo "[2/3] 安装依赖（flask / bcrypt）..."
  "$PY" -m pip install --upgrade pip >/dev/null 2>&1 || true
  if ! "$PY" -m pip install -r "$ROOT/requirements.txt"; then
    echo "[错误] 依赖安装失败。若 bcrypt 编译失败，请安装构建工具："
    echo "  sudo apt install -y build-essential libffi-dev python3-dev"
    exit 1
  fi
fi

if ! "$PY" -c 'import sys; raise SystemExit(0 if sys.version_info >= (3, 10) else 1)'; then
  echo "[错误] 需要 Python 3.10+，当前版本：$("$PY" -V 2>&1)"
  exit 1
fi

PORT="${PORT:-3000}"
echo "[信息] 解释器: $PY"
echo "[信息] 端口:   $PORT"
echo "[信息] 启动 Web 服务（Ctrl+C 停止）..."
exec "$PY" "$ROOT/server.py"
