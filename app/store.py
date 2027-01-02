"""帖子、评论、举报与封禁 IP 的数据访问层（对应旧实现 store.js）。"""
import math
import os
import sqlite3
import time
import uuid

from .config import config
from .db import get_db, gen_short_id
from .iputil import normalize_ip

_VALID_STATUS = ('approved', 'pending', 'hidden')


def _row_to_post(row):
    post = {
        'id': row['id'],
        'shortId': row['short_id'] or '',
        'content': row['content'],
        'ip': row['ip'] or '',
        'status': row['status'],
        'pinned': bool(row['pinned']),
        'image': row['image'] or '',
        'section': row['section'] or '',
        'createdAt': row['created_at'],
    }
    if row['author_username']:
        post['author'] = {
            'username': row['author_username'],
            'role': row['author_role'] or 'admin',
            'avatar': row['author_avatar'] or '',
        }
    return post


def _public_shape(p):
    """前台可见结构：剥离 IP，仅业务字段 + 可选的作者信息。"""
    base = {'id': p['id'], 'shortId': p.get('shortId') or '', 'content': p['content'],
            'status': p['status'], 'pinned': p['pinned'], 'image': p.get('image') or '',
            'section': p.get('section') or '', 'createdAt': p['createdAt']}
    if p.get('author') and p['author'].get('username'):
        base['author'] = p['author']
    return base


def _fetch_post(conn, post_id):
    row = conn.execute('SELECT * FROM posts WHERE id = ?', (post_id,)).fetchone()
    return _row_to_post(row) if row else None


_MS = 1000
_DAY_MS = 24 * 60 * 60 * _MS


def create_post(content, ip, author=None, image='', section=''):
    is_real = bool(author and author.get('username'))
    now = int(time.time() * _MS)
    status = 'approved' if is_real else ('pending' if config.moderation else 'approved')
    post_id = str(uuid.uuid4())
    conn = get_db()
    for _ in range(5):
        short_id = gen_short_id(conn)
        try:
            conn.execute(
                'INSERT INTO posts (id, short_id, content, ip, status, created_at, '
                'author_username, author_role, author_avatar, image, section) '
                'VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)',
                (post_id, short_id, str(content or '').strip(), normalize_ip(ip), status, now,
                 author.get('username') if is_real else None,
                 (author or {}).get('role') or 'admin' if is_real else None,
                 (author or {}).get('avatar') or '' if is_real else None,
                 str(image or ''), str(section or '')),
            )
            conn.commit()
            break
        except sqlite3.IntegrityError:
            conn.rollback()
    else:
        raise RuntimeError('生成留言标识失败')
    return _fetch_post(conn, post_id)


def get_post(post_id):
    return _fetch_post(get_db(), post_id)


def list_public(page, page_size, q=None, section=None):
    db = get_db()
    q = (q or '').strip().upper()
    section = (section or '').strip()
    conds = ["status = 'approved'"]
    params = []
    if q:
        conds.append('short_id LIKE ?')
        params.append(q + '%')
    if section:
        conds.append('section = ?')
        params.append(section)
    where = ' AND '.join(conds)
    params = tuple(params)
    total = db.execute(f'SELECT COUNT(*) AS c FROM posts WHERE {where}', params).fetchone()['c']
    total_pages = max(1, math.ceil(total / page_size))
    rows = db.execute(
        f'SELECT * FROM posts WHERE {where} ORDER BY pinned DESC, created_at DESC LIMIT ? OFFSET ?',
        params + (page_size, (page - 1) * page_size),
    ).fetchall()
    posts = [_public_shape(_row_to_post(r)) for r in rows]
    _attach_comment_counts(db, posts)
    return {
        'rows': posts,
        'total': total, 'page': page, 'totalPages': total_pages, 'pageSize': page_size,
    }


def _attach_comment_counts(db, posts):
    """批量统计帖子评论数，写入每条的 commentCount 字段。"""
    if not posts:
        return
    ids = [p['id'] for p in posts]
    placeholders = ','.join('?' for _ in ids)
    counts = {
        r['post_id']: r['c']
        for r in db.execute(
            f'SELECT post_id, COUNT(*) AS c FROM comments WHERE post_id IN ({placeholders}) GROUP BY post_id',
            ids,
        ).fetchall()
    }
    for p in posts:
        p['commentCount'] = counts.get(p['id'], 0)


