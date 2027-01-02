import base64
import json
import os
import sqlite3
import sys
import tempfile
import threading

# 用临时目录隔离数据库与头像，避免污染真实数据；同时支持从任意目录运行
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
_TMP = tempfile.mkdtemp(prefix='campus-wall-test-')
os.environ['DB_FILE'] = os.path.join(_TMP, 'test.db')
os.environ['AVATAR_DIR'] = os.path.join(_TMP, 'avatars')
os.environ['POST_IMAGE_DIR'] = os.path.join(_TMP, 'post-images')
# 关键配置已改为 fail-closed：测试显式提供开发值
os.environ.setdefault('ADMIN_PASSWORD', 'admin123')
os.environ.setdefault('SESSION_SECRET', 'test-only-session-secret')

from app import create_app

import altcha as altcha_lib

# 生成一个测试用 ALTCHA payload（与 app 使用同一 SESSION_SECRET 作为 HMAC 密钥）
_altcha_ch = altcha_lib.create_challenge(
    'PBKDF2/SHA-256', 1000,
    hmac_secret=os.environ['SESSION_SECRET'],
    hmac_key_secret=os.environ['SESSION_SECRET'],
)
_altcha_sol = altcha_lib.solve_challenge(_altcha_ch)
ALTCHA = altcha_lib.Payload(challenge=_altcha_ch, solution=_altcha_sol).to_base64()

app = create_app()
c = app.test_client()
PASS = []
FAIL = []


def check(name, cond, extra=''):
    (PASS if cond else FAIL).append(name)
    print(('  OK  ' if cond else '  FAIL') + f' {name}' + (f'   {extra}' if extra and not cond else ''))


def body(resp):
    try:
        return resp.get_json()
    except Exception:
        return None


def hdr(resp):
    return dict(resp.headers)


# 1. 前台匿名发帖（应 201，成功后立即第二次应被限流 429）
r0 = c.post('/api/posts', json={'content': '未同意协议'})
check('未同意协议 400', r0.status_code == 400 and '协议' in body(r0)['message'],
      json.dumps(body(r0), ensure_ascii=False))
r = c.post('/api/posts', json={'content': '你好，匿名测试帖', 'agreed': True, 'altcha': ALTCHA})
d = body(r)
check('匿名发帖 201', r.status_code == 201 and d.get('ok') is True and d['post']['content'] == '你好，匿名测试帖', json.dumps(d, ensure_ascii=False))
r2 = c.post('/api/posts', json={'content': '第二条，应被限流', 'agreed': True, 'altcha': ALTCHA})
check('限流 429', r2.status_code == 429 and '发得太快' in body(r2)['message'], json.dumps(body(r2), ensure_ascii=False))

# 2. 前台列表
r = c.get('/api/posts?page=1&pageSize=5')
d = body(r)
check('前台列表', r.status_code == 200 and d['ok'] and isinstance(d['rows'], list) and 'createdText' in d['rows'][0])
check('前台帖子不含 ip', 'ip' not in d['rows'][0])

# 3. 静态首页
r = c.get('/')
check('首页 200', r.status_code == 200 and len(r.data) > 0)
r = c.get('/admin.html')
check('admin.html', r.status_code == 200)

# 4. 未登录访问管理接口 -> 401
r = c.get('/api/admin/posts')
check('未登录 401', r.status_code == 401)

# 5. 登录（复用现有 bcrypt 库）
r = c.post('/api/admin/login', json={'username': 'admin', 'password': 'admin123', 'altcha': ALTCHA})
d = body(r)
check('登录 admin', r.status_code == 200 and d['ok'] and d['role'] == 'super')
r = c.post('/api/admin/login', json={'username': 'admin', 'password': 'wrong', 'altcha': ALTCHA})
check('错误密码 401', r.status_code == 401)

# 6. me
r = c.get('/api/admin/me')
d = body(r)
check('me', d['ok'] and d['username'] == 'admin' and d['isSuper'] is True)

# 7. 实名投稿
r = c.post('/api/admin/post', json={'content': '管理员实名帖'})
d = body(r)
check('实名投稿 201', r.status_code == 201 and d['post']['author']['username'] == 'admin' and d['post']['author']['role'] == 'super')

