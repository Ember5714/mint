"""请求辅助工具：JSON 解析、客户端 IP 识别、时间格式化、业务异常。"""
import json
from datetime import datetime

from flask import request

from .iputil import normalize_ip


class ApiError(Exception):
    """带 HTTP 状态码的业务错误，由全局 errorhandler 转成 JSON 响应。"""

    def __init__(self, status, message):
        super().__init__(message)
        self.status = status
        self.message = message


def get_body():
    """解析请求 JSON 为 dict；空体返回 {}，非法 JSON 抛 ApiError(400)。"""
    raw = request.get_data(cache=True)
    if not raw or not raw.strip():
        return {}
    try:
        parsed = json.loads(raw.decode('utf-8'))
    except (ValueError, UnicodeDecodeError):
        raise ApiError(400, '请求体不是合法的 JSON')
    return parsed if isinstance(parsed, dict) else {}


_LOOPBACK = ('127.0.0.1', '::1', '::ffff:127.0.0.1')


def get_client_ip():
    """取真实客户端 IP。

    只有当请求来自本机反向代理（nginx）时才采信 X-Forwarded-For，且取最后一段：
    nginx 会把经 realip 解析出的真实 IP 追加到末尾，攻击者伪造的值只可能出现在前面。
    其余情况一律用 socket 对端地址，避免直连后端时通过伪造 XFF 绕过限流与封禁。
    """
    peer = request.remote_addr or ''
    if peer in _LOOPBACK:
        fwd = request.headers.get('X-Forwarded-For')
        if fwd:
            parts = [p.strip() for p in fwd.split(',') if p.strip()]
            if parts:
                return normalize_ip(parts[-1])
    return normalize_ip(peer)


def format_date(ts):
    return datetime.fromtimestamp(ts / 1000).strftime('%Y-%m-%d %H:%M')