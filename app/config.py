"""站点配置。全部可用环境变量覆盖，与旧 Node 版 config.js 保持一致的语义。"""
import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
PUBLIC_DIR = BASE_DIR / 'public'
DATA_DIR = BASE_DIR / 'data'


def _int_env(name, default):
    raw = os.getenv(name, '')
    try:
        return int(raw)
    except (TypeError, ValueError):
        return default


def _bool_env(name):
    return os.getenv(name, '').strip().lower() == 'true'


def _required_env(name, hint):
    """关键配置缺失时直接拒绝启动，避免静默回退到代码里的开发默认值。"""
    val = os.getenv(name, '').strip()
    if not val:
        raise SystemExit(
            f'FATAL: 缺少必需的环境变量 {name}\n'
            f'  {hint}\n'
            f'  生产环境请在 /etc/campus-wall/campus-wall.env 中配置；\n'
            f'  本地开发请显式设置该变量（参考 start.bat / start.sh）。'
        )
    return val


class Config:
    port = _int_env('PORT', 3000)
    # 默认只监听回环，外部流量必须经 nginx 反代进入，避免绕过限流与 IP 清洗
    bind_host = os.getenv('BIND_HOST', '127.0.0.1')
    # 生产环境必须覆盖：缺失则拒绝启动
    session_secret = _required_env(
        'SESSION_SECRET', '会话签名密钥，缺失时任何人都能伪造管理员会话。')

    # 运行数据根目录。开发默认 data/；生产（Ubuntu）建议 /var/lib/campus-wall
    data_dir = os.getenv('DATA_DIR', str(DATA_DIR))

    # SQLite 数据库文件（显式 DB_FILE 优先，否则落在 data_dir 下）
    db_file = os.getenv('DB_FILE', os.path.join(data_dir, 'campus-wall.db'))

    # 管理员头像目录（对外以 /avatars 访问）
    avatar_dir = os.getenv('AVATAR_DIR', os.path.join(data_dir, 'avatars'))

    # 帖子配图目录（对外以 /post-images 访问）
    post_image_dir = os.getenv('POST_IMAGE_DIR', os.path.join(data_dir, 'post-images'))
    post_image_max_bytes = 2 * 1024 * 1024

    # ACME HTTP-01 验证文件目录（certbot --webroot 指向 data_dir 即可）
    acme_dir = os.getenv('ACME_DIR', os.path.join(data_dir, '.well-known', 'acme-challenge'))

    # 日志文件。留空则输出到 stdout/stderr，由 systemd journal 收集
    log_file = os.getenv('LOG_FILE', '')
    log_level = os.getenv('LOG_LEVEL', 'INFO')
    log_max_bytes = _int_env('LOG_MAX_BYTES', 5 * 1024 * 1024)
    log_backup_count = _int_env('LOG_BACKUP_COUNT', 5)

    # 是否开启「发帖需审核」（默认关闭：发布即显示，管理后台仍可隐藏/删除）
    moderation = _bool_env('MODERATION')

    # 基于 IP 的匿名发帖限流
    min_interval_ms = _int_env('RATE_INTERVAL_MS', 60 * 1000)  # 同一 IP 两次发帖最小间隔
    daily_limit = _int_env('RATE_DAILY_LIMIT', 10)             # 同一 IP 24h 滚动窗口上限

    # 评论限流（独立于发帖）
    comment_min_interval_ms = _int_env('COMMENT_INTERVAL_MS', 10 * 1000)
    comment_daily_limit = _int_env('COMMENT_DAILY_LIMIT', 100)

    # 举报限流（独立于发帖；同 IP 对同一帖子另有数据库级去重）
    report_min_interval_ms = _int_env('REPORT_INTERVAL_MS', 30 * 1000)
    report_daily_limit = _int_env('REPORT_DAILY_LIMIT', 50)

    # 后台登录防爆破：窗口内失败次数达到阈值后锁定该 IP
    login_max_failures = _int_env('LOGIN_MAX_FAILURES', 5)
    # 同一账号在窗口内的失败上限（防止轮换 IP 爆破单一账号）
    login_user_max_failures = _int_env('LOGIN_USER_MAX_FAILURES', 20)
    login_window_seconds = _int_env('LOGIN_WINDOW_SECONDS', 600)
    login_block_seconds = _int_env('LOGIN_BLOCK_SECONDS', 900)

    # 后台写接口按管理员账号限流（次/分钟）
    admin_write_per_minute = _int_env('ADMIN_WRITE_PER_MINUTE', 120)

    # 额外信任的请求来源（逗号分隔；默认只信任 Host 头，通常无需配置）
    allowed_origins = [o.strip() for o in os.getenv('ALLOWED_ORIGINS', '').split(',') if o.strip()]

    # 内存限流字典跟踪的 IP 上限，超出后淘汰最旧条目，避免内存无界增长
    max_tracked_ips = _int_env('MAX_TRACKED_IPS', 20000)

    # 帖子内容限制
    content_max_len = 500

    # 初始超级管理员账号（唯一超管，仅首次启动进入账号库；生产环境必须通过环境变量覆盖）
    admin_username = os.getenv('ADMIN_USERNAME', 'admin')
    admin_password = _required_env(
        'ADMIN_PASSWORD', '超级管理员初始口令，缺失时账号库无法安全初始化。')

    # 会话有效期（小时）
    session_lifetime_hours = int(os.getenv('SESSION_LIFETIME_HOURS', '12'))

    # ALTCHA 人机验证（工作量证明）：密钥缺省复用会话密钥；cost 为 PBKDF2 迭代次数
    altcha_hmac_key = os.getenv('ALTCHA_HMAC_KEY') or session_secret
    altcha_cost = _int_env('ALTCHA_COST', 10000)
    altcha_max_age_seconds = _int_env('ALTCHA_MAX_AGE_SECONDS', 600)

    # 头像大小上限与上传体积上限
    avatar_max_bytes = 2 * 1024 * 1024
    max_content_length = 4 * 1024 * 1024


config = Config()