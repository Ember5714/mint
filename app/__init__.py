"""Flask 应用工厂。"""
import logging
import os
from datetime import timedelta
from logging.handlers import RotatingFileHandler

from flask import Flask, jsonify, request, send_from_directory

from . import db as database
from .config import config, PUBLIC_DIR


def create_app() -> Flask:
    app = Flask(__name__, static_folder=None)
    app.config.update(
        SECRET_KEY=config.session_secret,
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE='Lax',
        SESSION_COOKIE_SECURE=os.getenv('COOKIE_SECURE', 'true').strip().lower() != 'false',
        PERMANENT_SESSION_LIFETIME=timedelta(hours=config.session_lifetime_hours),
        MAX_CONTENT_LENGTH=config.max_content_length,
    )
    app.json.ensure_ascii = False

    _configure_logging(app)

    # 数据库初始化（建表 / 迁移 / 超管种子），并挂上每请求连接的生命周期
    database.ensure_schema()
    app.teardown_appcontext(database.close_db)

    _install_security_headers(app)
    _install_error_handlers(app)
    _install_routes(app)

    return app


def _configure_logging(app):
    """LOG_FILE 非空时写文件（轮转）；否则保持 stdout/stderr，由 systemd journal 收集。"""
    level = getattr(logging, str(config.log_level or 'INFO').upper(), logging.INFO)
    app.logger.setLevel(level)
    if not config.log_file:
        return
    log_dir = os.path.dirname(os.path.abspath(config.log_file))
    try:
        if log_dir:
            os.makedirs(log_dir, exist_ok=True)
        handler = RotatingFileHandler(
            config.log_file,
            maxBytes=config.log_max_bytes,
            backupCount=config.log_backup_count,
            encoding='utf-8',
        )
    except OSError as exc:
        app.logger.warning('日志文件不可写（%s），回退到 stdout/stderr: %s',
                           config.log_file, exc)
        return
    handler.setFormatter(logging.Formatter(
        '%(asctime)s [%(levelname)s] %(name)s: %(message)s'))
    handler.setLevel(level)
    # 挂到 root，连同 werkzeug 的访问日志一起落盘；重复创建 app 时避免重复 handler
    root = logging.getLogger()
    if not any(isinstance(h, RotatingFileHandler)
               and getattr(h, 'baseFilename', '') == os.path.abspath(config.log_file)
               for h in root.handlers):
        root.setLevel(level)
        root.addHandler(handler)


def _install_security_headers(app):
    @app.after_request
    def add_security_headers(response):
        response.headers['X-Content-Type-Options'] = 'nosniff'
        response.headers['X-Frame-Options'] = 'DENY'
        response.headers['Referrer-Policy'] = 'no-referrer'
        # 明文 HTTP 下浏览器会忽略该头，因此无需区分协议
        response.headers['Strict-Transport-Security'] = 'max-age=31536000; includeSubDomains'
        response.headers['Content-Security-Policy'] = (
            "default-src 'self'; img-src 'self' data:; "
            "style-src 'self' 'unsafe-inline'; script-src 'self'"
        )
        return response


def _install_error_handlers(app):
    @app.errorhandler(413)
    def too_large(_e):
        return jsonify({'ok': False, 'message': '请求内容过大'}), 413

    @app.errorhandler(404)
    def not_found(_e):
        if request.path.startswith('/api/'):
            return jsonify({'ok': False, 'message': '接口不存在'}), 404
        return send_from_directory(str(PUBLIC_DIR), 'index.html')

    @app.errorhandler(400)
    def bad_request(e):
        # 兼容我们的业务异常（带 message）
        msg = getattr(e, 'description', None) or '请求参数错误'
        return jsonify({'ok': False, 'message': msg}), 400

    @app.errorhandler(Exception)
    def unhandled(e):
        from .util import ApiError
        if isinstance(e, ApiError):
            return jsonify({'ok': False, 'message': e.message}), e.status
        app.logger.error('未捕获错误: %s', e, exc_info=True)
        return jsonify({'ok': False, 'message': '服务器内部错误'}), 500


def _install_routes(app):
    from .routes import bp
    app.register_blueprint(bp)