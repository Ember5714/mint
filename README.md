# 校园墙（Campus Wall）

一个轻量的匿名校园墙：用户无需注册登录即可浏览、匿名发帖；服务端基于 **IP** 做发布频率限制，防止刷屏。另设有**需登录的管理后台**（分**超级管理员**与**普通管理员**两级），用于帖子审核/管理、IP 封禁、实名投稿与账号管理。通过**网页端**使用。

---

## 功能特性

- **匿名发帖**：无需登录，一键发布，任何用户都不留身份痕迹。
- **IP 限流**：同一 IP 短时间内发帖受限（默认 60s 内 1 条、每日 10 条），避免刷屏。
- **IP 封禁**：管理员可将恶意 IP 加入黑名单，禁言后无法再发帖。
- **管理后台**（需登录）：
  - 帖子列表（全部 / 已显示 / 待审核 / 已隐藏）筛选
  - 审核：通过 / 隐藏 / 恢复显示
  - **置顶**：管理员可置顶 / 取消置顶；置顶帖在前台墙上**置顶显示**并带黄色 `顶` 徽章
  - 删除帖子
  - 封禁 / 解除 IP
  - 站点统计（总数、今日新增、待审核、封禁数等）
- **角色分级**：**超级管理员**（仅 `admin`）可添加/删除管理员；**普通管理员**由超管创建，保留全部帖子/IP 管理权限。
- **实名投稿**：管理员（含超管）可实名发帖，前台墙上显示**账号名 + 「管/超管」徽标 + 头像**，立即展示、无需审核。
- **头像系统**：管理员可上传本地图片作为头像（PNG/JPEG/GIF/WebP，≤2MB），用于前台实名帖与管理面板展示。
- **账号自助**：管理员可修改自己的密码。
- **可选审核模式**：开启后帖子需管理员审核通过才对外展示。
- **评论**：访客可在帖子下匿名评论，评论独立限流（默认同 IP 10 秒/条、每日 100 条）。
- **举报**：访客可一键举报违规帖并选填理由；同 IP 对同一帖子只能举报一次，管理员在后台处理。
- **用户协议**：每次投稿前必须完整阅读《校园墙用户协议》，滚动到底部才能点「同意」，后端同步校验；协议提供 PDF 下载。
- **数据持久化**：帖子、封禁名单与管理员账号保存到本地 SQLite 单文件，重启不丢失。
- **安全性**：管理员密码 bcrypt 校验、会话 HttpOnly Cookie、前台内容经防 XSS 渲染、基础安全响应头。

---

## 技术栈

- **后端**：Python 3.10+ / Flask（`app/` 包结构）
- **生产运行**：gunicorn（单进程多线程），前置 nginx 反代
- **存储**：**SQLite**（Python 标准库 `sqlite3`，单文件 `data/campus-wall.db`），零外部数据库服务
- **会话**：Flask 签名会话 Cookie（HttpOnly / SameSite=Lax）
- **密码**：bcrypt（与既有数据兼容）
- **前端**：原生 HTML / CSS / JavaScript（无框架）
- **测试**：`tests/test_api.py`（隔离临时数据库，46 项用例）

---

## 目录结构