def list_all(status, page, page_size):
    db = get_db()
    st = status if status in _VALID_STATUS else 'all'
    params = (st,) if st != 'all' else ()
    where = ' WHERE status = ?' if st != 'all' else ''
    total = db.execute(f'SELECT COUNT(*) AS c FROM posts{where}', params).fetchone()['c']
    total_pages = max(1, math.ceil(total / page_size))
    rows = db.execute(
        f'SELECT * FROM posts{where} ORDER BY created_at DESC LIMIT ? OFFSET ?',
        params + (page_size, (page - 1) * page_size),
    ).fetchall()
    posts = [_row_to_post(r) for r in rows]
    _attach_comment_counts(db, posts)
    return {
        # 管理端需要保留 IP 以便打码展示与一键封禁
        'rows': posts,
        'total': total, 'page': page, 'totalPages': total_pages, 'pageSize': page_size,
    }


def set_status(post_id, status):
    if status not in _VALID_STATUS:
        return None
    conn = get_db()
    cur = conn.execute('UPDATE posts SET status = ? WHERE id = ?', (status, post_id))
    conn.commit()
    if cur.rowcount == 0:
        return None
    return _fetch_post(conn, post_id)


def set_pinned(post_id, pinned):
    conn = get_db()
    cur = conn.execute('UPDATE posts SET pinned = ? WHERE id = ?',
                       (1 if pinned else 0, post_id))
    conn.commit()
    if cur.rowcount == 0:
        return None
    return _fetch_post(conn, post_id)


def remove_post_image(url):
    """删除帖子配图文件；路径只取文件名，杜绝目录穿越。"""
    name = os.path.basename(str(url or ''))
    if not name or name in ('.', '..'):
        return
    try:
        path = os.path.join(config.post_image_dir, name)
        if os.path.isfile(path):
            os.remove(path)
    except OSError:
        pass


def set_status_many(post_ids, status):
    """批量设置帖子状态（单事务，原子生效）。返回实际更新的帖子数。"""
    if status not in _VALID_STATUS:
        return 0
    ids = [str(pid) for pid in post_ids if pid]
    if not ids:
        return 0
    conn = get_db()
    placeholders = ','.join('?' for _ in ids)
    cur = conn.execute(
        f'UPDATE posts SET status = ? WHERE id IN ({placeholders})',
        [status] + ids,
    )
    conn.commit()
    return cur.rowcount


def delete_posts(post_ids):
    """批量删除帖子：同一事务内删除主帖并级联清理评论、举报，提交后再删配图文件。

    单条与批量删除共用此逻辑，保证清理路径唯一。返回实际删除的帖子数。
    """
    ids = [str(pid) for pid in post_ids if pid]
    if not ids:
        return 0
    conn = get_db()
    placeholders = ','.join('?' for _ in ids)
    rows = conn.execute(
        f'SELECT image FROM posts WHERE id IN ({placeholders})', ids).fetchall()
    images = [r['image'] for r in rows if r['image']]
    cur = conn.execute(f'DELETE FROM posts WHERE id IN ({placeholders})', ids)
    count = cur.rowcount
    conn.execute(f'DELETE FROM comments WHERE post_id IN ({placeholders})', ids)
    conn.execute(f'DELETE FROM reports WHERE post_id IN ({placeholders})', ids)
    conn.commit()
    # 事务提交后再清理磁盘文件，避免事务回滚时文件已被删
    for url in images:
        remove_post_image(url)
    return count


def delete_post(post_id):
    """删除单条帖子（与批量删除共用同一套事务与级联清理逻辑）。"""
    return delete_posts([post_id]) > 0


# ---------- 评论 ----------

def _row_to_comment(row):
    return {
        'id': row['id'],
        'postId': row['post_id'],
        'content': row['content'],
        'createdAt': row['created_at'],
    }


def list_comments(post_id):
    rows = get_db().execute(
        'SELECT * FROM comments WHERE post_id = ? ORDER BY created_at ASC',
        (post_id,),
    ).fetchall()
    return [_row_to_comment(r) for r in rows]


def create_comment(post_id, content, ip):
    now = int(time.time() * _MS)
    comment_id = str(uuid.uuid4())
    conn = get_db()
    conn.execute(
        'INSERT INTO comments (id, post_id, content, ip, created_at) VALUES (?, ?, ?, ?, ?)',
        (comment_id, post_id, str(content or '').strip(), normalize_ip(ip), now),
    )
    conn.commit()
    row = conn.execute('SELECT * FROM comments WHERE id = ?', (comment_id,)).fetchone()
    return _row_to_comment(row) if row else None


def delete_comment(comment_id):
    conn = get_db()
    cur = conn.execute('DELETE FROM comments WHERE id = ?', (comment_id,))
    conn.commit()
    return cur.rowcount > 0


