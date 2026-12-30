"""全部 HTTP 接口路由（前台 + 管理后台），与旧 Node 版契约完全一致。"""
import base64
import os
import re
import time
from functools import wraps

from flask import Blueprint, jsonify, request, session, send_from_directory

from . import admin_store as admins
from . import rate_limit as limiter
from . import store
from .config import config, PUBLIC_DIR
from .iputil import mask_ip, normalize_ip
from .util import format_date, get_body, get_client_ip

bp = Blueprint('api', __name__)

_DATA_URL_RE = re.compile(r'^data:image/(png|jpeg|jpg|gif|webp);base64,([A-Za-z0-9+/=]+)$')


# ---------- 鉴权中间件 ----------

def _current_admin():
    return session.get('admin') or None


def require_auth(view):
    @wraps(view)
    def wrapper(*args, **kwargs):
        admin = _current_admin()
        if not admin:
            return jsonify({'ok': False, 'message': '未登录或会话已过期'}), 401
        return view(*args, **kwargs)
    return wrapper


def require_super(view):
    @wraps(view)
    def wrapper(*args, **kwargs):
        admin = _current_admin()
        if not admin:
            return jsonify({'ok': False, 'message': '未登录或会话已过期'}), 401
        if admin.get('role') != 'super':
            return jsonify({'ok': False, 'message': '需要超级管理员权限'}), 403
        return view(*args, **kwargs)
    return wrapper


def _post_created(post):
    post['createdText'] = format_date(post['createdAt'])
    return post


# ---------- 前台：匿名/实名发帖 ----------

@bp.get('/api/posts')
def api_posts():
    page = max(1, int(request.args.get('page') or 1))
    page_size = min(50, max(1, int(request.args.get('pageSize') or 20)))
    data = store.list_public(page, page_size)
    data['rows'] = [_post_created(r) for r in data['rows']]
    return jsonify({'ok': True, **data})


@bp.post('/api/posts')
def api_post():
    # 先解析 JSON（与 Node 版一致：json 中间件在任何业务逻辑前执行），非法 JSON 即返回 400
    body = get_body()
    ip = get_client_ip()
    if body.get('agreed') is not True:
        return jsonify({'ok': False, 'message': '请先阅读并同意《校园墙用户协议》'}), 400
    blocked = limiter.check(ip)
    if not blocked['ok']:
        return jsonify({'ok': False, 'message': blocked['message'],
                        'retryAfterMs': blocked.get('retryAfterMs', 0)}), 429

    content = str(body.get('content') or '').strip()[:config.content_max_len]
    if not content:
        return jsonify({'ok': False, 'message': '内容不能为空'}), 400

    post = store.create_post(content, ip)
    limiter.record(ip)
    message = '发布成功，需审核后展示' if config.moderation else '发布成功'
    return jsonify({'ok': True, 'message': message, 'post': _post_created(post)}), 201


# ---------- 前台：评论 ----------

@bp.get('/api/posts/<post_id>/comments')
def api_comments(post_id):
    if not store.get_post(post_id):
        return jsonify({'ok': False, 'message': '帖子不存在'}), 404
    return jsonify({'ok': True, 'comments': store.list_comments(post_id)})


@bp.post('/api/posts/<post_id>/comments')
def api_comment(post_id):
    body = get_body()
    ip = get_client_ip()
    blocked = limiter.comment_limiter.check(ip)
    if not blocked['ok']:
        return jsonify({'ok': False, 'message': blocked['message'],
                        'retryAfterMs': blocked.get('retryAfterMs', 0)}), 429
    if not store.get_post(post_id):
        return jsonify({'ok': False, 'message': '帖子不存在'}), 404
    content = str(body.get('content') or '').strip()[:config.content_max_len]
    if not content:
        return jsonify({'ok': False, 'message': '内容不能为空'}), 400
    comment = store.create_comment(post_id, content, ip)
    limiter.comment_limiter.record(ip)
    return jsonify({'ok': True, 'message': '评论成功', 'comment': comment}), 201


# ---------- 前台：举报 ----------

