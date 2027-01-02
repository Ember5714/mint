'use strict';
(function () {
  const $ = id => document.getElementById(id);
  const toastEl = $('toast');
  let toastTimer = null;
  function toast(msg, isError) {
    toastEl.textContent = msg;
    toastEl.className = 'toast show' + (isError ? ' error' : '');
    if (toastTimer) clearTimeout(toastTimer);
    toastTimer = setTimeout(() => { toastEl.className = 'toast'; }, 2400);
  }

  const esc = s => {
    const d = document.createElement('div');
    d.textContent = s == null ? '' : String(s);
    return d.innerHTML;
  };
  // 属性上下文专用：esc() 不转义引号，直接拼进属性会被闭合逃逸
  const escAttr = s => esc(s).replace(/"/g, '&quot;').replace(/'/g, '&#39;');

  async function api(url, method, body) {
    try {
      const res = await fetch(url, {
        method,
        headers: { 'Content-Type': 'application/json' },
        body: body ? JSON.stringify(body) : undefined
      });
      const data = await res.json();
      if (res.status === 401) { location.href = '/login.html'; }
      return data;
    } catch (e) {
      return { ok: false, message: '网络错误' };
    }
  }

  // ---------- 登录态 ----------
  let me = null; // { username, role, isSuper, avatar }
  async function checkAuth() {
    try {
      const res = await fetch('/api/admin/me');
      if (!res.ok) { location.href = '/login.html'; return false; }
      const data = await res.json();
      me = data;
      $('whoami').textContent = esc(me.username);
      $('roleBadge').textContent = me.isSuper ? '超管' : '管';
      $('roleBadge').className = 'badge ' + (me.isSuper ? 'badge-super' : 'badge-admin');
      if (me.isSuper) $('tabUsersBtn').style.display = '';
      renderTopAvatar();
      return true;
    } catch (e) {
      location.href = '/login.html';
      return false;
    }
  }

  function renderTopAvatar() {
    const slot = $('topAvatar');
    if (me && me.avatar) {
      slot.className = 'avatar-slot';
      slot.innerHTML = `<img src="${esc(me.avatar)}" alt="">`;
    } else {
      slot.className = 'avatar-slot colored';
      slot.textContent = me && me.isSuper ? '超' : '管';
    }
  }

  function renderMyAvatar() {
    const slot = $('myAvatar');
    if (me && me.avatar) {
      slot.className = 'avatar-preview';
      slot.innerHTML = `<img src="${esc(me.avatar)}" alt="">`;
    } else {
      slot.className = 'avatar-preview colored';
      slot.textContent = me && me.isSuper ? '超' : '管';
    }
  }

  $('logoutBtn').addEventListener('click', async () => {
    await fetch('/api/admin/logout', { method: 'POST' });
    location.href = '/login.html';
  });

  // ---------- Tabs ----------
  const currentTab = { name: 'posts' };
  document.querySelectorAll('.tab-btn').forEach(btn => {
    btn.addEventListener('click', () => {
      document.querySelectorAll('.tab-btn').forEach(b => b.classList.remove('active'));
      btn.classList.add('active');
      currentTab.name = btn.dataset.tab;
      document.querySelectorAll('.tab-panel').forEach(p => p.classList.remove('active'));
      $('tab-' + currentTab.name).classList.add('active');
      if (currentTab.name === 'posts') loadPosts(1);
      if (currentTab.name === 'comments') loadComments(1);
      if (currentTab.name === 'reports') loadReports(1);
      if (currentTab.name === 'ips') loadIps();
      if (currentTab.name === 'words') loadWords();
      if (currentTab.name === 'sections' || currentTab.name === 'real') loadSectionsAdmin();
      if (currentTab.name === 'stats') loadStats();
      if (currentTab.name === 'profile') initProfile();
      if (currentTab.name === 'users') loadUsers();
    });
  });

  // ---------- 帖子管理 ----------
  const statusMap = { pending: '待审核', approved: '已显示', hidden: '已隐藏' };
  const statusClass = { pending: 's-pending', approved: 's-approved', hidden: 's-hidden' };
  let postPage = 1;
  let postStatus = 'all';
  const pageSize = 20;
  const selected = new Set(); // 被勾选的帖子 id（跨页保留）

  function updatePostSelectionUI() {
    const n = selected.size;
    $('selCount').textContent = `已选 ${n}`;
    $('batchApprove').disabled = n === 0;
    $('batchHide').disabled = n === 0;
    $('batchPending').disabled = n === 0;
    $('batchDelete').disabled = n === 0;
    // 本页是否全选
    const boxes = [...document.querySelectorAll('#adminPostList .sel-check')];
    const allChecked = boxes.length > 0 && boxes.every(b => selected.has(b.dataset.sel));
    $('selectAll').checked = allChecked;
  }

  async function runPostBatch(op) {
    const ids = [...selected];
    if (!ids.length) return;
    if (op === 'delete' && !confirm(`确定删除选中的 ${ids.length} 条帖子吗？删除后不可恢复。`)) return;
    const r = await api('/api/admin/posts/batch', 'POST', { op, ids });
    if (r.ok) {
      toast(`已处理 ${r.count} 条`);
      selected.clear();
      updatePostSelectionUI();
      loadPosts(postPage);
    } else {
      toast(r.message || '批量操作失败', true);
    }
  }

  $('selectAll').addEventListener('change', () => {
    document.querySelectorAll('#adminPostList .sel-check').forEach(b => {
      b.checked = $('selectAll').checked;
      if (b.checked) selected.add(b.dataset.sel);
      else selected.delete(b.dataset.sel);
    });
    updatePostSelectionUI();
  });
  $('batchApprove').addEventListener('click', () => runPostBatch('approve'));
  $('batchHide').addEventListener('click', () => runPostBatch('hidden'));
  $('batchPending').addEventListener('click', () => runPostBatch('pending'));
  $('batchDelete').addEventListener('click', () => runPostBatch('delete'));

  document.querySelectorAll('#tab-posts .filter-btn').forEach(b => {
    b.addEventListener('click', () => {
      document.querySelectorAll('#tab-posts .filter-btn').forEach(x => x.classList.remove('active'));
      b.classList.add('active');
      postStatus = b.dataset.status;
      loadPosts(1);
    });
  });

  async function loadPosts(page) {
    postPage = page;
    const listEl = $('adminPostList');
    listEl.innerHTML = '<p class="empty">加载中……</p>';
    try {
      const res = await fetch(`/api/admin/posts?page=${page}&pageSize=${pageSize}&status=${postStatus}`);
      const data = await res.json();
      if (!data.ok) throw new Error(data.message || '加载失败');
      $('postsTotal').textContent = `当前筛选 ${data.total} 条`;
      if (!data.rows.length) {
        listEl.innerHTML = '<p class="empty">暂无帖子</p>';
        renderAdminPagination(null);
        return;
      }
      listEl.innerHTML = '';
      data.rows.forEach(p => listEl.appendChild(renderPostRow(p)));
      listEl.querySelectorAll('p.admin-content').forEach(finalizeClamp);
      renderAdminPagination(data);
      updatePostSelectionUI();
    } catch (e) {
      listEl.innerHTML = `<p class="empty">${esc(e.message)}</p>`;
      updatePostSelectionUI();
    }
  }

  function authorChip(p) {
    if (p.author && p.author.username) {
      const badge = p.author.role === 'super'
        ? '<span class="badge badge-super">超管</span>'
        : '<span class="badge badge-admin">管</span>';
      return `<span class="admin-name">${esc(p.author.username)} ${badge}</span>`;
    }
    return '<span class="badge badge-anon">匿名</span>';
  }

  function renderPostRow(p) {
    const row = document.createElement('div');
    row.className = 'admin-row';
    const actions = [];
    if (p.status === 'pending') {
      actions.push(['通过', 'approved']);
    } else if (p.status === 'approved') {
      actions.push(['隐藏', 'hidden']);
    } else if (p.status === 'hidden') {
      actions.push(['恢复显示', 'approved']);
    }
    const actionHtml = actions.map(([label, status]) =>
      `<button class="btn btn-sm" data-action="set" data-id="${p.id}" data-status="${status}">${label}</button>`
    ).join('');
    row.innerHTML = `
      <div class="admin-row-head">
        <label class="sel-col" title="选择该帖子">
          <input type="checkbox" class="sel-check" data-sel="${p.id}" ${selected.has(p.id) ? 'checked' : ''} />
        </label>
        <span class="badge ${statusClass[p.status] || ''}">${statusMap[p.status] || p.status}</span>
        ${authorChip(p)}
        <span class="admin-time">${esc(p.createdText)}</span>
        <span class="admin-ip">IP: ${esc(p.ipMasked)}</span>
      </div>
      <p class="admin-content clamp-text">${esc(p.content)}</p>
      ${p.image ? `<img class="admin-post-image" src="${escAttr(p.image)}" alt="帖子图片" loading="lazy" />` : ''}
      <div class="admin-actions">
        ${actionHtml}
        <button class="btn btn-sm ${p.pinned ? 'btn-pin-on' : ''}" data-action="pin" data-id="${p.id}" data-pinned="${p.pinned ? 1 : 0}">${p.pinned ? '取消置顶' : '置顶'}</button>
        <button class="btn btn-sm btn-danger" data-action="block" data-id="${p.id}" data-ip="${escAttr(p.ip)}">封禁此 IP</button>
        <button class="btn btn-sm btn-danger" data-action="del" data-id="${p.id}">删除</button>
      </div>
    `;
    const cb = row.querySelector('.sel-check');
    if (cb) {
      cb.addEventListener('change', () => {
        if (cb.checked) selected.add(p.id);
        else selected.delete(p.id);
        updatePostSelectionUI();
      });
    }
    row.addEventListener('click', async (e) => {
      const btn = e.target.closest('button[data-action]');
      if (!btn) return;
      const id = btn.dataset.id;
      const action = btn.dataset.action;
      if (action === 'set') {
        const r = await api(`/api/admin/posts/${id}`, 'PATCH', { status: btn.dataset.status });
        if (r.ok) { toast('操作成功'); loadPosts(postPage); } else toast(r.message, true);
      } else if (action === 'del') {
        if (!confirm('确定删除这条帖子吗？删除后不可恢复。')) return;
        const r = await api(`/api/admin/posts/${id}`, 'DELETE');
        if (r.ok) { toast('已删除'); loadPosts(postPage); } else toast(r.message, true);
      } else if (action === 'block') {
        if (!confirm(`确定封禁 IP ${btn.dataset.ip || '(未知IP)'} 吗？该 IP 将无法再发帖。`)) return;
        const r = await api('/api/admin/ips/block', 'POST', { ip: btn.dataset.ip });
        if (r.ok) toast('已封禁该 IP'); else toast(r.message, true);
      } else if (action === 'pin') {
        const setPinned = btn.dataset.pinned === '1' ? false : true;
        const r = await api(`/api/admin/posts/${id}/pin`, 'PATCH', { pinned: setPinned });
        if (r.ok) { toast(setPinned ? '已置顶' : '已取消置顶'); loadPosts(postPage); }
        else toast(r.message, true);
      }
    });
    return row;
  }

  // 超过 3 行时收起并显示「展开全文」按钮；未超过 3 行保持原样
  function finalizeClamp(el) {
    if (!el || !el.textContent.trim()) {
      if (el) el.classList.remove('clamp-text');
      return;
    }
    const wrap = document.createElement('div');
    wrap.className = 'clamp-wrap collapsed';
    el.replaceWith(wrap);
    wrap.appendChild(el);
    if (el.scrollHeight <= el.clientHeight + 1) {
      wrap.replaceWith(el);
      el.classList.remove('clamp-text');
      return;
    }
    const btn = document.createElement('button');
    btn.type = 'button';
    btn.className = 'clamp-btn';
    btn.textContent = '展开全文 ▾';
    wrap.appendChild(btn);
    btn.addEventListener('click', () => {
      const collapsed = wrap.classList.toggle('collapsed');
      btn.textContent = collapsed ? '展开全文 ▾' : '收起 ▴';
    });
  }

  function renderAdminPagination(data) {
    const pg = $('adminPagination');
    pg.innerHTML = '';
    if (!data || data.totalPages <= 1) return;
    const mk = (label, page, disabled) => {
      const b = document.createElement('button');
      b.className = 'page-btn' + (disabled ? ' disabled' : '');
      b.textContent = label;
      b.disabled = disabled;
      b.addEventListener('click', () => loadPosts(page));
      return b;
    };
    pg.appendChild(mk('上一页', postPage - 1, postPage <= 1));
    const s = document.createElement('span');
    s.className = 'page-info';
    s.textContent = `${postPage} / ${data.totalPages}`;
    pg.appendChild(s);
    pg.appendChild(mk('下一页', postPage + 1, postPage >= data.totalPages));
  }

  // ---------- IP 封禁 ----------
  $('blockForm').addEventListener('submit', async (e) => {
    e.preventDefault();
    const ip = $('blockIp').value.trim();
    if (!ip) return toast('请输入 IP', true);
    const r = await api('/api/admin/ips/block', 'POST', { ip });
    if (r.ok) { toast(`已封禁 ${ip}`); $('blockIp').value = ''; loadIps(); }
    else toast(r.message, true);
  });

  const selectedIps = new Set();
  function updateIpSelectionUI() {
    const n = selectedIps.size;
    $('ipSelCount').textContent = `已选 ${n}`;
    $('batchUnblock').disabled = n === 0;
    const boxes = [...document.querySelectorAll('#blockedList .sel-check-ip')];
    $('selectAllIps').checked = boxes.length > 0 && boxes.every(b => selectedIps.has(b.dataset.ip));
  }
  $('selectAllIps').addEventListener('change', () => {
    document.querySelectorAll('#blockedList .sel-check-ip').forEach(b => {
      b.checked = $('selectAllIps').checked;
      if (b.checked) selectedIps.add(b.dataset.ip);
      else selectedIps.delete(b.dataset.ip);
    });
    updateIpSelectionUI();
  });
  $('batchUnblock').addEventListener('click', async () => {
    const ips = [...selectedIps];
    if (!ips.length) return;
    if (!confirm(`确定解除选中的 ${ips.length} 个 IP 的封禁吗？`)) return;
    const r = await api('/api/admin/ips/batch-unblock', 'POST', { ips });
    if (r.ok) {
      toast(`已解除 ${r.count} 个 IP`);
      selectedIps.clear();
      loadIps();
    } else {
      toast(r.message || '操作失败', true);
    }
  });

  async function loadIps() {
    const listEl = $('blockedList');
    listEl.innerHTML = '<p class="empty">加载中……</p>';
    const r = await api('/api/admin/ips', 'GET');
    if (!r.ok) return;
    if (!r.ips.length) {
      listEl.innerHTML = '<p class="empty">暂无被封禁的 IP</p>';
      updateIpSelectionUI();
      return;
    }
    listEl.innerHTML = '';
    r.ips.forEach(item => {
      const rowEl = document.createElement('div');
      rowEl.className = 'admin-row inline-row';
      rowEl.innerHTML = `
        <div class="ip-select-cell">
          <label class="sel-col" title="选择该 IP">
            <input type="checkbox" class="sel-check-ip" data-ip="${escAttr(item.ip)}" />
          </label>
          <span class="admin-ip">${esc(item.ip)}</span>
        </div>
        <button class="btn btn-sm" data-unblock="${escAttr(item.ip)}">解除封禁</button>
      `;
      const ck = rowEl.querySelector('.sel-check-ip');
      ck.addEventListener('change', () => {
        if (ck.checked) selectedIps.add(item.ip);
        else selectedIps.delete(item.ip);
        updateIpSelectionUI();
      });
      rowEl.querySelector('button').addEventListener('click', async (ev) => {
        const ur = await api('/api/admin/ips/unblock', 'POST', { ip: item.ip });
        if (ur.ok) { toast('已解除封禁'); loadIps(); } else toast(ur.message, true);
      });
      listEl.appendChild(rowEl);
    });
    updateIpSelectionUI();
  }

  // ---------- 屏蔽词 ----------
  $('wordForm').addEventListener('submit', async (e) => {
    e.preventDefault();
    const word = $('wordInput').value.trim();
    if (!word) return toast('请输入屏蔽词', true);
    const r = await api('/api/admin/words', 'POST', { word });
    if (r.ok) { toast(`已添加屏蔽词：${word}`); $('wordInput').value = ''; loadWords(); }
    else toast(r.message, true);
  });

  async function loadWords() {
    const listEl = $('wordList');
    listEl.innerHTML = '<p class="empty">加载中……</p>';
    const r = await api('/api/admin/words', 'GET');
    if (!r.ok) return;
    if (!r.words.length) {
      listEl.innerHTML = '<p class="empty">暂无屏蔽词</p>';
      return;
    }
    listEl.innerHTML = '';
    r.words.forEach(word => {
      const rowEl = document.createElement('div');
      rowEl.className = 'admin-row inline-row';
      rowEl.innerHTML = `
        <span class="admin-word">${esc(word)}</span>
        <button class="btn btn-sm">删除</button>
      `;
      rowEl.querySelector('button').addEventListener('click', async () => {
        const dr = await api('/api/admin/words/remove', 'POST', { word });
        if (dr.ok) { toast('已删除屏蔽词'); loadWords(); } else toast(dr.message, true);
      });
      listEl.appendChild(rowEl);
    });
  }

  // ---------- 分区 ----------
  $('sectionForm').addEventListener('submit', async (e) => {
    e.preventDefault();
    const name = $('sectionInput').value.trim();
    if (!name) return toast('请输入分区名称', true);
    const r = await api('/api/admin/sections', 'POST', { name });
    if (r.ok) { toast(`已添加分区：${name}`); $('sectionInput').value = ''; loadSectionsAdmin(); }
    else toast(r.message, true);
  });

  async function loadSectionsAdmin() {
    const r = await api('/api/admin/sections', 'GET');
    if (!r.ok) return;
    const sections = r.sections || [];

    // 实名投稿的分区下拉
    const sel = $('realSection');
    sel.innerHTML = '';
    if (sections.length) {
      const opt0 = document.createElement('option');
      opt0.value = '';
      opt0.textContent = '不分区';
      sel.appendChild(opt0);
      sections.forEach(s => {
        const o = document.createElement('option');
        o.value = s;
        o.textContent = s;
        sel.appendChild(o);
      });
      $('realSectionPick').hidden = false;
    } else {
      $('realSectionPick').hidden = true;
    }

    // 分区管理列表
    const listEl = $('sectionList');
    if (!sections.length) {
      listEl.innerHTML = '<p class="empty">暂无分区</p>';
      return;
    }
    listEl.innerHTML = '';
    sections.forEach(name => {
      const rowEl = document.createElement('div');
      rowEl.className = 'admin-row inline-row';
      rowEl.innerHTML = `
        <span class="admin-word">${esc(name)}</span>
        <button class="btn btn-sm">删除</button>
      `;
      rowEl.querySelector('button').addEventListener('click', async () => {
        if (!confirm(`确定删除分区「${name}」吗？该分区下的帖子会变为未分区（帖子保留）。`)) return;
        const dr = await api('/api/admin/sections/remove', 'POST', { name });
        if (dr.ok) { toast('已删除分区'); loadSectionsAdmin(); } else toast(dr.message, true);
      });
      listEl.appendChild(rowEl);
    });
  }

  // ---------- 统计 ----------
  async function loadStats() {
    const grid = $('statGrid');
    const r = await api('/api/admin/stats', 'GET');
    if (!r.ok) return;
    const s = r.stats;
    const items = [
      ['帖子总数', s.totalPosts],
      ['已显示', s.approved],
      ['待审核', s.pending],
      ['已隐藏', s.hidden],
      ['今日新增', s.todayPosts],
      ['评论总数', s.commentTotal],
      ['待处理举报', s.openReports],
      ['封禁 IP 数', s.blockedIps]
    ];
    grid.innerHTML = items.map(([label, value]) => `
      <div class="stat-card card">
        <div class="stat-value">${Number(value || 0)}</div>
        <div class="stat-label">${label}</div>
      </div>
    `).join('');
  }

  // ---------- 评论管理 ----------
  let commentPage = 1;
  const commentPageSize = 20;

  function renderListPagination(el, page, totalPages, loadFn) {
    el.innerHTML = '';
    if (!totalPages || totalPages <= 1) return;
    const mk = (label, p, disabled) => {
      const b = document.createElement('button');
      b.className = 'page-btn' + (disabled ? ' disabled' : '');
      b.textContent = label;
      b.disabled = disabled;
      b.addEventListener('click', () => loadFn(p));
      return b;
    };
    el.appendChild(mk('上一页', page - 1, page <= 1));
    const s = document.createElement('span');
    s.className = 'page-info';
    s.textContent = `${page} / ${totalPages}`;
    el.appendChild(s);
    el.appendChild(mk('下一页', page + 1, page >= totalPages));
  }

  async function loadComments(page) {
    commentPage = page;
    const listEl = $('commentList');
    listEl.innerHTML = '<p class="empty">加载中……</p>';
    const r = await api(`/api/admin/comments?page=${page}&pageSize=${commentPageSize}`, 'GET');
    if (!r.ok) { listEl.innerHTML = `<p class="empty">${esc(r.message || '加载失败')}</p>`; return; }
    $('commentsTotal').textContent = `共 ${r.total} 条评论`;
    if (!r.rows.length) {
      listEl.innerHTML = '<p class="empty">暂无评论</p>';
      $('commentPagination').innerHTML = '';
      return;
    }
    listEl.innerHTML = '';
    r.rows.forEach(c => listEl.appendChild(renderCommentRow(c)));
    renderListPagination($('commentPagination'), r.page, r.totalPages, loadComments);
  }

  function renderCommentRow(c) {
    const row = document.createElement('div');
    row.className = 'admin-row';
    row.innerHTML = `
      <div class="admin-row-head">
        <span class="admin-ip">IP: ${esc(c.ipMasked)}</span>
        <span class="admin-time">${esc(c.createdText)}</span>
      </div>
      <p class="admin-content">${esc(c.content)}</p>
      <p class="comment-context">所属帖子：${esc(c.postContent || '（帖子已删除）')}</p>
      <div class="admin-actions">
        <button class="btn btn-sm btn-danger" data-del="${esc(c.id)}">删除评论</button>
      </div>
    `;
    row.querySelector('[data-del]').addEventListener('click', async () => {
      if (!confirm('确定删除这条评论吗？')) return;
      const dr = await api(`/api/admin/comments/${encodeURIComponent(c.id)}`, 'DELETE');
      if (dr.ok) { toast('已删除'); loadComments(commentPage); } else toast(dr.message || '删除失败', true);
    });
    return row;
  }

  // ---------- 举报管理 ----------
  let reportPage = 1;
  let reportStatus = 'open';
  const reportPageSize = 20;

  document.querySelectorAll('#tab-reports .filter-btn').forEach(b => {
    b.addEventListener('click', () => {
      document.querySelectorAll('#tab-reports .filter-btn').forEach(x => x.classList.remove('active'));
      b.classList.add('active');
      reportStatus = b.dataset.status;
      loadReports(1);
    });
  });

  async function loadReports(page) {
    reportPage = page;
    const listEl = $('reportList');
    listEl.innerHTML = '<p class="empty">加载中……</p>';
    const r = await api(`/api/admin/reports?page=${page}&pageSize=${reportPageSize}&status=${reportStatus}`, 'GET');
    if (!r.ok) { listEl.innerHTML = `<p class="empty">${esc(r.message || '加载失败')}</p>`; return; }
    const label = reportStatus === 'open' ? '待处理' : '已处理';
    $('reportsTotal').textContent = `${label} ${r.total} 条` + (r.openCount ? `（其中待处理 ${r.openCount} 条）` : '');
    if (!r.rows.length) {
      listEl.innerHTML = '<p class="empty">暂无举报</p>';
      $('reportPagination').innerHTML = '';
      return;
    }
    listEl.innerHTML = '';
    r.rows.forEach(rep => listEl.appendChild(renderReportRow(rep)));
    renderListPagination($('reportPagination'), r.page, r.totalPages, loadReports);
  }

  function renderReportRow(rep) {
    const row = document.createElement('div');
    row.className = 'admin-row';
    const reason = rep.reason ? `<p class="report-reason">举报理由：${esc(rep.reason)}</p>` : '';
    const statusBadge = rep.status === 'open'
      ? '<span class="badge s-pending">待处理</span>'
      : '<span class="badge s-hidden">已处理</span>';
    row.innerHTML = `
      <div class="admin-row-head">
        ${statusBadge}
        <span class="admin-ip">IP: ${esc(rep.ipMasked)}</span>
        <span class="admin-time">${esc(rep.createdText)}</span>
      </div>
      <p class="comment-context">被举报帖子：${esc(rep.postContent || '（帖子已删除）')}</p>
      ${reason}
      <div class="admin-actions">
        ${rep.status === 'open' ? `<button class="btn btn-sm" data-resolve="${esc(rep.id)}">标记已处理</button>` : ''}
        ${rep.postId ? `<button class="btn btn-sm btn-danger" data-delpost="${esc(rep.postId)}">删除该帖子</button>` : ''}
        <button class="btn btn-sm btn-danger" data-del="${esc(rep.id)}">删除举报记录</button>
      </div>
    `;
    const resBtn = row.querySelector('[data-resolve]');
    if (resBtn) resBtn.addEventListener('click', async () => {
      const rr = await api(`/api/admin/reports/${encodeURIComponent(rep.id)}/resolve`, 'POST');
      if (rr.ok) { toast('已标记处理'); loadReports(reportPage); } else toast(rr.message || '操作失败', true);
    });
    const delPost = row.querySelector('[data-delpost]');
    if (delPost) delPost.addEventListener('click', async () => {
      if (!confirm('确定删除被举报的帖子吗？删除后不可恢复。')) return;
      const dr = await api(`/api/admin/posts/${encodeURIComponent(rep.postId)}`, 'DELETE');
      if (dr.ok) { toast('已删除帖子'); loadReports(reportPage); } else toast(dr.message || '删除失败', true);
    });
    row.querySelector('[data-del]').addEventListener('click', async () => {
      if (!confirm('确定删除这条举报记录吗？')) return;
      const dr = await api(`/api/admin/reports/${encodeURIComponent(rep.id)}`, 'DELETE');
      if (dr.ok) { toast('已删除'); loadReports(reportPage); } else toast(dr.message || '删除失败', true);
    });
    return row;
  }

  // ---------- 实名投稿 ----------
  const REAL_MAX_IMAGE_BYTES = 2 * 1024 * 1024;
  const REAL_MAX_IMAGE_SIDE = 1600;
  let realImage = '';

  function dataUrlBytes(dataUrl) {
    const idx = dataUrl.indexOf(',');
    const b64 = idx >= 0 ? dataUrl.slice(idx + 1) : '';
    return Math.floor(b64.length * 3 / 4);
  }

  // 小于 2MB 直接使用原图（保留 GIF 动画）；超出则等比缩放到 1600px 并转 JPEG 压缩
  function prepareRealImage(file) {
    return new Promise((resolve, reject) => {
      const reader = new FileReader();
      reader.onerror = () => reject(new Error('读取图片失败'));
      reader.onload = () => {
        const src = String(reader.result || '');
        if (dataUrlBytes(src) <= REAL_MAX_IMAGE_BYTES) { resolve(src); return; }
        const img = new Image();
        img.onerror = () => reject(new Error('图片解析失败'));
        img.onload = () => {
          let { width, height } = img;
          const scale = Math.min(1, REAL_MAX_IMAGE_SIDE / Math.max(width, height));
          width = Math.max(1, Math.round(width * scale));
          height = Math.max(1, Math.round(height * scale));
          const canvas = document.createElement('canvas');
          canvas.width = width;
          canvas.height = height;
          const ctx = canvas.getContext('2d');
          ctx.fillStyle = '#fff';
          ctx.fillRect(0, 0, width, height);
          ctx.drawImage(img, 0, 0, width, height);
          let quality = 0.85;
          let out = canvas.toDataURL('image/jpeg', quality);
          while (dataUrlBytes(out) > REAL_MAX_IMAGE_BYTES && quality > 0.4) {
            quality -= 0.1;
            out = canvas.toDataURL('image/jpeg', quality);
          }
          if (dataUrlBytes(out) > REAL_MAX_IMAGE_BYTES) reject(new Error('图片过大，请换一张更小的图片'));
          else resolve(out);
        };
        img.src = src;
      };
      reader.readAsDataURL(file);
    });
  }

  function clearRealImage() {
    realImage = '';
    $('realImageInput').value = '';
    $('realImagePreviewImg').removeAttribute('src');
    $('realImagePreview').hidden = true;
  }

  $('realContent').addEventListener('input', () => {
    $('realCounter').textContent = `${$('realContent').value.length} / 500`;
  });
  $('realPickImage').addEventListener('click', () => $('realImageInput').click());
  $('realImageInput').addEventListener('change', async (e) => {
    const file = e.target.files && e.target.files[0];
    if (!file) return;
    if (!/^image\/(png|jpeg|gif|webp)$/.test(file.type)) {
      $('realHint').textContent = '仅支持 PNG/JPEG/GIF/WebP 图片';
      e.target.value = '';
      return;
    }
    $('realPickImage').disabled = true;
    $('realHint').textContent = '正在处理图片……';
    try {
      realImage = await prepareRealImage(file);
      $('realImagePreviewImg').src = realImage;
      $('realImagePreview').hidden = false;
      $('realHint').textContent = '';
    } catch (err) {
      realImage = '';
      $('realHint').textContent = err.message || '图片处理失败';
      e.target.value = '';
    } finally {
      $('realPickImage').disabled = false;
    }
  });
  $('realImageRemove').addEventListener('click', () => {
    clearRealImage();
    $('realHint').textContent = '';
  });
  $('realForm').addEventListener('submit', async (e) => {
    e.preventDefault();
    const c = $('realContent').value.trim();
    if (!c && !realImage) return $('realHint').textContent = '请填写内容或添加图片';
    $('realHint').textContent = '';
    $('realSubmit').disabled = true;
    const r = await api('/api/admin/post', 'POST', {
      content: c, image: realImage || undefined,
      section: $('realSection').value || undefined
    });
    $('realSubmit').disabled = false;
    if (r.ok) {
      toast('实名投稿成功');
      $('realContent').value = '';
      $('realCounter').textContent = '0 / 500';
      clearRealImage();
    } else {
      $('realHint').textContent = r.message || '投稿失败';
    }
  });

  // ---------- 我的账号：头像 + 改密码 ----------
  function initProfile() {
    renderMyAvatar();
    $('myIdentity').innerHTML = (me.isSuper ? '超级管理员 · ' : '管理员 · ') + esc(me.username);
  }

  function readAsDataURL(file) {
    return new Promise((resolve, reject) => {
      const fr = new FileReader();
      fr.onload = () => resolve(fr.result);
      fr.onerror = reject;
      fr.readAsDataURL(file);
    });
  }

  $('chooseAvatar').addEventListener('click', () => $('avatarFile').click());
  $('avatarFile').addEventListener('change', async (e) => {
    const file = e.target.files[0];
    if (!file) return;
    if (!/^image\/(png|jpe?g|gif|webp)$/.test(file.type)) return toast('仅支持 PNG/JPEG/GIF/WebP 图片', true);
    if (file.size > 2 * 1024 * 1024) return toast('图片过大（限 2MB）', true);
    const dataUrl = await readAsDataURL(file);
    $('chooseAvatar').textContent = '上传中…';
    const r = await api('/api/admin/avatar', 'POST', { dataUrl });
    $('chooseAvatar').textContent = '更换头像';
    if (r.ok) {
      me.avatar = r.avatar;
      renderTopAvatar();
      renderMyAvatar();
      toast('头像已更新');
    } else {
      toast(r.message || '上传失败', true);
    }
    e.target.value = '';
  });

  $('passForm').addEventListener('submit', async (e) => {
    e.preventDefault();
    const oldP = $('oldPass').value;
    const newP = $('newPass').value;
    if (!oldP) return $('passHint').textContent = '请输入当前密码';
    if (newP.length < 6) return $('passHint').textContent = '新密码至少 6 位';
    $('passHint').textContent = '';
    const r = await api('/api/admin/password', 'POST', { oldPassword: oldP, newPassword: newP });
    if (r.ok) {
      toast('密码已更新');
      $('oldPass').value = '';
      $('newPass').value = '';
    } else {
      $('passHint').textContent = r.message || '修改失败';
    }
  });

  // ---------- 账号管理（超管） ----------
  async function loadUsers() {
    const listEl = $('userList');
    listEl.innerHTML = '<p class="empty">加载中……</p>';
    const r = await api('/api/admin/users', 'GET');
    if (!r.ok) return;
    if (!r.users.length) {
      listEl.innerHTML = '<p class="empty">暂无管理员</p>';
      return;
    }
    listEl.innerHTML = '';
    r.users.forEach(u => {
      const div = document.createElement('div');
      div.className = 'admin-row inline-row';
      const avatarHtml = u.avatar
        ? `<img class="avatar" src="${esc(u.avatar)}" alt="">`
        : `<span class="avatar colored ${u.role === 'super' ? 'super' : ''}">${u.role === 'super' ? '超' : '管'}</span>`;
      const canDel = u.role !== 'super' && u.username !== me.username;
      div.innerHTML = `
        <div style="display:flex;align-items:center;gap:10px">
          ${avatarHtml}
          <span>${esc(u.username)}</span>
          <span class="badge ${u.role === 'super' ? 'badge-super' : 'badge-admin'}">${u.role === 'super' ? '超管' : '管'}</span>
        </div>
        ${canDel ? `<button class="btn btn-sm btn-danger" data-del="${escAttr(u.username)}">删除</button>` : ''}
      `;
      if (canDel) {
        div.querySelector('[data-del]').addEventListener('click', async () => {
          if (!confirm(`确定删除管理员 ${u.username} 吗？`)) return;
          const dr = await api(`/api/admin/users/${encodeURIComponent(u.username)}`, 'DELETE');
          if (dr.ok) { toast('已删除'); loadUsers(); } else toast(dr.message || '删除失败', true);
        });
      }
      listEl.appendChild(div);
    });
  }

  $('addUserForm').addEventListener('submit', async (e) => {
    e.preventDefault();
    const un = $('newUsername').value.trim();
    const pw = $('newUserPass').value;
    if (!un) return toast('请输入用户名', true);
    if (pw.length < 6) return toast('密码至少 6 位', true);
    const r = await api('/api/admin/users', 'POST', { username: un, password: pw });
    if (r.ok) {
      toast(`已添加管理员 ${un}`);
      $('newUsername').value = '';
      $('newUserPass').value = '';
      loadUsers();
    } else {
      toast(r.message || '添加失败', true);
    }
  });

  (async function init() {
    if (!(await checkAuth())) return;
    loadPosts(1);
  })();
})();