```
campus-wall/
├─ server.py           # 服务端入口：python server.py
├─ app/                # 后端（Flask 应用包）
│  ├─ __init__.py      # 应用工厂：会话 / 安全头 / 日志 / 错误处理
│  ├─ config.py        # 端口、限流、审核模式、超管账号等配置（可环境变量覆盖）
│  ├─ db.py            # SQLite 连接管理 + 建表 + 超管种子 + 旧 JSON 数据迁移
│  ├─ store.py         # 帖子 / 评论 / 举报 / 封禁 IP 的数据访问
│  ├─ admin_store.py   # 管理员账号库（多账号 / 角色 / 头像）
│  ├─ rate_limit.py    # 基于 IP 的内存限流（发帖 / 评论 / 举报 / 后台登录）
│  ├─ security.py      # bcrypt 密码哈希
│  ├─ iputil.py        # IP 归一化 / 掩码
│  ├─ util.py          # JSON 解析 / 客户端 IP / 时间格式化 / 业务异常
│  └─ routes.py        # 全部 HTTP 接口
├─ public/             # 前端静态资源
│  ├─ index.html       # 前台校园墙（匿名发帖 + 评论 + 举报 + 实名帖展示）
│  ├─ login.html       # 管理后台登录页
│  ├─ admin.html       # 管理面板（帖子 / 评论 / 举报 / IP / 账号）
│  ├─ agreement.pdf    # 《校园墙用户协议》PDF
│  ├─ css/style.css
│  └─ js/wall.js · login.js · admin.js
├─ scripts/
│  └─ gen_agreement_pdf.py  # 生成《校园墙用户协议》PDF 到 public/
├─ tests/test_api.py   # 接口回归测试（使用隔离的临时数据库）
├─ requirements.txt    # Python 依赖（flask、bcrypt、gunicorn）
├─ start.bat           # Windows 一键启动
├─ start.sh            # Ubuntu / Linux 启动脚本（自动建 venv、装依赖）
├─ deploy/
│  ├─ install.sh                # Ubuntu 一键安装（FHS 布局 + systemd）
│  ├─ update.sh                 # 服务器端更新（备份 → 替换 → 重启 → 失败回滚）
│  ├─ push.ps1                  # Windows 本地一键推送更新
│  ├─ push.sh                   # Linux / macOS 本地一键推送更新
│  ├─ campus-wall.service.in    # systemd 服务模板
│  └─ campus-wall.env.example   # /etc/campus-wall/campus-wall.env 示例
└─ data/                        # 运行数据（自动创建，勿提交）
   ├─ campus-wall.db            # SQLite 数据库（帖 / 评论 / 举报 / 封禁 / 管理员）
   └─ avatars/                  # 管理员上传的头像文件
```

---

## 快速开始

要求：**Python 3.10+**（开发时使用 3.10 验证）。

### Ubuntu / Linux 一键启动

```bash
cd campus-wall
chmod +x start.sh      # 首次需要
./start.sh             # 前台启动 Web 服务，Ctrl+C 停止
```

`start.sh` 会自动：挑选可用解释器（优先 `.venv/bin/python`）→ 缺失时创建虚拟环境并安装依赖 → 校验 Python ≥ 3.10 → 启动服务。

Ubuntu 上如缺少基础组件，先执行：

```bash
sudo apt update
sudo apt install -y python3 python3-venv python3-pip
```

> 若从 Windows 复制项目过来，项目内的 `.venv` 是 Windows 结构（`Scripts/`），Linux 下脚本会重新创建 `bin/` 并安装依赖；也可直接删除 `.venv` 后运行 `./start.sh`。
>
> 若提示 `bad interpreter: No such file or directory`，多半是文件被转成了 CRLF 换行，执行 `sed -i 's/\r$//' start.sh` 修复。

### Windows 一键启动

双击 **`start.bat`**（推荐，已自动处理 Python 解释器与依赖）：

1. 自动挑选一个自带 `flask` 的 Python（优先项目内 `.venv`，其次 PATH 中的 `python`，再次回退到自动构建 `.venv` 并安装依赖）。
2. 在当前窗口启动 Web 服务，浏览器访问 http://localhost:3000/ ，关闭窗口即停止服务。

> 项目自带虚拟环境 `.venv`（已预装 flask + bcrypt）。若 `python` 不在 PATH 或缺少依赖，`start.bat` 会自动处理；也可直接使用 `.venv\Scripts\python.exe` 运行。

### 手动启动

```powershell
# Windows
cd campus-wall
.venv\Scripts\python server.py      # 用项目自带虚拟环境（推荐）
# 或：python -m pip install -r requirements.txt && python server.py
```

```bash
# Ubuntu / Linux
cd campus-wall
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python server.py
```

启动后可访问：

| 入口 | 地址 |
|------|------|
| 前台校园墙 | http://localhost:3000/ |
| 管理后台 | http://localhost:3000/admin.html |

> 管理后台默认超级管理员：`admin` / `admin123`，**请尽快修改密码**（见「账号体系」「配置」）。