# 8. 管理帖列表：检查 ipMasked / createdText 存在（修复了旧版 IP 丢失 bug）
r = c.get('/api/admin/posts?page=1&pageSize=20&status=all')
d = body(r)
real = next((p for p in d['rows'] if p.get('author')), None)
anon = next((p for p in d['rows'] if not p.get('author')), None)
check('管理帖列表含 ipMasked', all('ipMasked' in p and 'createdText' in p for p in d['rows']))
check('实名帖 author', real is not None and real['author']['username'] == 'admin')

# 9. 批量操作：找一张帖子，批量转 pending，再恢复 approved
pid = d['rows'][0]['id']
r = c.post('/api/admin/posts/batch', json={'op': 'pending', 'ids': [pid]})
check('批量转待审核', r.status_code == 200 and body(r)['count'] == 1)
r = c.post('/api/admin/posts/batch', json={'op': 'approve', 'ids': [pid]})
check('批量通过', r.status_code == 200 and body(r)['count'] == 1)
r = c.post('/api/admin/posts/batch', json={'op': 'delete', 'ids': ['nonexistent']})
check('批量删除不存在', r.status_code == 200 and body(r)['count'] == 0)

# 10. 单条 PATCH / DELETE
r = c.patch(f'/api/admin/posts/{pid}', json={'status': 'hidden'})
check('PATCH hidden', r.status_code == 200 and body(r)['post']['status'] == 'hidden')
r = c.patch(f'/api/admin/posts/{pid}', json={'status': 'approved'})
check('PATCH approved', r.status_code == 200)
r = c.delete(f'/api/admin/posts/{pid}')
check('DELETE 帖子', r.status_code == 200)
r = c.patch('/api/admin/posts/nope', json={'status': 'approved'})
check('PATCH 不存在 404', r.status_code == 404)

# 11. IP 封禁 / 解除 / 批量
r = c.post('/api/admin/ips/block', json={'ip': '203.0.113.9'})
check('封禁 IP', r.status_code == 200 and body(r)['ok'])
r = c.get('/api/admin/ips')
check('IP 列表含打码', any(i['ip'] == '203.0.113.9' and i['ipMasked'] == '203.0.*.*' for i in body(r)['ips']), json.dumps(body(r), ensure_ascii=False))
# 被封禁 IP 发帖被拒
c2 = app.test_client()
r = c2.post('/api/posts', json={'content': '来自被封IP', 'agreed': True, 'altcha': ALTCHA}, environ_overrides={'REMOTE_ADDR': '203.0.113.9'})
check('被封IP发帖被拒', r.status_code == 429)

# 12. 批量解除（计数=去重后 IP 数量，与旧实现一致）
r = c.post('/api/admin/ips/batch-unblock', json={'ips': ['203.0.113.9', '::1']})
check('批量解封', r.status_code == 200 and body(r)['count'] == 2)

# 13. 统计
r = c.get('/api/admin/stats')
d = body(r)
check('统计字段', all(k in d['stats'] for k in ('totalPosts', 'pending', 'hidden', 'approved', 'todayPosts', 'blockedIps')))

# 14. 账号管理：添加/删除普通管理员
r = c.post('/api/admin/users', json={'username': 'op1', 'password': 'pass123'})
check('新增管理员 201', r.status_code == 201 and body(r)['user']['role'] == 'admin')
# 新管理员登录
c3 = app.test_client()
r = c3.post('/api/admin/login', json={'username': 'op1', 'password': 'pass123', 'altcha': ALTCHA})
check('新管理员登录', r.status_code == 200)
# 普通管理员访问 users -> 403
r = c3.get('/api/admin/users')
check('普通管理员 users 403', r.status_code == 403)
# 超管删除
r = c.delete('/api/admin/users/op1')
check('删除管理员', r.status_code == 200)
r = c.delete('/api/admin/users/admin')
check('不能删除超管', r.status_code == 400)

# 15. 改密码
r = c.post('/api/admin/password', json={'oldPassword': 'wrong', 'newPassword': 'newpass1'})
check('旧密码错误', r.status_code == 400)
r = c.post('/api/admin/password', json={'oldPassword': 'admin123', 'newPassword': 'newpass1'})
check('改密码成功', r.status_code == 200)
c.post('/api/admin/password', json={'oldPassword': 'newpass1', 'newPassword': 'admin123'})  # 还原

