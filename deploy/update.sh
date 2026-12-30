#!/usr/bin/env bash
# 服务器端更新脚本：用新的代码包替换 /opt/campus-wall 并重启服务
# 用法：sudo /opt/campus-wall/deploy/update.sh /tmp/campus-wall-YYYYmmdd-HHMMSS.tar.gz
set -Eeuo pipefail

APP_NAME=campus-wall
APP_DIR="${APP_DIR:-/opt/$APP_NAME}"
DATA_DIR="${DATA_DIR:-/var/lib/$APP_NAME}"
CONF_DIR="${CONF_DIR:-/etc/$APP_NAME}"
PIP_INDEX="${PIP_INDEX_URL:-https://pypi.tuna.tsinghua.edu.cn/simple}"
BACKUP_DIR="$DATA_DIR/backups"
PKG="${1:-}"

# 自更新保护：在 APP_DIR 内执行时先复制到 /tmp 再重入，避免同步代码时把自己截断
SELF="$(readlink -f "$0")"
if [ "$SELF" = "$APP_DIR/deploy/update.sh" ] && [ "${CW_REEXEC:-}" != "1" ]; then
  TMP_SELF="$(mktemp /tmp/campus-wall-update.XXXXXX.sh)"
  cp "$SELF" "$TMP_SELF"
  chmod 700 "$TMP_SELF"
  CW_REEXEC=1 exec "$TMP_SELF" "$@"
fi

if [ -z "$PKG" ] || [ ! -f "$PKG" ]; then
  echo "用法: sudo $0 <代码包.tar.gz>"
  exit 1
fi

# 拒绝绝对路径与 .. 路径，避免解压越界
if tar -tzf "$PKG" | grep -Eq '(^/|(^|/)\.\./)'; then
  echo "[错误] 代码包包含非法路径，已中止。"
  exit 1
fi

TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT

normalize_permissions() {
  # Windows 打包的 tar 会带 0666/0777 权限位，统一收敛（.venv 内的可执行位不能动）
  find "$APP_DIR" -path "$APP_DIR/.venv" -prune -o -type d -exec chmod 755 {} +
  find "$APP_DIR" -path "$APP_DIR/.venv" -prune -o -type f -exec chmod 644 {} +
  chmod 755 "$APP_DIR"/start.sh "$APP_DIR"/deploy/*.sh
  # sudo 免密规则指向 update.sh，必须保证普通用户不可改写
  chown -R root:root "$APP_DIR"
}

rollback() {
  trap - ERR
  echo "[错误] 更新失败，回滚到上一版本 ..."
  rm -rf "$APP_DIR"
  mv "$APP_DIR.bak" "$APP_DIR"
  normalize_permissions
  systemctl restart "$APP_NAME" || true
  sleep 1
  if systemctl is-active --quiet "$APP_NAME"; then
    echo "已回滚，服务恢复正常。"
  else
    echo "[严重] 回滚后服务仍未启动，请人工检查：journalctl -u $APP_NAME -n 50"
  fi
}

echo "[1/6] 解压代码包 ..."
tar -xzf "$PKG" -C "$TMP"
SRC="$TMP"
if [ ! -f "$SRC/server.py" ]; then
  inner="$(find "$TMP" -maxdepth 2 -name server.py -printf '%h\n' | head -n1)"
  [ -n "$inner" ] && SRC="$inner"
fi
if [ ! -f "$SRC/server.py" ]; then
  echo "[错误] 代码包内未找到 server.py"
  exit 1
fi

echo "[2/6] 备份数据库 ..."
mkdir -p "$BACKUP_DIR"
if [ -f "$DATA_DIR/campus-wall.db" ]; then
  STAMP="$(date +%Y%m%d-%H%M%S)"
  python3 - "$DATA_DIR/campus-wall.db" "$BACKUP_DIR/campus-wall-$STAMP.db" <<'PY'
import sqlite3
import sys

src, dst = sys.argv[1], sys.argv[2]
with sqlite3.connect(src) as a, sqlite3.connect(dst) as b:
    a.backup(b)
PY
  echo "      已备份: $BACKUP_DIR/campus-wall-$STAMP.db"
  ls -1t "$BACKUP_DIR"/campus-wall-*.db 2>/dev/null | tail -n +11 | xargs -r rm -f
fi

echo "[3/6] 备份旧代码 ..."
rm -rf "$APP_DIR.bak"
cp -a "$APP_DIR" "$APP_DIR.bak"

# 从这一步起 APP_DIR 会被改动：任何失败都回滚
trap 'rollback; exit 1' ERR

echo "[4/6] 同步代码 ..."
# 先清空旧代码（保留虚拟环境与本地 data/），避免源包中已删除的文件残留在服务器上
find "$APP_DIR" -mindepth 1 -maxdepth 1 \
  ! -name '.venv' ! -name 'data' -exec rm -rf {} +
tar -C "$SRC" \
  --exclude='.venv' --exclude='data' \
  --exclude='.git' --exclude='__pycache__' \
  --exclude='*.pyc' --exclude='server.log' \
  -cf - . | tar -C "$APP_DIR" -xf -
normalize_permissions

echo "[5/6] 更新依赖 ..."
if [ ! -x "$APP_DIR/.venv/bin/pip" ]; then
  python3 -m venv "$APP_DIR/.venv"
fi
"$APP_DIR/.venv/bin/pip" install -i "$PIP_INDEX" -q -r "$APP_DIR/requirements.txt"

echo "[6/6] 重启并检查服务 ..."
PORT_VALUE="$(grep -E '^PORT=' "$CONF_DIR/$APP_NAME.env" 2>/dev/null | head -n1 | cut -d= -f2 || true)"
PORT_VALUE="${PORT_VALUE:-3000}"

# systemctl restart 失败时 set -e 会直接退出，先兜住，统一走健康检查判定
systemctl restart "$APP_NAME" || echo "[警告] systemctl restart 返回非零，继续健康检查 ..."
sleep 2

HEALTHY=1
if ! systemctl is-active --quiet "$APP_NAME"; then
  HEALTHY=0
fi
if [ "$HEALTHY" = 1 ] && command -v curl >/dev/null 2>&1; then
  code="$(curl -s -o /dev/null -w '%{http_code}' --max-time 5 "http://127.0.0.1:$PORT_VALUE/api/posts" || true)"
  echo "      健康检查 /api/posts -> HTTP $code"
  [ "$code" = "200" ] || HEALTHY=0
fi

if [ "$HEALTHY" = 0 ]; then
  rollback
  exit 1
fi

echo "更新完成。旧版本保留在 $APP_DIR.bak（确认无误后可删除）。"