> **报 `No module named 'flask'`？** 说明你用的 `python` 不是预装依赖的那个（本机可能同时存在多个解释器）。用 `start.bat`（Windows）或 `./start.sh`（Ubuntu）启动即可自动选择/安装；Windows 也可改用 `.venv\Scripts\python server.py`，Linux 改用 `.venv/bin/python server.py`。给当前解释器一次性补依赖：`python -m pip install -r requirements.txt`。

---

## 接口回归测试

```powershell
# Windows
cd campus-wall
.venv\Scripts\python tests\test_api.py    # 自动使用临时数据库，不会污染真实数据
```

```bash
# Ubuntu / Linux
cd campus-wall
.venv/bin/python tests/test_api.py
```

---

## 账号体系

| 角色 | 账号 | 能力 |
|------|------|------|
| 超级管理员 | `admin`（唯一） | 全部管理功能 + 实名投稿 + 头像 + 添加/删除管理员 |
| 普通管理员 | 超管创建 | 帖子管理、IP 封禁、实名投稿、头像、改密码（**不能**添加/删除账号，删除按钮不显示、接口也强制拦 403） |

- **首次启动**自动把 `config.admin`（默认 `admin`）写入账号库并设为唯一超管。
- 普通管理员只能通过**超管**在「账号管理」页创建。
- 普通管理员不能删除超级管理员，也不能删除自己当前账号。

## 管理后台使用

浏览器打开 `http://localhost:3000/admin.html`，用管理员账号登录：

- **帖子管理**：按状态筛选，识别**实名/匿名**，对帖子执行**通过 / 隐藏 / 恢复显示 / 删除 / 封禁其 IP**。
- **IP 封禁**：输入 IP 封禁，或解除已有封禁。
- **站点统计**：查看帖子总数、今日新增、待审核、封禁 IP 数等。
- **实名投稿**：以你的真实身份（账号名 + 头像 + 管/超管徽标）发布到前台墙上，无需审核。
- **我的账号**：更换头像（上传图片）、修改自己的密码。
- **账号管理**（仅超管可见）：添加 / 删除管理员账号。

---

## 配置

所有配置集中在 `app/config.py`，也支持通过**环境变量**覆盖：

| 配置 | 默认值 | 环境变量 | 说明 |
|------|--------|----------|------|
| 端口 | `3000` | `PORT` | Web 服务端口 |
| 监听地址 | `127.0.0.1` | `BIND_HOST` | 默认仅回环，外部流量经 nginx 反代进入 |
| 会话密钥 | **必填** | `SESSION_SECRET` | 会话签名密钥，缺失时服务拒绝启动 |
| 会话 Cookie Secure | `true` | `COOKIE_SECURE` | 设为 `false` 仅在纯 HTTP 本地调试时需要 |
| 发帖最小间隔 | `60000` ms | `RATE_INTERVAL_MS` | 同 IP 连续发帖间隔 |
| 每日发帖上限 | `10` | `RATE_DAILY_LIMIT` | 同 IP 每日上限 |
| 登录失败锁定阈值 | `5` 次 | `LOGIN_MAX_FAILURES` | 窗口内失败达到该次数即锁定 |
| 登录失败统计窗口 | `600` 秒 | `LOGIN_WINDOW_SECONDS` | 失败次数统计周期 |
| 登录锁定时长 | `900` 秒 | `LOGIN_BLOCK_SECONDS` | 触发阈值后的封禁时长 |
| 审核模式 | `false` | `MODERATION` | `true` = 匿名帖需审核后展示 |
| 帖子长度上限 | `500` | — | `config.content_max_len` |
| 会话有效期 | `12` 小时 | `SESSION_LIFETIME_HOURS` | 登录会话时长 |
| 超级管理员账号 | `admin` | `ADMIN_USERNAME` | 首次启动写入账号库 |
| 超级管理员密码 | **必填** | `ADMIN_PASSWORD` | 缺失时服务拒绝启动 |
| 运行数据根目录 | `data/` | `DATA_DIR` | 生产建议 `/var/lib/campus-wall` |
| SQLite 数据库文件 | `<DATA_DIR>/campus-wall.db` | `DB_FILE` | 显式 `DB_FILE` 优先 |
| 头像目录 | `<DATA_DIR>/avatars` | `AVATAR_DIR` | 对外以 `/avatars` 访问 |
| 日志文件 | 空（stdout/stderr） | `LOG_FILE` | 生产可用 `/var/log/campus-wall/campus-wall.log` |
| 日志级别 | `INFO` | `LOG_LEVEL` | DEBUG / INFO / WARNING / ERROR |
| 日志轮转 | `5MB` / `5` 份 | `LOG_MAX_BYTES` / `LOG_BACKUP_COUNT` | 仅设置 `LOG_FILE` 时生效 |

