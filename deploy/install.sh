#!/usr/bin/env bash
# 校园墙 Ubuntu 安装脚本（按 FHS 布局部署）
#   /opt/campus-wall        代码 + Python 虚拟环境
#   /etc/campus-wall        配置（campus-wall.env）
#   /var/lib/campus-wall    运行数据（SQLite 数据库、头像）
#   /var/log/campus-wall    日志
#
# 用法：sudo ./deploy/install.sh
# 可用环境变量覆盖：APP_DIR / CONF_DIR / DATA_DIR / LOG_DIR / SERVICE_USER
set -euo pipefail

APP_NAME=campus-wall
APP_DIR="${APP_DIR:-/opt/$APP_NAME}"
CONF_DIR="${CONF_DIR:-/etc/$APP_NAME}"
DATA_DIR="${DATA_DIR:-/var/lib/$APP_NAME}"
LOG_DIR="${LOG_DIR:-/var/log/$APP_NAME}"
SERVICE_USER="${SERVICE_USER:-www-data}"
PIP_INDEX="${PIP_INDEX_URL:-https://pypi.tuna.tsinghua.edu.cn/simple}"
ENV_FILE="$CONF_DIR/campus-wall.env"
UNIT_FILE="/etc/systemd/system/$APP_NAME.service"

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SRC="$(cd "$SCRIPT_DIR/.." && pwd)"

if [ "$(id -u)" -ne 0 ]; then
  echo "[错误] 需要 root 权限：sudo ./deploy/install.sh"
  exit 1
fi

# 自更新保护：在 APP_DIR 内执行时先复制到 /tmp 再重入，避免同步代码时把自己截断
SELF="$(readlink -f "$0")"
if [ "$SELF" = "$APP_DIR/deploy/install.sh" ] && [ "${CW_REEXEC:-}" != "1" ]; then
  TMP_SELF="$(mktemp /tmp/campus-wall-install.XXXXXX.sh)"
  cp "$SELF" "$TMP_SELF"
  chmod 700 "$TMP_SELF"
  CW_REEXEC=1 exec "$TMP_SELF" "$@"
fi

if ! id "$SERVICE_USER" >/dev/null 2>&1; then
  echo "[错误] 系统用户 $SERVICE_USER 不存在。可用 SERVICE_USER=xxx 指定其他用户。"
  exit 1
fi

echo "[1/6] 安装系统依赖 ..."
apt-get update -qq
apt-get install -y -qq python3 python3-venv python3-pip >/dev/null

echo "[2/6] 部署代码到 $APP_DIR ..."
mkdir -p "$APP_DIR"
# 清空旧代码（保留虚拟环境与本地 data/），避免源包中已删除的文件残留
find "$APP_DIR" -mindepth 1 -maxdepth 1 \
  ! -name '.venv' ! -name 'data' -exec rm -rf {} +
tar -C "$SRC" \
  --exclude='.venv' --exclude='data' \
  --exclude='.git' --exclude='__pycache__' \
  --exclude='*.pyc' --exclude='server.log' \
  -cf - . | tar -C "$APP_DIR" -xf -
# Windows 打包的 tar 会带 0666/0777 权限位，统一收敛（.venv 内的可执行位不能动）
find "$APP_DIR" -path "$APP_DIR/.venv" -prune -o -type d -exec chmod 755 {} +
find "$APP_DIR" -path "$APP_DIR/.venv" -prune -o -type f -exec chmod 644 {} +
chmod 755 "$APP_DIR"/start.sh "$APP_DIR"/deploy/*.sh
# sudo 免密规则指向 update.sh，必须保证普通用户不可改写
chown -R root:root "$APP_DIR"

echo "[3/6] 创建虚拟环境并安装依赖 ..."
if [ ! -x "$APP_DIR/.venv/bin/python" ]; then
  python3 -m venv "$APP_DIR/.venv"
fi
"$APP_DIR/.venv/bin/pip" install -i "$PIP_INDEX" --upgrade pip >/dev/null 2>&1 || true
"$APP_DIR/.venv/bin/pip" install -i "$PIP_INDEX" -r "$APP_DIR/requirements.txt"

echo "[4/6] 创建目录与配置 ..."
install -d -o "$SERVICE_USER" -g "$SERVICE_USER" -m 0750 "$DATA_DIR" "$LOG_DIR"
install -d -o root -g "$SERVICE_USER" -m 0750 "$CONF_DIR"

if [ ! -f "$ENV_FILE" ]; then
  SECRET="$(python3 -c 'import secrets; print(secrets.token_hex(32))')"
  ADMIN_PASS="$(python3 -c 'import secrets; print(secrets.token_urlsafe(12))')"
  cat > "$ENV_FILE" <<EOF
# 校园墙配置（systemd EnvironmentFile：KEY=VALUE，勿加 export）
PORT=3000
DATA_DIR=$DATA_DIR
LOG_FILE=$LOG_DIR/campus-wall.log
LOG_LEVEL=INFO
SESSION_SECRET=$SECRET
ADMIN_USERNAME=admin
ADMIN_PASSWORD=$ADMIN_PASS
MODERATION=false
RATE_INTERVAL_MS=60000
RATE_DAILY_LIMIT=10
EOF
  chown root:"$SERVICE_USER" "$ENV_FILE"
  chmod 0640 "$ENV_FILE"
  echo "      已生成配置: $ENV_FILE"
  echo "      管理员密码: $ADMIN_PASS  （请妥善保存）"
else
  echo "      配置已存在，保持不动: $ENV_FILE"
fi

echo "[5/6] 安装 systemd 服务 ..."
sed -e "s|@APP_DIR@|$APP_DIR|g" \
    -e "s|@CONF_DIR@|$CONF_DIR|g" \
    -e "s|@DATA_DIR@|$DATA_DIR|g" \
    -e "s|@LOG_DIR@|$LOG_DIR|g" \
    -e "s|@SERVICE_USER@|$SERVICE_USER|g" \
    "$SRC/deploy/campus-wall.service.in" > "$UNIT_FILE"
chmod 0644 "$UNIT_FILE"
systemctl daemon-reload

echo "[6/6] 启动服务 ..."
systemctl enable "$APP_NAME" >/dev/null
systemctl restart "$APP_NAME"
sleep 1
systemctl --no-pager --lines=0 status "$APP_NAME" || true

PORT_VALUE="$(grep -E '^PORT=' "$ENV_FILE" | head -n1 | cut -d= -f2 || true)"
echo
echo "部署完成。"
echo "  前台地址: http://<服务器IP>:${PORT_VALUE:-3000}/"
echo "  管理后台: http://<服务器IP>:${PORT_VALUE:-3000}/admin.html"
echo "  配置:     $ENV_FILE"
echo "  数据:     $DATA_DIR"
echo "  日志:     journalctl -u $APP_NAME -f    或    tail -f $LOG_DIR/campus-wall.log"
