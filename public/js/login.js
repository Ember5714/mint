'use strict';
const $ = id => document.getElementById(id);
const form = $('loginForm');
const errorEl = $('loginError');
const btn = $('loginBtn');

form.addEventListener('submit', async (e) => {
  e.preventDefault();
  errorEl.textContent = '';
  const username = $('loginUser').value.trim();
  const password = $('loginPass').value;
  if (!username || !password) {
    errorEl.textContent = '请输入账号和密码';
    return;
  }
  btn.disabled = true;
  btn.textContent = '登录中…';
  try {
    const res = await fetch('/api/admin/login', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ username, password })
    });
    const data = await res.json();
    if (data.ok) {
      location.href = '/admin.html';
      return;
    }
    errorEl.textContent = data.message || '登录失败';
  } catch (err) {
    errorEl.textContent = '网络错误，请重试';
  }
  btn.disabled = false;
  btn.textContent = '登 录';
});