示例：修改端口并开启审核模式：

```powershell
# Windows PowerShell
$env:PORT=8080; $env:MODERATION="true"; .venv\Scripts\python server.py
```

```bash
# Ubuntu / Linux
PORT=8080 MODERATION=true .venv/bin/python server.py
```

---

## API 概要

| 方法 | 路径 | 鉴权 | 说明 |
|------|------|------|------|
| `GET` | `/api/posts` | 否 | 前台分页浏览（只返回已显示，附评论数） |
| `POST` | `/api/posts` | 否（限流） | 匿名发帖（须携带 `agreed: true`） |
| `GET` | `/api/posts/:id/comments` | 否 | 某帖的评论列表 |
| `POST` | `/api/posts/:id/comments` | 否（限流） | 匿名评论 |
| `POST` | `/api/posts/:id/report` | 否（限流） | 举报帖子（同 IP 每帖仅一次） |
| `POST` | `/api/admin/login` | 否 | 管理员登录 |
| `POST` | `/api/admin/logout` | 是 | 退出登录 |
| `GET` | `/api/admin/me` | 是 | 当前登录态（含 role / 头像 / 是否超管） |
| `GET` | `/api/admin/users` | 超管 | 管理员列表 |
| `POST` | `/api/admin/users` | 超管 | 添加普通管理员 |
| `DELETE` | `/api/admin/users/:username` | 超管 | 删除管理员 |
| `POST` | `/api/admin/password` | 是 | 修改自己的密码 |
| `POST` | `/api/admin/post` | 是 | 实名投稿（真实身份发到前台墙上） |
| `POST` | `/api/admin/avatar` | 是 | 上传头像（dataURL，≤2MB） |
| `GET` | `/api/admin/posts` | 是 | 管理端帖子列表（含 IP / 作者） |
| `PATCH` | `/api/admin/posts/:id` | 是 | 设置状态 approved/hidden/pending |
| `PATCH` | `/api/admin/posts/:id/pin` | 是 | 置顶 / 取消置顶 |
| `DELETE` | `/api/admin/posts/:id` | 是 | 删除帖子（级联清理评论与举报） |
| `POST` | `/api/admin/posts/batch` | 是 | 批量操作（approve/hidden/pending/delete，每次 ≤200 条） |
| `GET` | `/api/admin/comments` | 是 | 评论列表 |
| `DELETE` | `/api/admin/comments/:id` | 是 | 删除评论 |
| `GET` | `/api/admin/reports` | 是 | 举报列表（可按 open/resolved 筛选） |
| `POST` | `/api/admin/reports/:id/resolve` | 是 | 标记举报已处理 |
| `DELETE` | `/api/admin/reports/:id` | 是 | 删除举报记录 |
| `GET` | `/api/admin/ips` | 是 | 被封禁 IP 列表 |
| `POST` | `/api/admin/ips/block` | 是 | 封禁 IP |
| `POST` | `/api/admin/ips/unblock` | 是 | 解除封禁 |
| `POST` | `/api/admin/ips/batch-unblock` | 是 | 批量解除封禁（每次 ≤200 个） |
| `GET` | `/api/admin/stats` | 是 | 站点统计 |

---

## 部署与安全