def list_all_comments(page, page_size):
    db = get_db()
    total = db.execute('SELECT COUNT(*) AS c FROM comments').fetchone()['c']
    total_pages = max(1, math.ceil(total / page_size))
    rows = db.execute(
        'SELECT c.*, p.content AS post_content, p.status AS post_status '
        'FROM comments c LEFT JOIN posts p ON p.id = c.post_id '
        'ORDER BY c.created_at DESC LIMIT ? OFFSET ?',
        (page_size, (page - 1) * page_size),
    ).fetchall()
    out = []
    for r in rows:
        c = _row_to_comment(r)
        c['postContent'] = (r['post_content'] or '')[:120]
        c['postStatus'] = r['post_status']
        c['ip'] = r['ip']
        out.append(c)
    return {'rows': out, 'total': total, 'page': page,
            'totalPages': total_pages, 'pageSize': page_size}


# ---------- 举报 ----------

def _row_to_report(row):
    return {
        'id': row['id'],
        'postId': row['post_id'],
        'reason': row['reason'] or '',
        'ip': row['ip'] or '',
        'status': row['status'],
        'createdAt': row['created_at'],
    }


def create_report(post_id, reason, ip):
    """同 IP 对同一帖子只能举报一次（数据库唯一约束）。返回 None 表示已举报过。"""
    now = int(time.time() * _MS)
    report_id = str(uuid.uuid4())
    conn = get_db()
    try:
        conn.execute(
            'INSERT INTO reports (id, post_id, reason, ip, status, created_at) VALUES (?, ?, ?, ?, ?, ?)',
            (report_id, post_id, str(reason or '').strip()[:200], normalize_ip(ip), 'open', now),
        )
        conn.commit()
    except sqlite3.IntegrityError:
        # 仅捕获唯一约束冲突（该 IP 已举报过此帖子）；其他故障必须向上抛
        conn.rollback()
        return None
    row = conn.execute('SELECT * FROM reports WHERE id = ?', (report_id,)).fetchone()
    return _row_to_report(row) if row else None


def list_reports(status, page, page_size):
    db = get_db()
    st = status if status in ('open', 'resolved') else 'open'
    total = db.execute('SELECT COUNT(*) AS c FROM reports WHERE status = ?', (st,)).fetchone()['c']
    total_pages = max(1, math.ceil(total / page_size))
    rows = db.execute(
        'SELECT r.*, p.content AS post_content, p.status AS post_status '
        'FROM reports r LEFT JOIN posts p ON p.id = r.post_id '
        'WHERE r.status = ? ORDER BY r.created_at DESC LIMIT ? OFFSET ?',
        (st, page_size, (page - 1) * page_size),
    ).fetchall()
    out = []
    for r in rows:
        rep = _row_to_report(r)
        rep['postContent'] = (r['post_content'] or '')[:120]
        rep['postStatus'] = r['post_status']
        out.append(rep)
    return {'rows': out, 'total': total, 'page': page,
            'totalPages': total_pages, 'pageSize': page_size}


def resolve_report(report_id):
    conn = get_db()
    cur = conn.execute("UPDATE reports SET status = 'resolved' WHERE id = ?", (report_id,))
    conn.commit()
    return cur.rowcount > 0


def delete_report(report_id):
    conn = get_db()
    cur = conn.execute('DELETE FROM reports WHERE id = ?', (report_id,))
    conn.commit()
    return cur.rowcount > 0


def open_report_count():
    return get_db().execute(
        "SELECT COUNT(*) AS c FROM reports WHERE status = 'open'").fetchone()['c']


# ---------- 封禁 IP ----------

def is_blocked(ip):
    n = normalize_ip(ip)
    if not n:
        return False
    return get_db().execute('SELECT ip FROM blocked_ips WHERE ip = ?', (n,)).fetchone() is not None


def add_blocked_ip(ip):
    n = normalize_ip(ip)
    if not n:
        return False
    get_db().execute('INSERT OR IGNORE INTO blocked_ips (ip) VALUES (?)', (n,))
    get_db().commit()
    return True


def remove_blocked_ip(ip):
    n = normalize_ip(ip)
    if not n:
        return False
    cur = get_db().execute('DELETE FROM blocked_ips WHERE ip = ?', (n,))
    get_db().commit()
    return cur.rowcount > 0


def remove_blocked_ips(ips):
    """批量解除封禁（单事务）。返回实际删除的数量。"""
    names = []
    for ip in ips or []:
        n = normalize_ip(ip)
        if n and n not in names:
            names.append(n)
    if not names:
        return 0
    conn = get_db()
    placeholders = ','.join('?' for _ in names)
    cur = conn.execute(f'DELETE FROM blocked_ips WHERE ip IN ({placeholders})', names)
    conn.commit()
    return cur.rowcount


