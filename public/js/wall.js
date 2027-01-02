'use strict';

(function () {
  // 所有用户输入均以 textContent 方式注入，杜绝 XSS
  const el = id => document.getElementById(id);
  const form = el('postForm');
  const contentInput = el('postContent');
  const counter = el('counter');
  const submitBtn = el('submitBtn');
  const hint = el('postHint');
  const list = el('postList');
  const countEl = el('postsCount');
  const pagination = el('pagination');
  const searchForm = el('searchForm');
  const searchInput = el('searchInput');
  const clearSearch = el('clearSearch');
  const pickImageBtn = el('pickImageBtn');
  const imageInput = el('postImageInput');
  const imagePreview = el('imagePreview');
  const imagePreviewImg = el('imagePreviewImg');
  const imageRemoveBtn = el('imageRemoveBtn');
  const altchaWidget = form.querySelector('altcha-widget');
  const sectionTabs = el('sectionTabs');

  // ---------- ALTCHA 人机验证 ----------
  function altchaPayload() {
    const input = form.querySelector('input[name="altcha"]');
    return input ? input.value : '';
  }

  function resetAltcha() {
    if (!altchaWidget) return;
    try {
      altchaWidget.reset();
      if (altchaWidget.verify) altchaWidget.verify();
    } catch (e) { /* 忽略重置异常 */ }
  }

  let currentPage = 1;
  let currentQuery = '';
  let currentSection = '';
  let allSections = [];
  const pageSize = 5;

  // ---------- 分区 ----------
  // 分区条位于投稿框上方：既用于筛选当前浏览的分区，也决定新投稿归属（选「全部」= 不分区）
  function renderSectionTabs() {
    sectionTabs.innerHTML = '';
    if (!allSections.length) return;
    const mk = (label, value) => {
      const b = document.createElement('button');
      b.type = 'button';
      b.className = 'section-btn' + (currentSection === value ? ' active' : '');
      b.textContent = label;
      b.addEventListener('click', () => {
        currentSection = value;
        renderSectionTabs();
        loadPosts(1);
      });
      sectionTabs.appendChild(b);
    };
    mk('全部', '');
    allSections.forEach(s => mk(s, s));
  }

  async function loadSections() {
    try {
      const res = await fetch('/api/sections');
      const data = await res.json();
      if (!data.ok) return;
      allSections = data.sections || [];
      if (currentSection && !allSections.includes(currentSection)) currentSection = '';
      renderSectionTabs();
    } catch (e) { /* 分区加载失败不影响正常浏览与投稿 */ }
  }

  contentInput.addEventListener('input', () => {
    counter.textContent = `${contentInput.value.length} / 500`;
  });

  // ---------- 投稿配图 ----------
  const MAX_IMAGE_BYTES = 2 * 1024 * 1024;
  const MAX_IMAGE_SIDE = 1600;
  let pendingImage = '';

  function dataUrlBytes(dataUrl) {
    const idx = dataUrl.indexOf(',');
    const b64 = idx >= 0 ? dataUrl.slice(idx + 1) : '';
    return Math.floor(b64.length * 3 / 4);
  }

  // 小于 2MB 直接使用原图（保留 GIF 动画）；超出则等比缩放到 1600px 并转 JPEG 压缩
  function prepareImage(file) {
    return new Promise((resolve, reject) => {
      const reader = new FileReader();
      reader.onerror = () => reject(new Error('读取图片失败'));
      reader.onload = () => {
        const src = String(reader.result || '');
        if (dataUrlBytes(src) <= MAX_IMAGE_BYTES) { resolve(src); return; }
        const img = new Image();
        img.onerror = () => reject(new Error('图片解析失败'));
        img.onload = () => {
          let { width, height } = img;
          const scale = Math.min(1, MAX_IMAGE_SIDE / Math.max(width, height));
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
          while (dataUrlBytes(out) > MAX_IMAGE_BYTES && quality > 0.4) {
            quality -= 0.1;
            out = canvas.toDataURL('image/jpeg', quality);
          }
          if (dataUrlBytes(out) > MAX_IMAGE_BYTES) reject(new Error('图片过大，请换一张更小的图片'));
          else resolve(out);
        };
        img.src = src;
      };
      reader.readAsDataURL(file);
    });
  }

  function clearImage() {
    pendingImage = '';
    imageInput.value = '';
    imagePreviewImg.removeAttribute('src');
    imagePreview.hidden = true;
  }

  pickImageBtn.addEventListener('click', () => imageInput.click());

  imageInput.addEventListener('change', async () => {
    const file = imageInput.files && imageInput.files[0];
    if (!file) return;
    hint.classList.remove('ok');
    if (!/^image\/(png|jpeg|gif|webp)$/.test(file.type)) {
      hint.textContent = '仅支持 PNG/JPEG/GIF/WebP 图片';
      imageInput.value = '';
      return;
    }
    pickImageBtn.disabled = true;
    hint.textContent = '正在处理图片……';
    try {
      pendingImage = await prepareImage(file);
      imagePreviewImg.src = pendingImage;
      imagePreview.hidden = false;
      hint.textContent = '';
    } catch (err) {
      pendingImage = '';
      hint.textContent = err.message || '图片处理失败';
      imageInput.value = '';
    } finally {
      pickImageBtn.disabled = false;
    }
  });

  imageRemoveBtn.addEventListener('click', () => {
    clearImage();
    hint.textContent = '';
  });

  function escapeHtml(s) {
    const d = document.createElement('div');
    d.textContent = s == null ? '' : String(s);
    return d.innerHTML;
  }

  // 内容里出现 "67" 时，让这两个数字来回上下摆动（在已转义的 HTML 上替换，安全）
  function animate67(escaped) {
    return escaped.replace(/67/g,
      '<span class="num-67"><span class="d6">6</span><span class="d7">7</span></span>');
  }

  // ---------- mj 抖音彩蛋特效 ----------
  const MJ_RE = /mj/i;

  // 内容里的 mj（不区分大小写）高亮为发光渐变文字（在已转义的 HTML 上替换，安全）
  function highlightMJ(escaped) {
    return escaped.replace(/mj/gi, m => `<span class="mj-text">${m}</span>`);
  }

  let mjEffectPlaying = false;
  let mjAnimIndex = 0;
  // 抖音原版「蜘蛛侠 MJ」彩蛋素材：两段动画（透明 WebP）+ 对应原版音效（m4a）交替播放
  const MJ_ANIM_SOURCES = ['/img/mj-spider-1.webp', '/img/mj-spider-2.webp'];
  const MJ_AUDIO_SOURCES = ['/audio/mj-drop.m4a', '/audio/mj-swing.m4a'];
  MJ_ANIM_SOURCES.forEach(src => { const img = new Image(); img.src = src; });

  // 触发一次原版彩蛋动画与音效：吊丝出场 / 荡秋千送爱心，各约 3 秒，同一时间只播一个
  function playMJEffect() {
    if (mjEffectPlaying) return;
    mjEffectPlaying = true;
    const idx = mjAnimIndex % MJ_ANIM_SOURCES.length;
    mjAnimIndex += 1;
    const overlay = document.createElement('div');
    overlay.className = 'mj-effect';
    overlay.setAttribute('aria-hidden', 'true');
    const anim = document.createElement('img');
    anim.className = 'mj-anim';
    anim.alt = '';
    anim.src = MJ_ANIM_SOURCES[idx];
    overlay.appendChild(anim);
    document.body.appendChild(overlay);
    // 同步播放对应的原版音效；被浏览器自动播放策略拦截时静默忽略
    const audio = new Audio(MJ_AUDIO_SOURCES[idx]);
    audio.play().catch(() => {});
    setTimeout(() => {
      overlay.remove();
      try { audio.pause(); } catch (e) { /* 忽略 */ }
      mjEffectPlaying = false;
    }, 3000);
  }

  function timeAgo(ts) {
    const diff = Date.now() - ts;
    const m = Math.floor(diff / 60000);
    if (m < 1) return '刚刚';
    if (m < 60) return `${m} 分钟前`;
    const h = Math.floor(m / 60);
    if (h < 24) return `${h} 小时前`;
    const day = Math.floor(h / 24);
    if (day < 30) return `${day} 天前`;
    return new Date(ts).toLocaleDateString('zh-CN');
  }

  // 超过 3 行时收起并显示「展开全文」按钮；未超过 3 行保持原样
  function finalizeClamp(el) {
    if (!el || !el.textContent.trim()) return;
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

  function renderPost(p) {
    const card = document.createElement('article');
    card.className = 'post card' + (p.pinned ? ' pinned' : '');
    const pin = p.pinned ? '<span class="badge badge-pin">顶</span>' : '';
    const shortIdHtml = p.shortId
      ? `<span class="post-shortid" title="留言编号（可搜索）">#${escapeHtml(p.shortId)}</span>`
      : '';
    const sectionHtml = p.section
      ? `<span class="badge badge-section">${escapeHtml(p.section)}</span>`
      : '';
    let head;
    if (p.author && p.author.username) {
      const isSuper = p.author.role === 'super';
      const badge = `<span class="badge ${isSuper ? 'badge-super' : 'badge-admin'}">${isSuper ? '超管' : '管'}</span>`;
      const avatar = p.author.avatar
        ? `<img class="post-avatar post-avatar-img" src="${escapeHtml(p.author.avatar)}" alt="">`
        : `<span class="post-avatar ${isSuper ? 'post-avatar-super' : 'post-avatar-admin'}">${isSuper ? '超' : '管'}</span>`;
      head = `
        <div class="post-head">
          ${avatar}
          <span class="post-author">${escapeHtml(p.author.username)}${badge}</span>
          ${shortIdHtml}
          ${sectionHtml}
          <span class="post-time">${timeAgo(p.createdAt)}</span>
          ${pin}
        </div>`;
    } else {
      head = `
        <div class="post-head">
          <span class="post-avatar">匿</span>
          ${shortIdHtml}
          ${sectionHtml}
          <span class="post-time">${timeAgo(p.createdAt)}</span>
          ${pin}
        </div>`;
    }

    const safe = animate67(highlightMJ(escapeHtml(p.content)));
    const imageHtml = p.image
      ? `<div class="post-image-wrap"><img class="post-image" src="${escapeHtml(p.image)}" alt="投稿图片" loading="lazy"></div>`
      : '';
    card.innerHTML = `${head}<p class="post-content clamp-text">${safe}</p>${imageHtml}`;
    const postImg = card.querySelector('.post-image');
    if (postImg) postImg.addEventListener('click', () => window.open(postImg.src, '_blank', 'noopener'));

    // 工具栏：评论 / 举报
    const toolbar = document.createElement('div');
    toolbar.className = 'post-toolbar';
    const commentBtn = document.createElement('button');
    commentBtn.type = 'button';
    commentBtn.className = 'post-action';
    commentBtn.textContent = `评论 ${p.commentCount || 0}`;
    const reportBtn = document.createElement('button');
    reportBtn.type = 'button';
    reportBtn.className = 'post-action post-action-report';
    reportBtn.textContent = '举报';
    toolbar.appendChild(commentBtn);
    toolbar.appendChild(reportBtn);
    card.appendChild(toolbar);

    const commentsBox = document.createElement('div');
    commentsBox.className = 'comments-box';
    commentsBox.style.display = 'none';
    card.appendChild(commentsBox);

    commentBtn.addEventListener('click', () => toggleComments(p.id, commentBtn, commentsBox));
    reportBtn.addEventListener('click', () => openReport(p.id));

    return card;
  }

  async function toggleComments(postId, commentBtn, box) {
    if (box.style.display === 'none') {
      box.style.display = '';
      await renderComments(postId, commentBtn, box);
    } else {
      box.style.display = 'none';
    }
  }

  async function renderComments(postId, commentBtn, box) {
    box.innerHTML = '<p class="comment-empty">加载中…</p>';
    try {
      const res = await fetch(`/api/posts/${postId}/comments`);
      const data = await res.json();
      if (!data.ok) throw new Error(data.message || '加载失败');
      box.innerHTML = '';
      const list = document.createElement('div');
      list.className = 'comment-list';
      if (!data.comments.length) {
        list.innerHTML = '<p class="comment-empty">还没有评论，来抢沙发～</p>';
      } else {
        data.comments.forEach(c => {
          const item = document.createElement('div');
          item.className = 'comment';
          const content = document.createElement('p');
          content.className = 'comment-content';
          content.innerHTML = highlightMJ(escapeHtml(c.content));
          const time = document.createElement('span');
          time.className = 'comment-time';
          time.textContent = timeAgo(c.createdAt);
          item.appendChild(content);
          item.appendChild(time);
          list.appendChild(item);
        });
      }
      box.appendChild(list);

      const form = document.createElement('form');
      form.className = 'comment-form';
      const input = document.createElement('input');
      input.type = 'text';
      input.maxLength = 500;
      input.placeholder = '写下你的评论…';
      const send = document.createElement('button');
      send.type = 'submit';
      send.className = 'btn btn-sm btn-primary';
      send.textContent = '发送';
      form.appendChild(input);
      form.appendChild(send);
      const commentWidget = document.createElement('altcha-widget');
      commentWidget.setAttribute('challenge', '/api/altcha/challenge');
      commentWidget.setAttribute('name', 'altcha');
      commentWidget.setAttribute('language', 'zh-cn');
      commentWidget.setAttribute('auto', 'onload');
      form.appendChild(commentWidget);
      const hint = document.createElement('span');
      hint.className = 'comment-hint';
      box.appendChild(form);
      box.appendChild(hint);

      let cooldown = null;
      form.addEventListener('submit', async (e) => {
        e.preventDefault();
        const content = input.value.trim();
        if (!content) { hint.textContent = '评论不能为空'; return; }
        const altchaInput = form.querySelector('input[name="altcha"]');
        const altcha = altchaInput ? altchaInput.value : '';
        if (!altcha) {
          hint.textContent = '请先完成人机验证';
          if (commentWidget.verify) commentWidget.verify();
          return;
        }
        send.disabled = true;
        try {
          const r = await fetch(`/api/posts/${postId}/comments`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ content, altcha })
          });
          const d = await r.json();
          if (!d.ok) {
            hint.textContent = d.message || '评论失败';
            if ((d.message || '').includes('人机验证')) {
              try {
                commentWidget.reset();
                if (commentWidget.verify) commentWidget.verify();
              } catch (resetErr) { /* 忽略重置异常 */ }
            }
            if (d.retryAfterMs) {
              if (cooldown) clearTimeout(cooldown);
              cooldown = setTimeout(() => {
                send.disabled = false;
                hint.textContent = '';
              }, d.retryAfterMs);
            } else {
              send.disabled = false;
            }
            return;
          }
          input.value = '';
          hint.textContent = '';
          send.disabled = false;
          // 仅在自己发出含 mj 的评论时播放特效，浏览他人内容不触发
          if (MJ_RE.test(content)) playMJEffect();
          await renderComments(postId, commentBtn, box);
          commentBtn.textContent = `评论 ${data.comments.length + 1}`;
        } catch (err) {
          hint.textContent = '网络错误，请重试';
          send.disabled = false;
        }
      });
    } catch (e) {
      box.innerHTML = `<p class="comment-empty">加载失败：${escapeHtml(e.message)}</p>`;
    }
  }

  // ---------- 举报 ----------
  const reportMask = el('reportMask');
  const reportReason = el('reportReason');
  const reportHint = el('reportHint');
  const reportSubmit = el('reportSubmit');
  let reportTargetId = null;

  function openReport(postId) {
    reportTargetId = postId;
    reportReason.value = '';
    reportHint.textContent = '';
    reportSubmit.disabled = false;
    reportMask.style.display = '';
  }

  el('reportCancel').addEventListener('click', () => {
    reportMask.style.display = 'none';
    reportTargetId = null;
  });
  reportMask.addEventListener('click', (e) => {
    if (e.target === reportMask) {
      reportMask.style.display = 'none';
      reportTargetId = null;
    }
  });
  reportSubmit.addEventListener('click', async () => {
    if (!reportTargetId) return;
    reportSubmit.disabled = true;
    try {
      const res = await fetch(`/api/posts/${reportTargetId}/report`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ reason: reportReason.value.trim() })
      });
      const data = await res.json();
      if (data.ok) {
        reportHint.textContent = '举报成功，管理员会尽快处理';
        reportHint.classList.add('ok');
        setTimeout(() => {
          reportMask.style.display = 'none';
          reportTargetId = null;
          reportHint.textContent = '';
          reportHint.classList.remove('ok');
        }, 1500);
      } else {
        reportHint.textContent = data.message || '举报失败';
        reportSubmit.disabled = false;
      }
    } catch (err) {
      reportHint.textContent = '网络错误，请重试';
      reportSubmit.disabled = false;
    }
  });

  async function loadPosts(page) {
    currentPage = page;
    list.innerHTML = '';
    try {
      const qs = new URLSearchParams({ page: String(page), pageSize: String(pageSize) });
      if (currentQuery) qs.set('q', currentQuery);
      if (currentSection) qs.set('section', currentSection);
      const res = await fetch(`/api/posts?${qs.toString()}`);
      const data = await res.json();
      if (!data.ok) throw new Error(data.message || '加载失败');
      countEl.textContent = `共 ${data.total} 条`;
      if (!data.rows.length) {
        list.innerHTML = currentQuery
          ? '<p class="empty">没有找到该编号的留言，请检查后重试。</p>'
          : currentSection
            ? '<p class="empty">该分区还没有留言，快来写下第一条吧～</p>'
            : '<p class="empty">这里还空空的，快来写下第一条留言吧～</p>';
        pagination.innerHTML = '';
        return;
      }
      const frag = document.createDocumentFragment();
      data.rows.forEach(p => frag.appendChild(renderPost(p)));
      list.appendChild(frag);
      // 卡片挂载到文档后才能测量真实行数，超过 3 行的正文在此处收起
      list.querySelectorAll('.post-content').forEach(finalizeClamp);
      renderPagination(data);
    } catch (e) {
      list.innerHTML = `<p class="empty">加载失败：${escapeHtml(e.message)}</p>`;
    }
  }

  function renderPagination(data) {
    pagination.innerHTML = '';
    if (data.totalPages <= 1) return;
    const prevBtn = document.createElement('button');
    prevBtn.className = 'page-btn' + (currentPage <= 1 ? ' disabled' : '');
    prevBtn.textContent = '上一页';
    prevBtn.disabled = currentPage <= 1;
    prevBtn.addEventListener('click', () => loadPosts(currentPage - 1));
    pagination.appendChild(prevBtn);

    const span = document.createElement('span');
    span.className = 'page-info';
    span.textContent = `${currentPage} / ${data.totalPages}`;
    pagination.appendChild(span);

    const nextBtn = document.createElement('button');
    nextBtn.className = 'page-btn' + (currentPage >= data.totalPages ? ' disabled' : '');
    nextBtn.textContent = '下一页';
    nextBtn.disabled = currentPage >= data.totalPages;
    nextBtn.addEventListener('click', () => loadPosts(currentPage + 1));
    pagination.appendChild(nextBtn);
  }

  // ---------- 按留言编号搜索 ----------
  searchForm.addEventListener('submit', (e) => {
    e.preventDefault();
    currentQuery = searchInput.value.trim().toUpperCase();
    clearSearch.style.display = currentQuery ? '' : 'none';
    loadPosts(1);
  });

  clearSearch.addEventListener('click', () => {
    searchInput.value = '';
    currentQuery = '';
    clearSearch.style.display = 'none';
    loadPosts(1);
  });

  // ---------- 用户协议（每次投稿前都必须完整阅读） ----------
  const agreeMask = el('agreeMask');
  const agreeBody = el('agreeBody');
  const agreeBtn = el('agreeBtn');
  let agreedForSubmit = false;
  let pendingSubmit = false;

  function armAgreeButton() {
    agreeBtn.disabled = false;
    agreeBtn.textContent = '我已阅读并同意';
  }

  function openAgree(pending) {
    pendingSubmit = !!pending;
    agreeMask.style.display = '';
    agreeBtn.disabled = true;
    agreeBtn.textContent = '请阅读至底部';
    agreeBody.scrollTop = 0;
    // 内容未溢出时（大屏）直接允许同意，避免无法激活
    requestAnimationFrame(() => {
      if (agreeBody.scrollHeight <= agreeBody.clientHeight + 4) armAgreeButton();
    });
  }

  function closeAgree() {
    agreeMask.style.display = 'none';
  }

  el('openAgree').addEventListener('click', (e) => {
    e.preventDefault();
    openAgree(false);
  });

  agreeBody.addEventListener('scroll', () => {
    if (!agreeBtn.disabled) return;
    if (agreeBody.scrollTop + agreeBody.clientHeight >= agreeBody.scrollHeight - 12) {
      armAgreeButton();
    }
  });

  agreeBtn.addEventListener('click', () => {
    if (agreeBtn.disabled) return;
    // 只有从「投稿」触发的弹窗才视为投稿授权；单纯查看协议不授权
    const shouldSubmit = pendingSubmit;
    pendingSubmit = false;
    closeAgree();
    if (shouldSubmit) {
      agreedForSubmit = true;
      doSubmit();
    }
  });

  agreeMask.addEventListener('click', (e) => {
    if (e.target === agreeMask) {
      closeAgree();
      pendingSubmit = false;
    }
  });

  let cooldownTimer = null;
  function lockSubmit(retryAfterMs) {
    submitBtn.disabled = true;
    submitBtn.classList.add('loading');
    hint.textContent = '请稍候……';
    if (cooldownTimer) clearTimeout(cooldownTimer);
    cooldownTimer = setTimeout(() => {
      submitBtn.disabled = false;
      submitBtn.classList.remove('loading');
      hint.textContent = '';
    }, retryAfterMs || 1000);
  }

  async function doSubmit() {
    try {
      const content = contentInput.value.trim();
      if (!content && !pendingImage) {
        hint.textContent = '请填写内容或添加图片';
        return;
      }
      const altcha = altchaPayload();
      if (!altcha) {
        hint.classList.remove('ok');
        hint.textContent = '请先完成人机验证';
        if (altchaWidget && altchaWidget.verify) altchaWidget.verify();
        return;
      }
      submitBtn.disabled = true;
      const res = await fetch('/api/posts', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ content, agreed: true, image: pendingImage || undefined, altcha,
          section: currentSection || undefined })
      });
      const data = await res.json();
      if (!data.ok) {
        hint.classList.remove('ok');
        hint.textContent = data.message || '发布失败';
        if ((data.message || '').includes('人机验证')) resetAltcha();
        if (data.retryAfterMs) lockSubmit(data.retryAfterMs);
        else submitBtn.disabled = false;
        return;
      }
      hint.textContent = data.message || '发布成功';
      hint.classList.add('ok');
      contentInput.value = '';
      counter.textContent = '0 / 500';
      clearImage();
      resetAltcha();
      // 仅在自己发出含 mj 的投稿时播放特效，浏览他人内容不触发
      if (MJ_RE.test(content)) playMJEffect();
      if (currentQuery) {
        currentQuery = '';
        searchInput.value = '';
        clearSearch.style.display = 'none';
      }
      loadPosts(1);
      setTimeout(() => {
        hint.classList.remove('ok');
        hint.textContent = '';
        submitBtn.disabled = false;
      }, 2000);
    } catch (err) {
      hint.textContent = '网络错误，请重试';
      submitBtn.disabled = false;
    } finally {
      // 每次投稿结束都重置，下次投稿必须重新阅读协议
      agreedForSubmit = false;
    }
  }

  form.addEventListener('submit', (e) => {
    e.preventDefault();
    const content = contentInput.value.trim();
    if (!content && !pendingImage) {
      hint.textContent = '请填写内容或添加图片';
      return;
    }
    if (!agreedForSubmit) {
      openAgree(true);
      return;
    }
    doSubmit();
  });

  loadSections();
  loadPosts(1);
})();