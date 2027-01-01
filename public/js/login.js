'use strict';

(function () {
  // 用 IIFE 隔离作用域：altcha.min.js 会在全局声明 $，不能与之冲突
  const $ = id => document.getElementById(id);
  const form = $('loginForm');
  const errorEl = $('loginError');
  const btn = $('loginBtn');
  const altchaWidget = form.querySelector('altcha-widget');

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

  form.addEventListener('submit', async (e) => {
    e.preventDefault();
    errorEl.textContent = '';
    const username = $('loginUser').value.trim();
    const password = $('loginPass').value;
    if (!username || !password) {
      errorEl.textContent = '请输入账号和密码';
      return;
    }
    const altcha = altchaPayload();
    if (!altcha) {
      errorEl.textContent = '请先完成人机验证';
      if (altchaWidget && altchaWidget.verify) altchaWidget.verify();
      return;
    }
    btn.disabled = true;
    btn.textContent = '登录中…';
    try {
      const res = await fetch('/api/admin/login', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ username, password, altcha })
      });
      const data = await res.json();
      if (data.ok) {
        location.href = '/admin.html';
        return;
      }
      errorEl.textContent = data.message || '登录失败';
      if ((data.message || '').includes('人机验证')) resetAltcha();
    } catch (err) {
      errorEl.textContent = '网络错误，请重试';
    }
    btn.disabled = false;
    btn.textContent = '登 录';
  });
})();