- **修改默认凭据**：必须通过环境变量 `ADMIN_PASSWORD`、`SESSION_SECRET` 覆盖默认账号与会话密钥。
- **反向代理（Nginx 等）**：服务默认只监听 `127.0.0.1`，仅当请求来自本机反代时才采信 `X-Forwarded-For`（取最后一段，即 nginx 追加的真实 IP），其余情况一律使用 socket 对端地址。这样即使有人直连后端端口，也无法通过伪造 `X-Forwarded-For` 绕过限流与封禁。若改为多级代理，需同步调整 `app/util.py` 的 `get_client_ip`。
- **HTTPS**：生产环境建议置于启用 TLS 的反向代理之后。会话 Cookie 默认带 `Secure` 标记（仅本地 HTTP 调试时用 `COOKIE_SECURE=false` 关闭），并下发 `Strict-Transport-Security`。
- **后台登录防爆破**：同一 IP 在 `LOGIN_WINDOW_SECONDS` 内失败 `LOGIN_MAX_FAILURES` 次即锁定 `LOGIN_BLOCK_SECONDS`，锁定期间即使口令正确也返回 429。
- **限流为进程内实现**：单进程部署即可；若多实例/多进程，请将 `app/rate_limit.py` 替换为基于 Redis 等共享存储的实现（接口保持一致）。
- **数据文件**：`data/campus-wall.db` 含发帖 IP 等隐私信息与管理员 bcrypt 密码哈希；`data/avatars/` 是用户上传的头像。数据库与头像目录均注意备份与访问权限控制。采用 SQLite WAL 模式，服务运行期间勿手动复制数据库文件。

### Ubuntu 部署（FHS 目录布局）

生产部署按 Linux 文件系统规范拆分：

| 用途 | 路径 | 说明 |
|------|------|------|
| 代码 + 虚拟环境 | `/opt/campus-wall` | 只读即可运行 |
| 配置 | `/etc/campus-wall/campus-wall.env` | `KEY=VALUE`，systemd `EnvironmentFile` |
| 运行数据 | `/var/lib/campus-wall` | SQLite 数据库、`avatars/` 头像 |
| 日志 | `/var/log/campus-wall` | 也可不落盘，直接由 journal 收集 |

一键安装（推荐）：

```bash
cd campus-wall
chmod +x deploy/install.sh
sudo ./deploy/install.sh
```

脚本会：安装 `python3-venv` 等依赖 → 复制代码到 `/opt/campus-wall` → 建虚拟环境并装依赖 → 创建数据/日志/配置目录 → 生成随机 `SESSION_SECRET` 与管理员密码 → 渲染并安装 systemd 服务 → 启动。

> 生产由 **gunicorn** 承载（`--bind 127.0.0.1:${PORT} --workers 1 --threads 8`）。必须显式写 `--bind`：gunicorn 27 在检测到 `PORT` 环境变量时会默认绑定 `0.0.0.0:$PORT`，会绕开 nginx 暴露后端。刻意不用多 worker：发帖/评论/举报/登录限流是进程内计数，多进程会让配额翻倍；单进程多线程既保证限流准确，也避免 SQLite 多进程写冲突。需要横向扩展时请先把 `app/rate_limit.py` 换成 Redis 等共享存储实现。

部署后：

```bash
systemctl status campus-wall
journalctl -u campus-wall -f                     # 方式一：journal
tail -f /var/log/campus-wall/campus-wall.log     # 方式二：文件日志（配置中已写 LOG_FILE）
```

配置模板见 `deploy/campus-wall.env.example`，关键项：

```ini
PORT=3000
DATA_DIR=/var/lib/campus-wall
LOG_FILE=/var/log/campus-wall/campus-wall.log
SESSION_SECRET=随机长字符串
ADMIN_USERNAME=admin
ADMIN_PASSWORD=强密码
```

> `LOG_FILE` 留空则只输出到 stdout/stderr，由 systemd journal 收集（推荐，无需自行管理轮转）。填写后应用会按 `LOG_MAX_BYTES` / `LOG_BACKUP_COUNT` 自动轮转；目录不可写时自动回退到 stderr，不影响启动。

### 日常更新（一键发布）

服务器端 `deploy/update.sh` 会依次：校验代码包路径 → 备份 SQLite 数据库 → 备份旧代码 → 替换代码（保留 `.venv` 与 `/var/lib` 数据）→ 用清华源更新依赖 → 重启服务 → 健康检查；启动失败会**自动回滚**到上一版本。

在开发机执行：

```powershell
# Windows：-Server / -User，或先设置环境变量 CW_SERVER / CW_USER
.\deploy\push.ps1 -Server <服务器IP> -User <SSH用户>
```