@bp.post('/api/posts/<post_id>/report')
def api_report(post_id):
    body = get_body()
    ip = get_client_ip()
    blocked = limiter.report_limiter.check(ip)
    if not blocked['ok']:
        return jsonify({'ok': False, 'message': blocked['message'],
                        'retryAfterMs': blocked.get('retryAfterMs', 0)}), 429
    if not store.get_post(post_id):
        return jsonify({'ok': False, 'message': '帖子不存在'}), 404
    reason = str(body.get('reason') or '').strip()[:200]
    report = store.create_report(post_id, reason, ip)
    if report is None:
        return jsonify({'ok': False, 'message': '你已经举报过这条帖子'}), 400
    limiter.report_limiter.record(ip)
    return jsonify({'ok': True, 'message': '举报成功，管理员会尽快处理'}), 201


# ---------- 登录 / 登出 / 登录态 ----------

@bp.post('/api/admin/login')
def api_login():
    body = get_body()
    ip = get_client_ip()
    gate = limiter.login_limiter.check(ip)
    if not gate['ok']:
        return jsonify({'ok': False, 'message': '登录尝试次数过多，请稍后再试',
                        'retryAfterMs': gate['retryAfterMs']}), 429
    u = str(body.get('username') or '')
    p = str(body.get('password') or '')
    admin = admins.verify(u, p)
    if not admin:
        limiter.login_limiter.fail(ip)
        return jsonify({'ok': False, 'message': '用户名或密码错误'}), 401
    limiter.login_limiter.reset(ip)
    session['admin'] = {'username': admin['username'], 'role': admin['role'],
                        'avatar': admin['avatar']}
    session.permanent = True
    return jsonify({'ok': True, **admin})


@bp.post('/api/admin/logout')
def api_logout():
    session.clear()
    return jsonify({'ok': True})


@bp.get('/api/admin/me')
def api_me():
    admin = _current_admin()
    if not admin:
        return jsonify({'ok': False}), 401
    live = admins.get(admin['username'])
    if live is not None:
        live = {'username': live['username'], 'role': live['role'],
                'avatar': live['avatar'] or ''}
    else:
        live = admin
    return jsonify({'ok': True, 'username': live['username'], 'role': live['role'],
                    'avatar': live.get('avatar') or '', 'isSuper': live['role'] == 'super'})


# ---------- 账号管理（仅超管） ----------

@bp.get('/api/admin/users')
@require_super
def api_users():
    return jsonify({'ok': True, 'users': admins.list_admin()})


@bp.post('/api/admin/users')
@require_super
def api_add_user():
    body = get_body()
    r = admins.create(body.get('username'), body.get('password'), role='admin')
    if not r['ok']:
        return jsonify(r), 400
    return jsonify({'ok': True, 'user': r['admin']}), 201


@bp.delete('/api/admin/users/<username>')
@require_super
def api_del_user(username):
    r = admins.remove(username)
    if not r['ok']:
        return jsonify(r), 400
    return jsonify({'ok': True})


# ---------- 任意管理员：改密码 / 实名投稿 / 换头像 ----------

@bp.post('/api/admin/password')
@require_auth
def api_password():
    body = get_body()
    r = admins.set_password(
        _current_admin()['username'],
        body.get('oldPassword') or '',
        body.get('newPassword') or '',
    )
    if not r['ok']:
        return jsonify(r), 400
    return jsonify({'ok': True, 'message': '密码已更新'})


@bp.post('/api/admin/post')
@require_auth
def api_real_post():
    me = admins.get(_current_admin()['username'])
    if not me:
        return jsonify({'ok': False, 'message': '账号不存在'}), 401
    body = get_body()
    content = str(body.get('content') or '').strip()[:config.content_max_len]
    if not content:
        return jsonify({'ok': False, 'message': '内容不能为空'}), 400
    post = store.create_post(content, get_client_ip(), {
        'username': me['username'], 'role': me['role'], 'avatar': me['avatar'] or ''})
    return jsonify({'ok': True, 'message': '实名投稿成功', 'post': _post_created(post)}), 201