# 16. 头像上传
png = base64.b64decode('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII=')
data_url = 'data:image/png;base64,' + base64.b64encode(png).decode()
r = c.post('/api/admin/avatar', json={'dataUrl': data_url})
d = body(r)
check('头像上传', r.status_code == 200 and d['ok'] and d['avatar'].startswith('/avatars/'), json.dumps(d, ensure_ascii=False))
if d.get('ok'):
    av = c.get(d['avatar'])
    check('头像可访问', av.status_code == 200)

# 16b. 投稿配图：纯图片投稿、图片可访问、伪造图片被拒、删除帖子同步清理文件
img_c = app.test_client()
r = img_c.post('/api/posts', json={'content': '', 'agreed': True, 'image': data_url, 'altcha': ALTCHA},
               environ_base={'REMOTE_ADDR': '10.0.0.21'})
d = body(r)
check('纯图片投稿 201', r.status_code == 201 and d['post']['image'].startswith('/post-images/'), json.dumps(d, ensure_ascii=False))
img_url = d['post']['image'] if r.status_code == 201 else ''
img_id = d['post']['id'] if r.status_code == 201 else ''
r = c.get(img_url)
check('投稿图片可访问', r.status_code == 200)
bad_url = 'data:image/png;base64,' + base64.b64encode(b'<html>not image</html>').decode()
r = img_c.post('/api/posts', json={'content': '', 'agreed': True, 'image': bad_url, 'altcha': ALTCHA},
               environ_base={'REMOTE_ADDR': '10.0.0.22'})
check('伪造图片被拒 400', r.status_code == 400)
r = c.delete(f'/api/admin/posts/{img_id}')
check('删除带图帖子', r.status_code == 200)
r = c.get(img_url)
check('删除帖子后图片同步清理', r.status_code == 404)
# 实名投稿同样支持配图
r = c.post('/api/admin/post', json={'content': '', 'image': data_url})
d = body(r)
check('实名图片投稿 201', r.status_code == 201 and d['post']['image'].startswith('/post-images/'), json.dumps(d, ensure_ascii=False))
if r.status_code == 201:
    r = c.get(d['post']['image'])
    check('实名投稿图片可访问', r.status_code == 200)
    c.delete(f"/api/admin/posts/{d['post']['id']}")

# 17. 非法 JSON -> 400
r = c.post('/api/posts', data='{bad json', content_type='application/json')
check('非法 JSON 400', r.status_code == 400 and 'JSON' in body(r)['message'])

# 18. 未知 /api -> 404 JSON
r = c.get('/api/unknown-path')
check('未知 /api 404 JSON', r.status_code == 404 and body(r)['ok'] is False)

# 19. 置顶（需登录）
p1 = c.post('/api/admin/post', json={'content': '置顶测试A'}).get_json()['post']
p2 = c.post('/api/admin/post', json={'content': '置顶测试B'}).get_json()['post']
r = c.patch(f"/api/admin/posts/{p1['id']}/pin", json={'pinned': True})
chk = body(r)
check('置顶成功', r.status_code == 200 and chk['ok'] and chk['pinned'] is True and chk['post']['pinned'] is True, json.dumps(chk, ensure_ascii=False))
r = c.get('/api/posts?page=1&pageSize=10')
rows = body(r)['rows']
check('置顶帖排在最前', rows and rows[0]['id'] == p1['id'] and rows[0]['pinned'] is True)
r = c.get('/api/admin/posts?page=1&pageSize=50&status=all')
rp1 = next((x for x in body(r)['rows'] if x['id'] == p1['id']), None)
check('管理列表反映 pinned', rp1 is not None and rp1['pinned'] is True)
r = c.patch(f"/api/admin/posts/{p1['id']}/pin", json={'pinned': False})
check('取消置顶', r.status_code == 200 and body(r)['pinned'] is False)
r = c.patch('/api/admin/posts/nope/pin', json={'pinned': True})
check('置顶不存在 404', r.status_code == 404)

