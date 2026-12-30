"""基于 IP 的内存限流（服务重启后重置；单进程足够）。"""
import threading
import time

from . import store
from .config import config

_DAY_MS = 24 * 60 * 60 * 1000
_LOCK = threading.Lock()
_last_post_at = {}   # ip -> 上次发帖时间戳
_recent_posts = {}   # ip -> [时间戳] 滚动 24h 窗口


def _prune(ip, now):
    arr = _recent_posts.get(ip)
    if not arr:
        return []
    kept_from = now - _DAY_MS
    kept = [t for t in arr if t > kept_from]
    if kept:
        _recent_posts[ip] = kept
    else:
        _recent_posts.pop(ip, None)
    return kept


def check(ip):
    """返回 {ok: True} 或 {ok: False, message, retryAfterMs}。"""
    if not ip:
        return {'ok': False, 'message': '无法识别客户端 IP'}
    if store.is_blocked(ip):
        return {'ok': False, 'message': '你的 IP 已被站点管理员禁止发言'}
    now = int(time.time() * 1000)
    min_iv = config.min_interval_ms
    with _LOCK:
        last = _last_post_at.get(ip)
        if last and now - last < min_iv:
            return {'ok': False, 'message': '发得太快了，请稍后再试',
                    'retryAfterMs': min_iv - (now - last)}
        recent = _prune(ip, now)
        if len(recent) >= config.daily_limit:
            oldest = sorted(recent)[0]
            window_end = oldest + _DAY_MS
            return {'ok': False,
                    'message': f'今天已发布 {config.daily_limit} 条，达到每日上限',
                    'retryAfterMs': max(0, window_end - now)}
        return {'ok': True}


def record(ip):
    now = int(time.time() * 1000)
    with _LOCK:
        _last_post_at[ip] = now
        _recent_posts.setdefault(ip, []).append(now)


def clear(ip):
    with _LOCK:
        _last_post_at.pop(ip, None)
        _recent_posts.pop(ip, None)


class _ActionLimiter:
    """通用按 IP 限流器，供评论 / 举报等非发帖动作独立使用（与发帖配额互不影响）。"""

    def __init__(self, min_interval_ms, daily_limit):
        self.min_interval_ms = min_interval_ms
        self.daily_limit = daily_limit
        self._last = {}
        self._recent = {}
        self._lock = threading.Lock()

    def _prune(self, ip, now):
        arr = self._recent.get(ip)
        if not arr:
            return []
        kept = [t for t in arr if t > now - _DAY_MS]
        if kept:
            self._recent[ip] = kept
        else:
            self._recent.pop(ip, None)
        return kept

    def check(self, ip):
        if not ip:
            return {'ok': False, 'message': '无法识别客户端 IP'}
        if store.is_blocked(ip):
            return {'ok': False, 'message': '你的 IP 已被站点管理员禁止发言'}
        now = int(time.time() * 1000)
        with self._lock:
            last = self._last.get(ip)
            if last and now - last < self.min_interval_ms:
                return {'ok': False, 'message': '操作太频繁，请稍后再试',
                        'retryAfterMs': self.min_interval_ms - (now - last)}
            recent = self._prune(ip, now)
            if self.daily_limit and len(recent) >= self.daily_limit:
                oldest = sorted(recent)[0]
                return {'ok': False,
                        'message': f'今日操作已达上限（{self.daily_limit} 次）',
                        'retryAfterMs': max(0, oldest + _DAY_MS - now)}
            return {'ok': True}

    def record(self, ip):
        now = int(time.time() * 1000)
        with self._lock:
            self._last[ip] = now
            self._recent.setdefault(ip, []).append(now)

    def clear(self, ip):
        with self._lock:
            self._last.pop(ip, None)
            self._recent.pop(ip, None)


comment_limiter = _ActionLimiter(config.comment_min_interval_ms, config.comment_daily_limit)
report_limiter = _ActionLimiter(config.report_min_interval_ms, config.report_daily_limit)


class _FailureLimiter:
    """按 IP 统计失败次数，达到阈值后锁定一段时间（用于后台登录防爆破）。"""

    def __init__(self, max_failures, window_seconds, block_seconds):
        self.max_failures = max_failures
        self.window_seconds = window_seconds
        self.block_seconds = block_seconds
        self._fails = {}           # ip -> [失败时间戳]
        self._blocked_until = {}   # ip -> 解锁时间戳
        self._lock = threading.Lock()

    def check(self, ip):
        """返回 {ok: True} 或 {ok: False, retryAfterMs}。"""
        now = time.time()
        with self._lock:
            until = self._blocked_until.get(ip)
            if not until:
                return {'ok': True}
            if until > now:
                return {'ok': False, 'retryAfterMs': int((until - now) * 1000)}
            self._blocked_until.pop(ip, None)
            return {'ok': True}

    def fail(self, ip):
        now = time.time()
        with self._lock:
            arr = [t for t in self._fails.get(ip, []) if t > now - self.window_seconds]
            arr.append(now)
            if len(arr) >= self.max_failures:
                self._blocked_until[ip] = now + self.block_seconds
                self._fails.pop(ip, None)
            else:
                self._fails[ip] = arr

    def reset(self, ip):
        with self._lock:
            self._fails.pop(ip, None)
            self._blocked_until.pop(ip, None)


login_limiter = _FailureLimiter(
    config.login_max_failures, config.login_window_seconds, config.login_block_seconds)