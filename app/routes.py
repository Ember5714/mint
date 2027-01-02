"""全部 HTTP 接口路由（前台 + 管理后台），与旧 Node 版契约完全一致。"""
import base64
import os
import re
import time
import uuid
from functools import wraps

import altcha as altcha_lib
from flask import Blueprint, current_app, g, jsonify, make_response, request, session, send_from_directory
from werkzeug.exceptions import NotFound

from . import admin_store as admins
from . import rate_limit as limiter
from . import store
from .config import config, PUBLIC_DIR
from .iputil import mask_ip, valid_ip
from .util import format_date, get_body, get_client_ip, int_arg

bp = Blueprint('api', __name__)

_DATA_URL_RE = re.compile(r'^data:image/(png|jpeg|jpg|gif|webp);base64,([A-Za-z0-9+/=]+)$')

_IMAGE_MAGIC = (
    (b'\x89PNG\r\n\x1a\n', 'png'),
    (b'\xff\xd8\xff', 'jpg'),
    (b'GIF87a', 'gif'),
    (b'GIF89a', 'gif'),
)


def _sniff_image(buf):
    """按文件头判断真实格式，避免只信任 data URL 里声明的 MIME。"""
    for magic, ext in _IMAGE_MAGIC:
        if buf.startswith(magic):
            return ext
    if buf[:4] == b'RIFF' and buf[8:12] == b'WEBP':
        return 'webp'
    return ''


def _decode_image_data_url(src):
    """解析并校验图片 data URL，返回 (bytes, ext)；不合法返回 (None, None)。"""
    m = _DATA_URL_RE.match(str(src or ''))
    if not m:
        return None, None
    try:
        buf = base64.b64decode(m.group(2), validate=True)
    except (ValueError, TypeError):
        return None, None
    if not buf:
        return None, None
    ext = _sniff_image(buf)
    if not ext:
        return None, None
    return buf, ext


def _save_post_image(image_src):
    """校验并保存投稿配图，返回 (url, error)；error 为可直接 return 的响应元组。"""
    if not image_src:
        return '', None
    buf, ext = _decode_image_data_url(image_src)
    if not buf:
        return '', (jsonify({'ok': False, 'message': '仅支持 PNG/JPEG/GIF/WebP 图片'}), 400)
    if len(buf) > config.post_image_max_bytes:
        return '', (jsonify({'ok': False, 'message': '图片过大（限 2MB）'}), 413)
    os.makedirs(config.post_image_dir, exist_ok=True)
    filename = f'{uuid.uuid4().hex}.{ext}'
    with open(os.path.join(config.post_image_dir, filename), 'wb') as f:
        f.write(buf)
    return f'/post-images/{filename}', None


def _altcha_challenge():
    """生成一个新的 ALTCHA 工作量证明挑战（HMAC 签名，服务端无状态）。"""
    ch = altcha_lib.create_challenge(
        'PBKDF2/SHA-256',
        config.altcha_cost,
        expires_at=int(time.time()) + config.altcha_max_age_seconds,
        hmac_secret=config.altcha_hmac_key,
        hmac_key_secret=config.altcha_hmac_key,
    )
    return ch.to_dict()


def _altcha_error(payload):
    """校验前端提交的 ALTCHA payload，失败返回可直接 return 的 400 响应。"""
    ok = False
    if isinstance(payload, str) and payload:
        try:
            res = altcha_lib.verify_solution(
                payload,
                hmac_secret=config.altcha_hmac_key,
                hmac_key_secret=config.altcha_hmac_key,
            )
            ok = bool(res.verified)
        except (ValueError, TypeError, KeyError):
            ok = False
    if ok:
        return None
    return jsonify({'ok': False, 'message': '人机验证未通过，请重新验证后再试'}), 400


@bp.get('/api/altcha/challenge')
def api_altcha_challenge():
    resp = make_response(jsonify(_altcha_challenge()))
    resp.headers['Cache-Control'] = 'no-store'
    return resp


