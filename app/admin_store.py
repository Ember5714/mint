"""管理员账号库（多账号 / 角色 / 头像），对应旧实现 adminStore.js。"""
from datetime import datetime

from . import security
from .db import get_db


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
        return None
    return _sanitize(row) if security.check_password(password, row['password_hash']) else None


def create(username, password, role='admin'):
    uname = str(username or '').strip()
    if not uname or any(c.isspace() for c in uname):
        return {'ok': False, 'message': '用户名不能为空且不能包含空格'}
    if get(uname):
        return {'ok': False, 'message': '该用户名已存在'}
    if not password or len(str(password)) < 6:
        return {'ok': False, 'message': '密码至少 6 位'}
    now = int(datetime.now().timestamp() * 1000)
    conn = get_db()
    conn.execute(
        'INSERT INTO admins (username, password_hash, role, avatar, created_at, updated_at) '
        'VALUES (?, ?, ?, ?, ?, ?)',
        (uname, security.hash_password(str(password)), 'super' if role == 'super' else 'admin',
         '', now, now),
    )
    conn.commit()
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
    conn.execute(
        'UPDATE admins SET password_hash = ?, updated_at = ? WHERE username = ?',
        (security.hash_password(str(new_password)), int(datetime.now().timestamp() * 1000), username),
    )
    conn.commit()
    return {'ok': True}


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