@bp.post('/api/admin/avatar')
@require_auth
def api_avatar():
    body = get_body()
    src = body.get('dataUrl') or ''
    m = _DATA_URL_RE.match(src)
    if not m:
        return jsonify({'ok': False, 'message': '仅支持 PNG/JPEG/GIF/WebP 图片'}), 400
    try:
        buf = base64.b64decode(m.group(2))
    except (ValueError, TypeError):
        buf = b''
    if not buf:
        return jsonify({'ok': False, 'message': '图片内容为空'}), 400
    if len(buf) > config.avatar_max_bytes:
        return jsonify({'ok': False, 'message': '图片过大（限 2MB）'}), 413
    os.makedirs(config.avatar_dir, exist_ok=True)
    ext = 'jpg' if m.group(1) == 'jpeg' else m.group(1)
    filename = f"{_current_admin()['username']}-{int(time.time() * 1000)}.{ext}"
    with open(os.path.join(config.avatar_dir, filename), 'wb') as f:
        f.write(buf)
    url = f'/avatars/{filename}'
    updated = admins.set_avatar(_current_admin()['username'], url)
    _current_admin()['avatar'] = url  # 刷新当前会话头像
    return jsonify({'ok': True, 'avatar': url, 'me': updated})


# ---------- 帖子管理 ----------

@bp.get('/api/admin/posts')
@require_auth
def api_admin_posts():
    page = max(1, int(request.args.get('page') or 1))
    page_size = min(100, max(1, int(request.args.get('pageSize') or 30)))
    status = request.args.get('status') or 'all'
    data = store.list_all(status, page, page_size)
    for r in data['rows']:
        r['ipMasked'] = mask_ip(r.get('ip') or '')
        r['createdText'] = format_date(r['createdAt'])
    return jsonify({'ok': True, **data})


@bp.patch('/api/admin/posts/<post_id>')
@require_auth
def api_admin_post_set(post_id):
    body = get_body()
    status = body.get('status')
    if status not in ('approved', 'pending', 'hidden'):
        return jsonify({'ok': False, 'message': '无效的状态'}), 400
    post = store.set_status(post_id, status)
    if not post:
        return jsonify({'ok': False, 'message': '帖子不存在'}), 404
    return jsonify({'ok': True, 'post': post})


@bp.patch('/api/admin/posts/<post_id>/pin')
@require_auth
def api_admin_post_pin(post_id):
    pinned = bool((get_body() or {}).get('pinned'))
    post = store.set_pinned(post_id, pinned)
    if not post:
        return jsonify({'ok': False, 'message': '帖子不存在'}), 404
    return jsonify({'ok': True, 'pinned': post['pinned'], 'post': post})


@bp.delete('/api/admin/posts/<post_id>')
@require_auth
def api_admin_post_del(post_id):
    if not store.delete_post(post_id):
        return jsonify({'ok': False, 'message': '帖子不存在'}), 404
    return jsonify({'ok': True})


@bp.post('/api/admin/posts/batch')
@require_auth
def api_admin_posts_batch():
    body = get_body()
    op = body.get('op')
    ids = body.get('ids') or []
    id_list = [x for x in ids if isinstance(x, str) and x] if isinstance(ids, list) else []
    if len(id_list) > 200:
        return jsonify({'ok': False, 'message': '单次最多操作 200 条'}), 400
    if not id_list:
        return jsonify({'ok': False, 'message': '未选择任何帖子'}), 400
    if op in ('approve', 'hidden', 'pending'):
        status = 'approved' if op == 'approve' else op
        count = sum(1 for pid in id_list if store.set_status(pid, status))
        return jsonify({'ok': True, 'op': op, 'status': status, 'count': count})
    if op == 'delete':
        count = sum(1 for pid in id_list if store.delete_post(pid))
        return jsonify({'ok': True, 'op': op, 'count': count})
    return jsonify({'ok': False, 'message': '无效的批量操作'}), 400


# ---------- 评论管理 ----------

@bp.get('/api/admin/comments')
@require_auth
def api_admin_comments():
    page = max(1, int(request.args.get('page') or 1))
    page_size = min(100, max(1, int(request.args.get('pageSize') or 30)))
    data = store.list_all_comments(page, page_size)
    for r in data['rows']:
        r['ipMasked'] = mask_ip(r.get('ip') or '')
        r['createdText'] = format_date(r['createdAt'])
    return jsonify({'ok': True, **data})