def _blocked_content_error(content):
    """内容命中屏蔽词时返回可直接 return 的 400 响应，否则返回 None。

    提示不透露具体命中的词，避免被用来探测屏蔽词库。
    """
    if store.find_blocked_word(content):
        return jsonify({'ok': False, 'message': '内容包含屏蔽词，请修改后重试'}), 400
    return None


def _remove_avatar_file(url):
    name = os.path.basename(str(url or ''))
    if not name or name in ('.', '..'):
        return
    path = os.path.join(config.avatar_dir, name)
    try:
        if os.path.isfile(path):
            os.remove(path)
    except OSError:
        pass


# ---------- 鉴权中间件 ----------

def _live_admin():
    """从会话取管理员，并回查数据库：账号被删除或会话版本变化即视为失效。"""
    s = session.get('admin')
    if not isinstance(s, dict) or not s.get('username'):
        return None
    row = admins.get(s['username'])
    if row is None:
        return None
    if int(row['session_version']) != int(s.get('v', -1)):
        return None
    return {'username': row['username'], 'role': row['role'], 'avatar': row['avatar'] or ''}


def _current_admin():
    return getattr(g, 'current_admin', None)


def _reject_auth():
    session.clear()
    return jsonify({'ok': False, 'message': '未登录或会话已过期'}), 401


def _write_gate(admin):
    """后台写操作按账号限流，防止账号泄露后被脚本化批量调用。"""
    if request.method not in ('POST', 'PATCH', 'PUT', 'DELETE'):
        return None
    gate = limiter.admin_write_limiter.hit(admin['username'])
    if gate['ok']:
        return None
    return jsonify({'ok': False, 'message': '操作过于频繁，请稍后再试',
                    'retryAfterMs': gate['retryAfterMs']}), 429


def require_auth(view):
    @wraps(view)
    def wrapper(*args, **kwargs):
        admin = _live_admin()
        if not admin:
            return _reject_auth()
        blocked = _write_gate(admin)
        if blocked:
            return blocked
        g.current_admin = admin
        return view(*args, **kwargs)
    return wrapper


def require_super(view):
    @wraps(view)
    def wrapper(*args, **kwargs):
        admin = _live_admin()
        if not admin:
            return _reject_auth()
        if admin['role'] != 'super':
            return jsonify({'ok': False, 'message': '需要超级管理员权限'}), 403
        blocked = _write_gate(admin)
        if blocked:
            return blocked
        g.current_admin = admin
        return view(*args, **kwargs)
    return wrapper


def _post_created(post):
    post['createdText'] = format_date(post['createdAt'])
    return post


# ---------- 前台：匿名/实名发帖 ----------

@bp.get('/api/posts')
def api_posts():
    page = int_arg('page', 1)
    page_size = int_arg('pageSize', 20, 1, 50)
    q = request.args.get('q') or ''
    section = request.args.get('section') or ''
    data = store.list_public(page, page_size, q=q, section=section)
    data['rows'] = [_post_created(r) for r in data['rows']]
    return jsonify({'ok': True, **data})


@bp.get('/api/sections')
def api_public_sections():
    """公开的分区列表（前台投稿下拉与分区筛选使用）。"""
    return jsonify({'ok': True, 'sections': store.get_sections()})