# 20. 留言标识 shortId：每条留言带唯一编号，可按编号搜索
r = c.post('/api/admin/post', json={'content': '标识测试帖A'})
d = body(r)
sid = d['post'].get('shortId', '')
check('实名帖生成标识', r.status_code == 201 and len(sid) == 6, json.dumps(d, ensure_ascii=False))
r = c.post('/api/admin/post', json={'content': '标识测试帖B'})
sid2 = body(r)['post'].get('shortId', '')
check('标识互不重复', sid != sid2 and len(sid2) == 6)
r = c.get(f'/api/posts?page=1&pageSize=5&q={sid}')
rows = body(r)['rows']
check('按标识搜索命中', r.status_code == 200 and len(rows) == 1 and rows[0]['shortId'] == sid,
      json.dumps(body(r), ensure_ascii=False))
r = c.get(f'/api/posts?page=1&pageSize=5&q={sid.lower()}')
check('标识搜索大小写不敏感', any(x['shortId'] == sid for x in body(r)['rows']))
r = c.get('/api/posts?page=1&pageSize=5&q=ZZZZZZ')
check('搜索不存在标识返回空', body(r)['total'] == 0 and body(r)['rows'] == [])
check('前台列表含 shortId', all(len(x['shortId']) == 6 for x in c.get('/api/posts?page=1&pageSize=5').get_json()['rows']))

# 21. 屏蔽词：管理端增删查 + 投稿/评论拦截 + 大小写不敏感
r = c.post('/api/admin/words', json={'word': '违禁词'})
check('添加屏蔽词', r.status_code == 200 and body(r)['ok'], json.dumps(body(r), ensure_ascii=False))
r = c.get('/api/admin/words')
check('屏蔽词列表', '违禁词' in body(r)['words'])
r = c.post('/api/admin/words', json={'word': '  '})
check('空屏蔽词被拒 400', r.status_code == 400)
w_c = app.test_client()
r = w_c.post('/api/posts', json={'content': '这里包含违禁词哦', 'agreed': True, 'altcha': ALTCHA},
             environ_base={'REMOTE_ADDR': '10.0.0.31'})
check('投稿含屏蔽词被拒 400', r.status_code == 400 and '屏蔽词' in body(r)['message']
      and '违禁词' not in body(r)['message'],
      json.dumps(body(r), ensure_ascii=False))
r = w_c.post('/api/posts', json={'content': '正常内容测试', 'agreed': True, 'altcha': ALTCHA},
             environ_base={'REMOTE_ADDR': '10.0.0.31'})
check('被拒后仍可正常投稿', r.status_code == 201, json.dumps(body(r), ensure_ascii=False))
target = body(r)['post']['id'] if r.status_code == 201 else ''
r = w_c.post(f'/api/posts/{target}/comments', json={'content': '评论含违禁词', 'altcha': ALTCHA},
             environ_base={'REMOTE_ADDR': '10.0.0.31'})
check('评论含屏蔽词被拒 400', r.status_code == 400 and '屏蔽词' in body(r)['message'],
      json.dumps(body(r), ensure_ascii=False))
r = c.post('/api/admin/post', json={'content': '实名帖含违禁词'})
check('实名投稿含屏蔽词被拒 400', r.status_code == 400 and '屏蔽词' in body(r)['message'],
      json.dumps(body(r), ensure_ascii=False))
r = c.post('/api/admin/words', json={'word': 'BadWord'})
check('添加英文屏蔽词', r.status_code == 200)
r = c.post('/api/admin/post', json={'content': 'this is badword test'})
check('英文屏蔽词大小写不敏感', r.status_code == 400, str(r.status_code))
r = c.post('/api/admin/words/remove', json={'word': '违禁词'})
check('删除屏蔽词', r.status_code == 200 and body(r)['ok'])
r = c.post('/api/admin/words/remove', json={'word': 'BadWord'})
check('删除英文屏蔽词', r.status_code == 200)
r = c.post('/api/admin/words/remove', json={'word': '不存在词'})
check('删除不存在屏蔽词 404', r.status_code == 404)
r = c.get('/api/admin/words')
check('删除后屏蔽词列表为空', body(r)['words'] == [])

# 22. ALTCHA 人机验证：缺失/伪造被拒，challenge 接口可用
anon = app.test_client()
r = anon.post('/api/posts', json={'content': '无验证投稿', 'agreed': True},
              environ_base={'REMOTE_ADDR': '10.0.0.41'})
check('缺少人机验证被拒 400', r.status_code == 400 and '人机验证' in (body(r) or {}).get('message', ''),
      json.dumps(body(r), ensure_ascii=False))
