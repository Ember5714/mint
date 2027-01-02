"""SQLite 连接管理、建表与种子数据。"""
import json
import os
import random
import sqlite3
import uuid
from datetime import datetime

from flask import g

from . import security
from .config import config

_SCHEMA = """
CREATE TABLE IF NOT EXISTS posts (
  id               TEXT PRIMARY KEY,
  content          TEXT NOT NULL,
  ip               TEXT NOT NULL DEFAULT '',
  status           TEXT NOT NULL DEFAULT 'approved',
  pinned           INTEGER NOT NULL DEFAULT 0,
  created_at       INTEGER NOT NULL,
  author_username  TEXT,
  author_role      TEXT,
  author_avatar    TEXT,
  image            TEXT NOT NULL DEFAULT '',
  short_id         TEXT NOT NULL DEFAULT '',
  section          TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS sections (
  name       TEXT PRIMARY KEY,
  created_at INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_posts_created ON posts(created_at DESC);
CREATE TABLE IF NOT EXISTS blocked_ips (
  ip TEXT PRIMARY KEY
);
CREATE TABLE IF NOT EXISTS blocked_words (
  word       TEXT PRIMARY KEY,
  created_at INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS admins (
  username        TEXT PRIMARY KEY,
  password_hash   TEXT NOT NULL,
  role            TEXT NOT NULL DEFAULT 'admin',
  avatar          TEXT NOT NULL DEFAULT '',
  created_at      INTEGER NOT NULL,
  updated_at      INTEGER NOT NULL,
  session_version INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS comments (
  id         TEXT PRIMARY KEY,
  post_id    TEXT NOT NULL,
  content    TEXT NOT NULL,
  ip         TEXT NOT NULL DEFAULT '',
  created_at INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_comments_post ON comments(post_id, created_at ASC);
CREATE TABLE IF NOT EXISTS reports (
  id         TEXT PRIMARY KEY,
  post_id    TEXT NOT NULL,
  reason     TEXT NOT NULL DEFAULT '',
  ip         TEXT NOT NULL DEFAULT '',
  status     TEXT NOT NULL DEFAULT 'open',
  created_at INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_reports_post ON reports(post_id);
CREATE UNIQUE INDEX IF NOT EXISTS idx_reports_unique ON reports(post_id, ip);
"""


def _init_connection(db_file):
    # 默认 timeout 只有 5s，长写事务（如批量删除）会把并发写请求直接打成 500
    conn = sqlite3.connect(db_file, check_same_thread=False, timeout=30)
    conn.row_factory = sqlite3.Row
    conn.execute('PRAGMA journal_mode=WAL')
    conn.execute('PRAGMA foreign_keys=ON')
    conn.execute('PRAGMA busy_timeout=30000')
    return conn


# ---------- 启动期一次性初始化（建库/建表/种子） ----------

def ensure_schema():
    db_dir = os.path.dirname(os.path.abspath(config.db_file))
    if db_dir:
        os.makedirs(db_dir, exist_ok=True)
    conn = _init_connection(config.db_file)
    try:
        conn.executescript(_SCHEMA)
        _ensure_pinned_column(conn)
        _ensure_image_column(conn)
        _ensure_section_column(conn)
        _ensure_session_version_column(conn)
        _ensure_short_id_column(conn)
        # 墙索引依赖 pinned 列，需在补列之后创建
        conn.execute(
            'CREATE INDEX IF NOT EXISTS idx_posts_wall ON posts(status, pinned DESC, created_at DESC)')
        _migrate_legacy_json(conn)
        _seed_super_admin(conn)
        conn.commit()
    finally:
        conn.close()


def _ensure_pinned_column(conn):
    """老库升级：posts 表补 pinned 列（默认未置顶）。"""
    cols = {r['name'] for r in conn.execute('PRAGMA table_info(posts)').fetchall()}
    if 'pinned' not in cols:
        conn.execute('ALTER TABLE posts ADD COLUMN pinned INTEGER NOT NULL DEFAULT 0')
        print('[db] 已在 posts 表新增 pinned 列（置顶）')


def _ensure_image_column(conn):
    """老库升级：posts 表补 image 列（帖子配图地址）。"""
    cols = {r['name'] for r in conn.execute('PRAGMA table_info(posts)').fetchall()}
    if 'image' not in cols:
        conn.execute("ALTER TABLE posts ADD COLUMN image TEXT NOT NULL DEFAULT ''")
        print('[db] 已在 posts 表新增 image 列（帖子配图）')


def _ensure_section_column(conn):
    """老库升级：posts 表补 section 列（帖子所属分区名，空串表示未分区）。"""
    cols = {r['name'] for r in conn.execute('PRAGMA table_info(posts)').fetchall()}
    if 'section' not in cols:
        conn.execute("ALTER TABLE posts ADD COLUMN section TEXT NOT NULL DEFAULT ''")
        print('[db] 已在 posts 表新增 section 列（帖子分区）')