@bp.post('/api/posts')
def api_post():
    # 先解析 JSON（与 Node 版一致：json 中间件在任何业务逻辑前执行），非法 JSON 即返回 400
    body = get_body()
    ip = get_client_ip()
    if body.get('agreed') is not True:
        return jsonify({'ok': False, 'message': '请先阅读并同意《校园墙用户协议》'}), 400
    # 原子完成「检查 + 占用名额」：并发请求中只有一个能占到位置
    gate = limiter.try_acquire(ip)
    if not gate['ok']:
        return jsonify({'ok': False, 'message': gate['message'],
                        'retryAfterMs': gate.get('retryAfterMs', 0)}), 429
    done = False
    try:
        altcha_err = _altcha_error(body.get('altcha'))
        if altcha_err:
            return altcha_err

        content = str(body.get('content') or '').strip()[:config.content_max_len]
        image_src = body.get('image') or ''
        if not content and not image_src:
            return jsonify({'ok': False, 'message': '内容不能为空'}), 400

        blocked_err = _blocked_content_error(content)
        if blocked_err:
            return blocked_err

        section = str(body.get('section') or '').strip()
        if section and not store.section_exists(section):
            return jsonify({'ok': False, 'message': '所选分区不存在'}), 400

        image_url, image_err = _save_post_image(image_src)
        if image_err:
            return image_err

        try:
            post = store.create_post(content, ip, image=image_url, section=section)
        except Exception:
            # 入库失败时清理已落盘的图片，避免留孤儿文件
            if image_url:
                store.remove_post_image(image_url)
            raise
        done = True
        message = '发布成功，需审核后展示' if config.moderation else '发布成功'
        return jsonify({'ok': True, 'message': message, 'post': _post_created(post)}), 201
    finally:
        # 未成功提交时撤销名额占用，失败请求不消耗发帖额度
        if not done:
            limiter.release(gate.get('token'))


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
    # 原子完成「检查 + 占用名额」：并发请求中只有一个能占到位置
    gate = limiter.comment_limiter.try_acquire(ip)
    if not gate['ok']:
        return jsonify({'ok': False, 'message': gate['message'],
                        'retryAfterMs': gate.get('retryAfterMs', 0)}), 429
    done = False
    try:
        altcha_err = _altcha_error(body.get('altcha'))
        if altcha_err:
            return altcha_err
        if not store.get_post(post_id):
            return jsonify({'ok': False, 'message': '帖子不存在'}), 404
        content = str(body.get('content') or '').strip()[:config.content_max_len]
        if not content:
            return jsonify({'ok': False, 'message': '内容不能为空'}), 400
        blocked_err = _blocked_content_error(content)
        if blocked_err:
            return blocked_err
        comment = store.create_comment(post_id, content, ip)
        done = True
        return jsonify({'ok': True, 'message': '评论成功', 'comment': comment}), 201
    finally:
        # 未成功提交时撤销名额占用，失败请求不消耗评论额度
        if not done:
            limiter.comment_limiter.release(gate.get('token'))


# ---------- 前台：举报 ----------

@bp.post('/api/posts/<post_id>/report')
def api_report(post_id):
    body = get_body()
    ip = get_client_ip()
    gate = limiter.report_limiter.try_acquire(ip)
    if not gate['ok']:
        return jsonify({'ok': False, 'message': gate['message'],
                        'retryAfterMs': gate.get('retryAfterMs', 0)}), 429
    done = False
    try:
        if not store.get_post(post_id):
            return jsonify({'ok': False, 'message': '帖子不存在'}), 404
        reason = str(body.get('reason') or '').strip()[:200]
        report = store.create_report(post_id, reason, ip)
        if report is None:
            return jsonify({'ok': False, 'message': '你已经举报过这条帖子'}), 400
        done = True
        return jsonify({'ok': True, 'message': '举报成功，管理员会尽快处理'}), 201
    finally:
        # 未成功提交时撤销名额占用，失败请求不消耗举报额度
        if not done:
            limiter.report_limiter.release(gate.get('token'))


# ---------- 登录 / 登出 / 登录态 ----------

@bp.post('/api/admin/login')
def api_login():
    body = get_body()
    ip = get_client_ip()
    u = str(body.get('username') or '').strip()
    p = str(body.get('password') or '')
    user_key = u.lower()
    gate = limiter.login_limiter.check(ip)
    if gate['ok']:
        gate = limiter.login_user_limiter.check(user_key)
    if not gate['ok']:
        return jsonify({'ok': False, 'message': '登录尝试次数过多，请稍后再试',
                        'retryAfterMs': gate['retryAfterMs']}), 429
    altcha_err = _altcha_error(body.get('altcha'))
    if altcha_err:
        return altcha_err
    admin = admins.verify(u, p)
    if not admin:
        limiter.login_limiter.fail(ip)
        limiter.login_user_limiter.fail(user_key)
        current_app.logger.info('AUDIT login_fail username=%s ip=%s', u or '-', ip or '-')
        return jsonify({'ok': False, 'message': '用户名或密码错误'}), 401
    limiter.login_limiter.reset(ip)
    limiter.login_user_limiter.reset(user_key)
    session.clear()
    session['admin'] = {'username': admin['username'], 'role': admin['role'],
                        'avatar': admin['avatar'], 'v': admin.pop('sessionVersion', 0)}
    session.permanent = True
    current_app.logger.info('AUDIT login_ok username=%s ip=%s', admin['username'], ip or '-')
    return jsonify({'ok': True, **admin})


