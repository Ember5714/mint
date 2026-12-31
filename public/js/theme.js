'use strict';
(function () {
  const KEY = 'cw-theme';
  const root = document.documentElement;

  function stored() {
    try { return localStorage.getItem(KEY); } catch (e) { return null; }
  }

  function current() {
    return root.getAttribute('data-theme') === 'dark' ? 'dark' : 'light';
  }

  function apply(theme) {
    const dark = theme === 'dark';
    root.setAttribute('data-theme', dark ? 'dark' : 'light');
    document.querySelectorAll('.theme-toggle').forEach(btn => {
      btn.setAttribute('aria-checked', dark ? 'true' : 'false');
      const label = dark ? '切换到浅色模式' : '切换到深色模式';
      btn.title = label;
      btn.setAttribute('aria-label', label);
    });
  }

  // 首屏渲染前就设置主题，避免闪屏：优先用户选择，否则跟随系统
  const mq = window.matchMedia ? window.matchMedia('(prefers-color-scheme: dark)') : null;
  apply(stored() || (mq && mq.matches ? 'dark' : 'light'));

  function bind() {
    document.querySelectorAll('.theme-toggle').forEach(btn => {
      btn.addEventListener('click', () => {
        const next = current() === 'dark' ? 'light' : 'dark';
        try { localStorage.setItem(KEY, next); } catch (e) { /* 隐私模式忽略 */ }
        apply(next);
      });
    });
    apply(current());
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', bind);
  } else {
    bind();
  }

  if (mq && mq.addEventListener) {
    mq.addEventListener('change', e => {
      if (!stored()) apply(e.matches ? 'dark' : 'light');
    });
  }
})();