@bp.delete('/api/admin/comments/<comment_id>')
@require_auth
def api_admin_comment_del(comment_id):
    if not store.delete_comment(comment_id):
        return jsonify({'ok': False, 'message': '评论不存在'}), 404
    return jsonify({'ok': True})


# ---------- 举报管理 ----------

@bp.get('/api/admin/reports')
@require_auth
def api_admin_reports():
    page = max(1, int(request.args.get('page') or 1))
    page_size = min(100, max(1, int(request.args.get('pageSize') or 30)))
    status = request.args.get('status') or 'open'
    data = store.list_reports(status, page, page_size)
    for r in data['rows']:
        r['ipMasked'] = mask_ip(r.get('ip') or '')
        r['createdText'] = format_date(r['createdAt'])
    data['openCount'] = store.open_report_count()
    return jsonify({'ok': True, **data})


@bp.post('/api/admin/reports/<report_id>/resolve')
@require_auth
def api_admin_report_resolve(report_id):
    if not store.resolve_report(report_id):
        return jsonify({'ok': False, 'message': '举报不存在'}), 404
    return jsonify({'ok': True})


@bp.delete('/api/admin/reports/<report_id>')
@require_auth
def api_admin_report_del(report_id):
    if not store.delete_report(report_id):
        return jsonify({'ok': False, 'message': '举报不存在'}), 404
    return jsonify({'ok': True})


# ---------- IP 封禁 ----------

@bp.get('/api/admin/ips')
@require_auth
def api_ips():
    ips = [{'ip': ip, 'ipMasked': mask_ip(ip)} for ip in store.get_blocked_ips()]
    return jsonify({'ok': True, 'ips': ips})


@bp.post('/api/admin/ips/block')
@require_auth
def api_ip_block():
    ip = normalize_ip((get_body().get('ip') or ''))
    if not ip:
        return jsonify({'ok': False, 'message': 'IP 无效'}), 400
    store.add_blocked_ip(ip)
    return jsonify({'ok': True, 'ip': ip})


@bp.post('/api/admin/ips/unblock')
@require_auth
def api_ip_unblock():
    ip = normalize_ip((get_body().get('ip') or ''))
    store.remove_blocked_ip(ip or '')
    limiter.clear(ip or '')
    return jsonify({'ok': True})


@bp.post('/api/admin/ips/batch-unblock')
@require_auth
def api_ips_batch_unblock():
    body = get_body()
    raw = body.get('ips') or []
    ips = [normalize_ip(i) for i in raw if isinstance(i, str)] if isinstance(raw, list) else []
    ips = [i for i in ips if i]
    if not ips:
        return jsonify({'ok': False, 'message': '未选择任何 IP'}), 400
    if len(ips) > 200:
        return jsonify({'ok': False, 'message': '单次最多操作 200 个'}), 400
    for ip in ips:
        store.remove_blocked_ip(ip)
        limiter.clear(ip)
    return jsonify({'ok': True, 'count': len(ips)})


# ---------- 统计 ----------

@bp.get('/api/admin/stats')
@require_auth
def api_stats():
    return jsonify({'ok': True, 'stats': store.get_stats()})


# ---------- 静态资源：头像（存于数据目录，单独暴露） ----------

@bp.get('/avatars/<path:filename>')
def serve_avatar(filename):
    return send_from_directory(config.avatar_dir, filename)


# ---------- ACME HTTP-01 验证（证书签发/续期，文件由 certbot 写入数据目录） ----------

@bp.get('/.well-known/acme-challenge/<path:filename>')
def acme_challenge(filename):
    return send_from_directory(config.acme_dir, filename)


# ---------- 前台静态 + 首页兜底 ----------

@bp.route('/')
def index():
    return _index()


@bp.get('/<path:filename>')
def spa(filename):
    # 未知 /api 请求返回 JSON 404（与旧实现一致）
    if filename.startswith('api/'):
        return jsonify({'ok': False, 'message': '接口不存在'}), 404
    if (PUBLIC_DIR / filename).is_file():
        return send_from_directory(str(PUBLIC_DIR), filename)
    return _index()


def _index():
    return send_from_directory(str(PUBLIC_DIR), 'index.html')