def _ensure_session_version_column(conn):
    """老库升级：admins 表补 session_version 列（用于让旧会话失效）。"""
    cols = {r['name'] for r in conn.execute('PRAGMA table_info(admins)').fetchall()}
    if 'session_version' not in cols:
        conn.execute('ALTER TABLE admins ADD COLUMN session_version INTEGER NOT NULL DEFAULT 0')
        print('[db] 已在 admins 表新增 session_version 列（会话吊销）')


# 留言标识：6 位易读大写字母数字，去掉易混淆的 I/O/0/1，便于口头/输入搜索
SHORT_ID_ALPHABET = 'ABCDEFGHJKLMNPQRSTUVWXYZ23456789'
SHORT_ID_LEN = 6


def gen_short_id(conn=None):
    """生成一个当前未占用的短标识；conn 为空时不查重（仅生成随机串）。"""
    while True:
        sid = ''.join(random.choice(SHORT_ID_ALPHABET) for _ in range(SHORT_ID_LEN))
        if conn is None:
            return sid
        if conn.execute('SELECT 1 FROM posts WHERE short_id = ?', (sid,)).fetchone() is None:
            return sid


def _ensure_short_id_column(conn):
    """老库升级：posts 表补 short_id 列，为历史帖子回填唯一标识并建唯一索引。"""
    cols = {r['name'] for r in conn.execute('PRAGMA table_info(posts)').fetchall()}
    if 'short_id' not in cols:
        conn.execute("ALTER TABLE posts ADD COLUMN short_id TEXT NOT NULL DEFAULT ''")
        print('[db] 已在 posts 表新增 short_id 列（留言标识）')
    empty = conn.execute("SELECT id FROM posts WHERE short_id = ''").fetchall()
    for r in empty:
        conn.execute('UPDATE posts SET short_id = ? WHERE id = ?',
                     (gen_short_id(conn), r['id']))
    if empty:
        print(f'[db] 已为 {len(empty)} 条历史帖子补齐留言标识')
    conn.execute('CREATE UNIQUE INDEX IF NOT EXISTS idx_posts_short_id ON posts(short_id)')


def _seed_super_admin(conn):
    row = conn.execute(
        'SELECT username FROM admins WHERE username = ?', (config.admin_username,),
    ).fetchone()
    if row:
        return
    now = int(datetime.now().timestamp() * 1000)
    conn.execute(
        'INSERT INTO admins (username, password_hash, role, avatar, created_at, updated_at) '
        'VALUES (?, ?, ?, ?, ?, ?)',
        (config.admin_username, security.hash_password(config.admin_password),
         'super', '', now, now),
    )
    print(f'[db] 已创建初始超级管理员: {config.admin_username}')


def _migrate_legacy_json(conn):
    """旧版 data/store.json 一次性导入（如存在且帖子表为空）。"""
    store_path = os.path.join(os.path.dirname(config.db_file), 'store.json')
    if not os.path.exists(store_path):
        return
    count = conn.execute('SELECT COUNT(*) AS c FROM posts').fetchone()['c']
    if count > 0:
        return
    try:
        with open(store_path, 'r', encoding='utf-8') as f:
            parsed = json.load(f)
    except (OSError, ValueError):
        print('[db] 迁移 store.json 失败（跳过）')
        return
    posts = parsed.get('posts') or [] if isinstance(parsed, dict) else []
    ips = parsed.get('blockedIps') or [] if isinstance(parsed, dict) else []
    now = int(datetime.now().timestamp() * 1000)
    for p in posts:
        author = p.get('author') or {}
        conn.execute(
            'INSERT OR IGNORE INTO posts '
            '(id, content, ip, status, created_at, author_username, author_role, author_avatar) '
            'VALUES (?, ?, ?, ?, ?, ?, ?, ?)',
            (p.get('id') or str(uuid.uuid4()), p.get('content') or '', p.get('ip') or '',
             p.get('status') or 'approved', p.get('createdAt') or now,
             author.get('username'), author.get('role'), author.get('avatar') or ''),
        )
    for ip in ips:
        conn.execute('INSERT OR IGNORE INTO blocked_ips (ip) VALUES (?)', (ip,))
    print(f'[db] 已从旧版 store.json 迁移 {len(posts)} 条帖子、{len(ips)} 条封禁IP')
    try:
        os.rename(store_path, store_path + '.migrated.json')
    except OSError:
        pass


# ---------- 请求内连接（每请求独立连接 + WAL，线程安全） ----------

def get_db():
    if 'db' not in g:
        g.db = _init_connection(config.db_file)
    return g.db


def close_db(_exc=None):
    db = g.pop('db', None)
    if db is not None:
        db.close()