def get_blocked_ips():
    rows = get_db().execute('SELECT ip FROM blocked_ips ORDER BY ip').fetchall()
    return [r['ip'] for r in rows]


# ---------- 屏蔽词 ----------

def get_blocked_words():
    rows = get_db().execute('SELECT word FROM blocked_words ORDER BY word').fetchall()
    return [r['word'] for r in rows]


def add_blocked_word(word):
    w = str(word or '').strip()
    if not w:
        return False
    conn = get_db()
    conn.execute('INSERT OR IGNORE INTO blocked_words (word, created_at) VALUES (?, ?)',
                 (w, int(time.time() * _MS)))
    conn.commit()
    return True


def remove_blocked_word(word):
    w = str(word or '').strip()
    if not w:
        return False
    conn = get_db()
    cur = conn.execute('DELETE FROM blocked_words WHERE word = ?', (w,))
    conn.commit()
    return cur.rowcount > 0


def find_blocked_word(content):
    """返回内容中命中的第一个屏蔽词（大小写不敏感），未命中返回 ''。"""
    text = str(content or '').casefold()
    if not text:
        return ''
    for row in get_db().execute('SELECT word FROM blocked_words').fetchall():
        w = row['word']
        if w and w.casefold() in text:
            return w
    return ''


# ---------- 分区 ----------

def get_sections():
    """全部区块名（按创建顺序）。"""
    rows = get_db().execute('SELECT name FROM sections ORDER BY created_at, name').fetchall()
    return [r['name'] for r in rows]


def add_section(name):
    """新增区块；重名时返回 False（依赖主键唯一约束，避免并发先查后插）。"""
    n = str(name or '').strip()
    if not n:
        return False
    conn = get_db()
    try:
        conn.execute('INSERT INTO sections (name, created_at) VALUES (?, ?)',
                     (n, int(time.time() * _MS)))
        conn.commit()
    except sqlite3.IntegrityError:
        conn.rollback()
        return False
    return True


def section_exists(name):
    n = str(name or '').strip()
    if not n:
        return False
    return get_db().execute('SELECT 1 FROM sections WHERE name = ?', (n,)).fetchone() is not None


def remove_section(name):
    """删除区块并在同一事务清空该区块帖子的分区归属（帖子保留）。"""
    n = str(name or '').strip()
    if not n:
        return False
    conn = get_db()
    cur = conn.execute('DELETE FROM sections WHERE name = ?', (n,))
    if cur.rowcount == 0:
        conn.rollback()
        return False
    conn.execute("UPDATE posts SET section = '' WHERE section = ?", (n,))
    conn.commit()
    return True


# ---------- 统计 ----------

def get_stats():
    db = get_db()
    g = db.execute('SELECT status, COUNT(*) AS c FROM posts GROUP BY status').fetchall()
    by_status = {'approved': 0, 'pending': 0, 'hidden': 0}
    total = 0
    for r in g:
        if r['status'] in by_status:
            by_status[r['status']] = r['c']
        total += r['c']
    now = int(time.time() * 1000)
    today = db.execute('SELECT COUNT(*) AS c FROM posts WHERE created_at > ?', (now - _DAY_MS,)).fetchone()['c']
    blocked = db.execute('SELECT COUNT(*) AS c FROM blocked_ips').fetchone()['c']
    comments = db.execute('SELECT COUNT(*) AS c FROM comments').fetchone()['c']
    open_reports = db.execute("SELECT COUNT(*) AS c FROM reports WHERE status = 'open'").fetchone()['c']
    return {
        'totalPosts': total,
        'pending': by_status['pending'],
        'hidden': by_status['hidden'],
        'approved': by_status['approved'],
        'todayPosts': today,
        'blockedIps': blocked,
        'commentTotal': comments,
        'openReports': open_reports,
    }


__all__ = ['create_post', 'get_post', 'list_public', 'list_all', 'set_status', 'set_status_many',
           'set_pinned', 'delete_post', 'delete_posts',
           'list_comments', 'create_comment', 'delete_comment', 'list_all_comments',
           'create_report', 'list_reports', 'resolve_report', 'delete_report', 'open_report_count',
           'is_blocked', 'add_blocked_ip', 'remove_blocked_ip', 'remove_blocked_ips',
           'get_blocked_ips',
           'get_blocked_words', 'add_blocked_word', 'remove_blocked_word', 'find_blocked_word',
           'get_sections', 'add_section', 'remove_section', 'section_exists',
           'get_stats', 'normalize_ip']