r = anon.post('/api/posts', json={'content': '伪造验证', 'agreed': True, 'altcha': 'ZmFrZQ=='},
              environ_base={'REMOTE_ADDR': '10.0.0.42'})
check('伪造人机验证被拒 400', r.status_code == 400 and '人机验证' in (body(r) or {}).get('message', ''),
      json.dumps(body(r), ensure_ascii=False))
r = anon.post('/api/admin/login', json={'username': 'admin', 'password': 'admin123'})
check('登录缺少人机验证被拒 400', r.status_code == 400 and '人机验证' in (body(r) or {}).get('message', ''),
      json.dumps(body(r), ensure_ascii=False))
r = anon.get('/api/altcha/challenge')
d = body(r) or {}
check('ALTCHA challenge 接口', r.status_code == 200 and 'parameters' in d and 'signature' in d,
      json.dumps(d, ensure_ascii=False))

# 23. 并发：同 IP 同时发帖，原子限流只允许一条成功
_barrier = threading.Barrier(2)
_results = []


def _post_concurrently():
    cl = app.test_client()
    _barrier.wait()
    resp = cl.post('/api/posts', json={'content': '并发限流测试', 'agreed': True, 'altcha': ALTCHA},
                   environ_base={'REMOTE_ADDR': '10.0.0.51'})
    _results.append(resp.status_code)


_t1 = threading.Thread(target=_post_concurrently)
_t2 = threading.Thread(target=_post_concurrently)
_t1.start()
_t2.start()
_t1.join()
_t2.join()
check('并发发帖只成功一条', sorted(_results) == [201, 429], str(_results))

# 24. 批量删除：单事务级联清理评论与举报，无孤儿数据
_pb = c.post('/api/admin/post', json={'content': '批量删除级联测试'}).get_json()['post']
_cl = app.test_client()
r = _cl.post(f"/api/posts/{_pb['id']}/comments", json={'content': '级联评论', 'altcha': ALTCHA},
             environ_base={'REMOTE_ADDR': '10.0.0.52'})
comment_ok = r.status_code == 201
r = _cl.post(f"/api/posts/{_pb['id']}/report", json={'reason': '测试'},
             environ_base={'REMOTE_ADDR': '10.0.0.53'})
report_ok = r.status_code == 201
r = c.post('/api/admin/posts/batch', json={'op': 'delete', 'ids': [_pb['id']]})
_db = sqlite3.connect(os.environ['DB_FILE'])
_c_left = _db.execute('SELECT COUNT(*) FROM comments WHERE post_id = ?', (_pb['id'],)).fetchone()[0]
_r_left = _db.execute('SELECT COUNT(*) FROM reports WHERE post_id = ?', (_pb['id'],)).fetchone()[0]
_db.close()
check('批量删除级联清理', comment_ok and report_ok and body(r)['count'] == 1
      and _c_left == 0 and _r_left == 0,
      f'comment_ok={comment_ok} report_ok={report_ok} count={body(r)} left={_c_left}/{_r_left}')

# 25. 管理员重名：靠主键唯一约束返回 400 而非 500
r = c.post('/api/admin/users', json={'username': 'dupuser', 'password': 'pass123'})
check('创建管理员', r.status_code == 201)
r = c.post('/api/admin/users', json={'username': 'dupuser', 'password': 'pass123'})
check('重名管理员被拒 400', r.status_code == 400 and '已存在' in (body(r) or {}).get('message', ''),
      json.dumps(body(r), ensure_ascii=False))
c.delete('/api/admin/users/dupuser')

# 26. 分区：管理员增删、前台列表、投稿选分区、按分区筛选、删除分区清空归属
r = c.post('/api/admin/sections', json={'name': '学习'})
check('添加分区', r.status_code == 200 and body(r)['ok'], json.dumps(body(r), ensure_ascii=False))
r = c.post('/api/admin/sections', json={'name': '学习'})
check('重名分区被拒 400', r.status_code == 400, str(r.status_code))
r = c.post('/api/admin/sections', json={'name': '  '})
check('空分区名被拒 400', r.status_code == 400)
r = c.post('/api/admin/sections', json={'name': '生活'})
check('添加第二个分区', r.status_code == 200)
r = c.get('/api/admin/sections')
check('分区列表', set(body(r)['sections']) == {'学习', '生活'}, json.dumps(body(r), ensure_ascii=False))
r = anon.get('/api/sections')
check('前台分区列表', r.status_code == 200 and set(body(r)['sections']) == {'学习', '生活'})
_sec = app.test_client()
r = _sec.post('/api/posts', json={'content': '分区帖子Q', 'agreed': True, 'altcha': ALTCHA, 'section': '学习'},
              environ_base={'REMOTE_ADDR': '10.0.0.61'})
