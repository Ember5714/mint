"""基于内存的限流（单进程；重启后计数重置）。

所有字典都有条目上限，超出后按最旧记录淘汰，避免公网大量独立 IP 造成内存无界增长。
"""
import threading
import time

from . import store
from .config import config

_DAY_MS = 24 * 60 * 60 * 1000
_HOUR_MS = 60 * 60 * 1000
_MAX_KEYS = config.max_tracked_ips
_LOCK = threading.Lock()
_last_post_at = {}   # ip -> 上次发帖时间戳
_recent_posts = {}   # ip -> [时间戳] 滚动 24h 窗口


def _evict_oldest(mapping, keep):
    """把映射裁剪到 keep 条以内，优先丢弃时间戳最早的条目。

    超额时一次淘汰至少 10%，而不是每次只淘汰 1 条：否则每个新键都要对
    整个字典排序，20 万独立 IP 的写入会退化成分钟级卡顿。
    """
    if len(mapping) <= keep:
        return
    excess = len(mapping) - keep
    batch = max(excess, max(1, keep // 10))
    items = sorted(mapping.items(), key=lambda kv: kv[1][-1] if isinstance(kv[1], list) and kv[1] else
                   (kv[1] if isinstance(kv[1], (int, float)) else 0))
    for key, _ in items[: min(batch, len(items))]:
        mapping.pop(key, None)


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


def _sweep(now):
    """字典过大时清理陈旧条目（调用方需持有 _LOCK）。"""
    if len(_recent_posts) <= _MAX_KEYS and len(_last_post_at) <= _MAX_KEYS:
        return
    stale = now - _HOUR_MS
    for ip in [k for k, v in _recent_posts.items() if not v or v[-1] < stale]:
        _recent_posts.pop(ip, None)
        _last_post_at.pop(ip, None)
    for ip in [k for k, v in _last_post_at.items() if v < stale]:
        _last_post_at.pop(ip, None)
    _evict_oldest(_recent_posts, _MAX_KEYS)
    _evict_oldest(_last_post_at, _MAX_KEYS)


def try_acquire(ip):
    """原子完成「检查 + 占用名额」：并发请求中只有一个能占到位置。

    返回 {'ok': True, 'token': ...} 或 {'ok': False, 'message', 'retryAfterMs'}；
    业务校验或写库失败时可调用 release(token) 撤销占用（不消耗限额）。
    """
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
        _last_post_at[ip] = now
        _recent_posts.setdefault(ip, []).append(now)
        _sweep(now)
        return {'ok': True, 'token': (ip, now, last)}


def release(token):
    """撤销一次 try_acquire 的占用（业务失败时调用，不消耗限额）。"""
    if not token:
        return
    ip, ts, prev_last = token
    with _LOCK:
        arr = _recent_posts.get(ip)
        if arr:
            if arr[-1] == ts:
                arr.pop()
            if not arr:
                _recent_posts.pop(ip, None)
        if prev_last is None:
            _last_post_at.pop(ip, None)
        else:
            _last_post_at[ip] = prev_last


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

    def try_acquire(self, ip):
        """原子完成「检查 + 占用名额」，语义与模块级 try_acquire 相同。"""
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
            self._last[ip] = now
            self._recent.setdefault(ip, []).append(now)
            if len(self._recent) > _MAX_KEYS or len(self._last) > _MAX_KEYS:
                _evict_oldest(self._recent, _MAX_KEYS)
                _evict_oldest(self._last, _MAX_KEYS)
            return {'ok': True, 'token': (ip, now, last)}

    def release(self, token):
        """撤销一次 try_acquire 的占用（业务失败时调用，不消耗限额）。"""
        if not token:
            return
        ip, ts, prev_last = token
        with self._lock:
            arr = self._recent.get(ip)
            if arr:
                if arr[-1] == ts:
                    arr.pop()
                if not arr:
                    self._recent.pop(ip, None)
            if prev_last is None:
                self._last.pop(ip, None)
            else:
                self._last[ip] = prev_last

    def clear(self, ip):
        with self._lock:
            self._last.pop(ip, None)
            self._recent.pop(ip, None)


comment_limiter = _ActionLimiter(config.comment_min_interval_ms, config.comment_daily_limit)
report_limiter = _ActionLimiter(config.report_min_interval_ms, config.report_daily_limit)


class _FailureLimiter:
    """统计失败次数，达到阈值后锁定一段时间（用于后台登录防爆破）。"""

    def __init__(self, max_failures, window_seconds, block_seconds):
        self.max_failures = max_failures
        self.window_seconds = window_seconds
        self.block_seconds = block_seconds
        self._fails = {}           # key -> [失败时间戳]
        self._blocked_until = {}   # key -> 解锁时间戳
        self._lock = threading.Lock()

    def check(self, key):
        """返回 {ok: True} 或 {ok: False, retryAfterMs}。"""
        now = time.time()
        with self._lock:
            until = self._blocked_until.get(key)
            if not until:
                return {'ok': True}
            if until > now:
                return {'ok': False, 'retryAfterMs': int((until - now) * 1000)}
            self._blocked_until.pop(key, None)
            return {'ok': True}

    def fail(self, key):
        now = time.time()
        with self._lock:
            arr = [t for t in self._fails.get(key, []) if t > now - self.window_seconds]
            arr.append(now)
            if len(arr) >= self.max_failures:
                self._blocked_until[key] = now + self.block_seconds
                self._fails.pop(key, None)
            else:
                self._fails[key] = arr
            if len(self._fails) > _MAX_KEYS or len(self._blocked_until) > _MAX_KEYS:
                cutoff = now - self.window_seconds
                for k in [k for k, v in self._fails.items() if not v or v[-1] < cutoff]:
                    self._fails.pop(k, None)
                for k in [k for k, v in self._blocked_until.items() if v < now]:
                    self._blocked_until.pop(k, None)
                _evict_oldest(self._fails, _MAX_KEYS)
                _evict_oldest(self._blocked_until, _MAX_KEYS)

    def reset(self, key):
        with self._lock:
            self._fails.pop(key, None)
            self._blocked_until.pop(key, None)


class _WindowLimiter:
    """按任意键统计窗口内事件数（后台写接口按管理员账号限流）。"""

    def __init__(self, max_events, window_seconds):
        self.max_events = max_events
        self.window_seconds = window_seconds
        self._events = {}
        self._lock = threading.Lock()

    def hit(self, key):
        now = time.time()
        with self._lock:
            arr = [t for t in self._events.get(key, []) if t > now - self.window_seconds]
            if len(arr) >= self.max_events:
                return {'ok': False,
                        'retryAfterMs': int((arr[0] + self.window_seconds - now) * 1000)}
            arr.append(now)
            self._events[key] = arr
            if len(self._events) > _MAX_KEYS:
                _evict_oldest(self._events, _MAX_KEYS)
            return {'ok': True}


login_limiter = _FailureLimiter(
    config.login_max_failures, config.login_window_seconds, config.login_block_seconds)
login_user_limiter = _FailureLimiter(
    config.login_user_max_failures, config.login_window_seconds, config.login_block_seconds)
admin_write_limiter = _WindowLimiter(config.admin_write_per_minute, 60)