@bp.post('/api/admin/logout')
def api_logout():
    session.clear()
    return jsonify({'ok': True})


@bp.get('/api/admin/me')
def api_me():
    admin = _live_admin()
    if not admin:
        session.clear()
        return jsonify({'ok': False}), 401
    return jsonify({'ok': True, 'username': admin['username'], 'role': admin['role'],
                    'avatar': admin['avatar'] or '', 'isSuper': admin['role'] == 'super'})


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
    me = _current_admin()
    r = admins.set_password(
        me['username'],
        body.get('oldPassword') or '',
        body.get('newPassword') or '',
    )
    if not r['ok']:
        return jsonify(r), 400
    # 本机会话跟随新版本继续有效，其他设备上的旧会话立即失效
    session['admin']['v'] = r.get('sessionVersion', 0)
    return jsonify({'ok': True, 'message': '密码已更新'})


@bp.post('/api/admin/post')
@require_auth
def api_real_post():
    me = admins.get(_current_admin()['username'])
    if not me:
        return jsonify({'ok': False, 'message': '账号不存在'}), 401
    body = get_body()
    content = str(body.get('content') or '').strip()[:config.content_max_len]
    image_src = body.get('image') or ''
    if not content and not image_src:
        return jsonify({'ok': False, 'message': '内容不能为空'}), 400
    blocked_err = _blocked_content_error(content)
    if blocked_err:
        return blocked_err
    section = str(body.get('section') or '').strip()
    if section and not store.section_exists(section):
        return jsonify({'ok': False, 'message': '所选分区不存在'}), 400
    image_url, image_err = _save_post_image(image_src)
    if image_err:
        return image_err
    try:
        post = store.create_post(content, get_client_ip(), {
            'username': me['username'], 'role': me['role'], 'avatar': me['avatar'] or ''},
            image=image_url, section=section)
    except Exception:
        # 入库失败时清理已落盘的图片，避免留孤儿文件
        if image_url:
            store.remove_post_image(image_url)
        raise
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
    ext = _sniff_image(buf)
    if not ext:
        return jsonify({'ok': False, 'message': '图片内容与声明的格式不符'}), 400
    me = _current_admin()
    old = admins.get(me['username'])
    os.makedirs(config.avatar_dir, exist_ok=True)
    # 文件名与用户名彻底解耦，杜绝路径穿越
    filename = f'{uuid.uuid4().hex}.{ext}'
    with open(os.path.join(config.avatar_dir, filename), 'wb') as f:
        f.write(buf)
    url = f'/avatars/{filename}'
    updated = admins.set_avatar(me['username'], url)
    me['avatar'] = url
    if old is not None:
        _remove_avatar_file(old['avatar'])
    return jsonify({'ok': True, 'avatar': url, 'me': updated})


# ---------- 帖子管理 ----------

@bp.get('/api/admin/posts')
@require_auth
def api_admin_posts():
    page = int_arg('page', 1)
    page_size = int_arg('pageSize', 30, 1, 100)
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
        count = store.set_status_many(id_list, status)
        return jsonify({'ok': True, 'op': op, 'status': status, 'count': count})
    if op == 'delete':
        count = store.delete_posts(id_list)
        return jsonify({'ok': True, 'op': op, 'count': count})
    return jsonify({'ok': False, 'message': '无效的批量操作'}), 400


# ---------- 评论管理 ----------