check('带分区投稿 201', r.status_code == 201 and body(r)['post']['section'] == '学习',
      json.dumps(body(r), ensure_ascii=False))
r = _sec.post('/api/posts', json={'content': '分区帖子W', 'agreed': True, 'altcha': ALTCHA, 'section': '生活'},
              environ_base={'REMOTE_ADDR': '10.0.0.62'})
check('第二分区投稿 201', r.status_code == 201 and body(r)['post']['section'] == '生活',
      json.dumps(body(r), ensure_ascii=False))
r = _sec.post('/api/posts', json={'content': '不存在的分区', 'agreed': True, 'altcha': ALTCHA, 'section': '不存在'},
              environ_base={'REMOTE_ADDR': '10.0.0.63'})
check('不存在的分区被拒 400', r.status_code == 400, str(r.status_code))
r = c.get('/api/posts?page=1&pageSize=50&section=学习')
_rows = body(r)['rows']
check('按分区筛选', r.status_code == 200 and _rows and all(x['section'] == '学习' for x in _rows),
      json.dumps([x.get('section') for x in _rows], ensure_ascii=False))
r = c.post('/api/admin/sections/remove', json={'name': '学习'})
check('删除分区', r.status_code == 200 and body(r)['ok'])
r = c.get('/api/posts?page=1&pageSize=50&section=学习')
check('删除分区后筛选为空', body(r)['total'] == 0)
r = c.get('/api/posts?page=1&pageSize=50')
_learn = [x for x in body(r)['rows'] if x['content'] == '分区帖子Q']
check('删除分区后帖子保留且归属清空', len(_learn) == 1 and _learn[0]['section'] == '',
      json.dumps(_learn, ensure_ascii=False))
r = c.post('/api/admin/sections/remove', json={'name': '不存在分区'})
check('删除不存在分区 404', r.status_code == 404)

# 99. 登出后 401
r = c.post('/api/admin/logout')
r = c.get('/api/admin/me')
check('登出后 401', r.status_code == 401)

# 100. 登录防爆破：连续失败达阈值后锁定该 IP
from app import rate_limit as _rl
_rl.login_limiter.reset('10.0.0.9')
codes = []
for _ in range(6):
    r = c.post('/api/admin/login', json={'username': 'admin', 'password': 'wrong', 'altcha': ALTCHA},
               environ_base={'REMOTE_ADDR': '10.0.0.9'})
    codes.append(r.status_code)
check('登录失败 5 次后锁定 429', codes[:5] == [401] * 5 and codes[5] == 429, str(codes))
r = c.post('/api/admin/login', json={'username': 'admin', 'password': 'admin123', 'altcha': ALTCHA},
           environ_base={'REMOTE_ADDR': '10.0.0.9'})
check('锁定期间正确口令也被拒 429', r.status_code == 429, str(r.status_code))
_rl.login_limiter.reset('10.0.0.9')

# 101. 直连后端时伪造 X-Forwarded-For 不被采信（限流按真实对端 IP 计）
_rl.login_limiter.reset('10.0.0.7')
for i in range(5):
    c.post('/api/admin/login', json={'username': 'admin', 'password': 'wrong', 'altcha': ALTCHA},
           environ_base={'REMOTE_ADDR': '10.0.0.7'},
           headers={'X-Forwarded-For': f'1.1.1.{i}'})
r = c.post('/api/admin/login', json={'username': 'admin', 'password': 'wrong', 'altcha': ALTCHA},
           environ_base={'REMOTE_ADDR': '10.0.0.7'},
           headers={'X-Forwarded-For': '1.1.1.99'})
check('伪造 XFF 无法绕过限流', r.status_code == 429, str(r.status_code))
_rl.login_limiter.reset('10.0.0.7')

print()
print(f'===== 结果: {len(PASS)} 通过 / {len(FAIL)} 失败 =====')
if FAIL:
    print('失败项:', FAIL)
    raise SystemExit(1)