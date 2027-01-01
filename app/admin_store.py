"""管理员账号库（多账号 / 角色 / 头像），对应旧实现 adminStore.js。"""
import re
import sqlite3
from datetime import datetime

from . import security
from .db import get_db

# 用户名会出现在 URL、文件名与前端属性中，只允许安全字符
_USERNAME_RE = re.compile(r'^[\w\u4e00-\u9fa5.-]{2,20}$')


def _sanitize(row):
    return {
        'username': row['username'],
        'role': row['role'],
        'avatar': row['avatar'] or '',
        'createdAt': row['created_at'],
        'updatedAt': row['updated_at'],
    }


def list_admin():
    """按「超管优先、再按创建时间」排序。"""
    rows = sorted(
        get_db().execute('SELECT * FROM admins').fetchall(),
        key=lambda r: (0 if r['role'] == 'super' else 1, r['created_at']),
    )
    return [_sanitize(r) for r in rows]


def get(username):
    return get_db().execute('SELECT * FROM admins WHERE username = ?', (str(username or ''),)).fetchone()


def verify(username, password):
    row = get(username)
    if not row:
        # 账号不存在时也跑一次 bcrypt，避免用响应时间枚举用户名
        security.verify_dummy(password)
        return None
    if not security.check_password(password, row['password_hash']):
        return None
    return {**_sanitize(row), 'sessionVersion': row['session_version']}


def _valid_username(uname):
    if not _USERNAME_RE.match(uname):
        return False
    # 不允许以点/短横线开头或结尾，也不允许出现连续点（避免路径语义）
    if uname[0] in '.-' or uname[-1] in '.-' or '..' in uname:
        return False
    return True


def create(username, password, role='admin'):
    uname = str(username or '').strip()
    if not uname:
        return {'ok': False, 'message': '用户名不能为空'}
    if not _valid_username(uname):
        return {'ok': False, 'message': '用户名只能包含字母、数字、下划线、中文、点或短横线（2-20 位）'}
    if not password or len(str(password)) < 6:
        return {'ok': False, 'message': '密码至少 6 位'}
    now = int(datetime.now().timestamp() * 1000)
    conn = get_db()
    # 不再先查后插：用户名有主键唯一约束，并发下依赖数据库判定并捕获冲突
    try:
        conn.execute(
            'INSERT INTO admins (username, password_hash, role, avatar, created_at, updated_at, session_version) '
            'VALUES (?, ?, ?, ?, ?, ?, 0)',
            (uname, security.hash_password(str(password)), 'super' if role == 'super' else 'admin',
             '', now, now),
        )
        conn.commit()
    except sqlite3.IntegrityError:
        conn.rollback()
        return {'ok': False, 'message': '该用户名已存在'}
    return {'ok': True, 'admin': _sanitize(get(uname))}


def remove(username):
    uname = str(username or '')
    row = get(uname)
    if not row:
        return {'ok': False, 'message': '账号不存在'}
    if row['role'] == 'super':
        return {'ok': False, 'message': '不能删除超级管理员'}
    conn = get_db()
    conn.execute('DELETE FROM admins WHERE username = ?', (uname,))
    conn.commit()
    return {'ok': True}


def set_password(username, current_password, new_password):
    row = get(username)
    if not row:
        return {'ok': False, 'message': '账号不存在'}
    if not security.check_password(current_password, row['password_hash']):
        return {'ok': False, 'message': '当前密码不正确'}
    if not new_password or len(str(new_password)) < 6:
        return {'ok': False, 'message': '新密码至少 6 位'}
    conn = get_db()
    # 自增 session_version：其他设备上的旧会话立即失效
    conn.execute(
        'UPDATE admins SET password_hash = ?, session_version = session_version + 1, updated_at = ? '
        'WHERE username = ?',
        (security.hash_password(str(new_password)), int(datetime.now().timestamp() * 1000), username),
    )
    conn.commit()
    return {'ok': True, 'sessionVersion': get(username)['session_version']}


def set_avatar(username, avatar):
    row = get(username)
    if not row:
        return None
    conn = get_db()
    conn.execute(
        'UPDATE admins SET avatar = ?, updated_at = ? WHERE username = ?',
        (avatar or '', int(datetime.now().timestamp() * 1000), username),
    )
    conn.commit()
    return _sanitize(get(username))