@bp.get('/api/admin/comments')
@require_auth
def api_admin_comments():
    page = int_arg('page', 1)
    page_size = int_arg('pageSize', 30, 1, 100)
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
    page = int_arg('page', 1)
    page_size = int_arg('pageSize', 30, 1, 100)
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
    ip = valid_ip(get_body().get('ip') or '')
    if not ip:
        return jsonify({'ok': False, 'message': 'IP 格式无效'}), 400
    store.add_blocked_ip(ip)
    return jsonify({'ok': True, 'ip': ip})


@bp.post('/api/admin/ips/unblock')
@require_auth
def api_ip_unblock():
    ip = valid_ip(get_body().get('ip') or '')
    if not ip:
        return jsonify({'ok': False, 'message': 'IP 格式无效'}), 400
    store.remove_blocked_ip(ip)
    limiter.clear(ip)
    return jsonify({'ok': True})


@bp.post('/api/admin/ips/batch-unblock')
@require_auth
def api_ips_batch_unblock():
    body = get_body()
    raw = body.get('ips') or []
    ips = [valid_ip(i) for i in raw if isinstance(i, str)] if isinstance(raw, list) else []
    ips = [i for i in ips if i]
    if not ips:
        return jsonify({'ok': False, 'message': '未选择任何有效 IP'}), 400
    if len(ips) > 200:
        return jsonify({'ok': False, 'message': '单次最多操作 200 个'}), 400
    unique = list(dict.fromkeys(ips))
    store.remove_blocked_ips(unique)
    for ip in unique:
        limiter.clear(ip)
    return jsonify({'ok': True, 'count': len(unique)})


# ---------- 屏蔽词 ----------

@bp.get('/api/admin/words')
@require_auth
def api_words():
    return jsonify({'ok': True, 'words': store.get_blocked_words()})


@bp.post('/api/admin/words')
@require_auth
def api_word_add():
    word = str((get_body() or {}).get('word') or '').strip()
    if not word:
        return jsonify({'ok': False, 'message': '屏蔽词不能为空'}), 400
    if len(word) > 50:
        return jsonify({'ok': False, 'message': '屏蔽词最长 50 个字符'}), 400
    store.add_blocked_word(word)
    return jsonify({'ok': True, 'word': word})


@bp.post('/api/admin/words/remove')
@require_auth
def api_word_remove():
    word = str((get_body() or {}).get('word') or '').strip()
    if not word or not store.remove_blocked_word(word):
        return jsonify({'ok': False, 'message': '屏蔽词不存在'}), 404
    return jsonify({'ok': True})


# ---------- 分区 ----------

@bp.get('/api/admin/sections')
@require_auth
def api_admin_sections():
    return jsonify({'ok': True, 'sections': store.get_sections()})


@bp.post('/api/admin/sections')
@require_auth
def api_admin_section_add():
    name = str((get_body() or {}).get('name') or '').strip()
    if not name:
        return jsonify({'ok': False, 'message': '分区名称不能为空'}), 400
    if len(name) > 20:
        return jsonify({'ok': False, 'message': '分区名称最长 20 个字符'}), 400
    if not store.add_section(name):
        return jsonify({'ok': False, 'message': '该分区已存在'}), 400
    return jsonify({'ok': True, 'name': name})


@bp.post('/api/admin/sections/remove')
@require_auth
def api_admin_section_remove():
    name = str((get_body() or {}).get('name') or '').strip()
    if not name or not store.remove_section(name):
        return jsonify({'ok': False, 'message': '分区不存在'}), 404
    return jsonify({'ok': True})


# ---------- 统计 ----------

@bp.get('/api/admin/stats')
@require_auth
def api_stats():
    return jsonify({'ok': True, 'stats': store.get_stats()})


# ---------- 静态资源：头像（存于数据目录，单独暴露） ----------

@bp.get('/avatars/<path:filename>')
def serve_avatar(filename):
    return send_from_directory(config.avatar_dir, filename)


@bp.get('/post-images/<path:filename>')
def serve_post_image(filename):
    try:
        return send_from_directory(config.post_image_dir, filename)
    except NotFound:
        # 不让全局 404 兜底返回首页 HTML，缺失的图片应明确 404
        return jsonify({'ok': False, 'message': '图片不存在'}), 404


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