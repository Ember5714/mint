"""校园墙服务端入口：python server.py"""
import os
import sqlite3

from app import create_app
from app.config import config

_DEBUG = os.getenv('FLASK_DEBUG', '').strip().lower() in ('1', 'true', 'yes')
if _DEBUG and os.getenv('CW_ENV', 'production').strip().lower() != 'development':
    raise SystemExit(
        'FATAL: 生产环境禁止开启 FLASK_DEBUG（会暴露 Werkzeug 调试控制台）。\n'
        '  本地调试请同时设置 CW_ENV=development；生产请用 gunicorn 启动。'
    )

app = create_app()

if __name__ == '__main__':
    debug = _DEBUG
    print('========================================')
    print('  匿名校园墙服务已启动（Python/Flask）')
    print(f"  前台地址:   http://localhost:{config.port}/")
    print(f"  管理后台:   http://localhost:{config.port}/admin.html")
    print(f"  超级管理员: {config.admin_username}（含实名投稿/账号管理）")
    try:
        conn = sqlite3.connect(config.db_file)
        admin_count = conn.execute('SELECT COUNT(*) FROM admins').fetchone()[0]
        conn.close()
    except Exception:
        admin_count = '?'
    print(f"  管理员数:   {admin_count}")
    print(f"  发帖限流:   同 IP {config.min_interval_ms}ms 内 1 条（匿名），每日 {config.daily_limit} 条")
    print('  审核模式:   ' + ('开启（需管理端审核后展示）' if config.moderation else '关闭（发布即展示）'))
    print(f"  数据库:     {config.db_file}")
    print(f"  数据目录:   {config.data_dir}")
    print(f"  日志输出:   {config.log_file or 'stdout/stderr（由 systemd journal 收集）'}")
    print(f"  监听地址:   {config.bind_host}:{config.port}（默认仅本机，由 nginx 反代）")
    print('========================================')
    app.run(host=config.bind_host, port=config.port, threaded=True, debug=debug)