```bash
# Linux / macOS
./deploy/push.sh <服务器IP> <SSH用户>
```

首次使用前需要两件事：

1. 开发机生成部署密钥，并把公钥写入服务器 `~/.ssh/authorized_keys`。
2. 服务器 `/etc/sudoers.d/campus-wall` 允许免密执行更新脚本（仅此一条命令）：
   ```
   <SSH用户> ALL=(root) NOPASSWD: /opt/campus-wall/deploy/update.sh
   ```
   用 `visudo -cf /etc/sudoers.d/campus-wall` 校验后再使用。

未配置密钥时 `scp` / `ssh` 会提示输入密码；但 `sudo` 需要终端，建议配置上面的 NOPASSWD 规则。

更新产物：数据库备份在 `/var/lib/campus-wall/backups/`（保留最近 10 份），旧代码在 `/opt/campus-wall.bak`（确认无误后可删除）。

手动安装（不使用脚本）：把 `deploy/campus-wall.service.in` 复制到 `/etc/systemd/system/campus-wall.service`，替换其中的 `@APP_DIR@`、`@CONF_DIR@`、`@DATA_DIR@`、`@LOG_DIR@`、`@SERVICE_USER@` 占位符，再执行 `systemctl daemon-reload && systemctl enable --now campus-wall`。

> 服务单元启用了 `ProtectSystem=strict`，只有 `/var/lib/campus-wall` 与 `/var/log/campus-wall` 可写；因此**不要**把数据目录改到 `/opt` 下（除非同步调整 `ReadWritePaths`）。
>
> 限流与登录会话都是**进程内**状态，务必保持**单进程**运行（不要用多 worker 的 gunicorn/uwsgi，否则限流失效、会话随机失效）。如需多实例，请先按上文把限流与会话改为 Redis 等共享存储。

### 服务器安全基线

生产机已按下列基线加固，重装或迁移时需同步：

| 项目 | 配置 |
|------|------|
| SSH | 仅公钥认证：`/etc/ssh/sshd_config.d/00-hardening.conf` 设 `PasswordAuthentication no`、`X11Forwarding no`、`MaxAuthTries 3`（该文件必须排在 `50-cloud-init.conf` 之前，sshd 对同名参数取**首个**值） |
| 防火墙 | 只对公网放行 22/80/443；21（FTP）、888（phpMyAdmin）、40935（宝塔）、39000-40000（FTP 被动）仅放行内网网段；3000 仅内网 |
| 后端监听 | gunicorn 只绑 `127.0.0.1:3000`，外部流量必须经 nginx |
| MySQL | `/etc/my.cnf` 中 `bind-address = 127.0.0.1`，不对外暴露 3306 |
| fail2ban | `/etc/fail2ban/jail.d/sshd.local` 启用 sshd jail（5 次失败封 1 小时） |
| systemd 沙箱 | `NoNewPrivileges`、`PrivateDevices`、`ProtectKernel*`、`ProtectClock`、`RestrictNamespaces`、`RestrictSUIDSGID`、`RestrictAddressFamilies` 等，仅数据与日志目录可写 |

---

## 常见问题

- **端口被占用**：修改 `PORT` 或结束占用该端口的进程。
- **发帖提示"发得太快了"**：这是同 IP 的限流生效，等 `RATE_INTERVAL_MS` 后再试。
- **管理接口提示未登录**：服务重启后内存会话失效，重新登录即可。
- **提示"需要超级管理员权限"**：该操作（如添加/删除管理员）仅 `admin` 超级管理员可执行。
- **Ubuntu 报 `ensurepip is not available` / 无法建 venv**：安装 `sudo apt install -y python3-venv python3-pip` 后重试。
- **Ubuntu 报 `./start.sh: Permission denied`**：执行 `chmod +x start.sh`。
- **Ubuntu 报 `bad interpreter`**：文件被转成 CRLF 换行，执行 `sed -i 's/\r$//' start.sh`。
- **Ubuntu 上 `bcrypt` 安装失败**：安装构建依赖 `sudo apt install -y build-essential libffi-dev python3-dev`，或改用 `python3 -m pip install --only-binary=:all: bcrypt`。

---
