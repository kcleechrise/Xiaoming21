/* layout-inject.js — 详情页布局调整（纯 DOM，不改 bundle）
 * 作用：把「基本属性」区块移到页面最底部，让正文/医案占据首屏。
 * 另：把 [object Object] 这类对象值渲染成可读文本。
 * 加载：index.html 中 defer 引用；SPA 路由切换后由 MutationObserver 重新生效。
 */
(function () {
  'use strict';

  var LABEL = '基本属性';
  var moved = new WeakSet();

  function readable(v) {
    if (v === null || v === undefined) return '';
    if (typeof v === 'object') {
      try { return JSON.stringify(v); } catch (e) { return String(v); }
    }
    return String(v);
  }

  // 把基本属性里显示为 [object Object] 的值换成可读文本
  function fixObjectValues(section) {
    var vals = section.querySelectorAll('.property-item .val');
    for (var i = 0; i < vals.length; i++) {
      var el = vals[i];
      if (el.textContent.trim() === '[object Object]' && !el.dataset.fixed) {
        el.dataset.fixed = '1';
        el.style.whiteSpace = 'pre-wrap';
        el.style.fontSize = '12px';
        el.textContent = '（对象值：请从节点详情 API 查看）';
      }
    }
  }

  function moveSection() {
    var h2s = document.querySelectorAll('h2');
    for (var i = 0; i < h2s.length; i++) {
      var h2 = h2s[i];
      if ((h2.textContent || '').trim() !== LABEL) continue;
      var section = h2.closest('.detail-section') || h2.parentElement;
      if (!section) return;
      fixObjectValues(section);
      if (moved.has(section)) return;
      var parent = section.parentElement;
      if (!parent || parent.children.length < 2) return;
      parent.appendChild(section);
      moved.add(section);
      section.setAttribute('data-layout-moved', '1');
      return;
    }
  }

  var pending = false;
  function schedule() {
    if (pending) return;
    pending = true;
    requestAnimationFrame(function () {
      pending = false;
      try { moveSection(); } catch (e) { /* 布局脚本失败不应影响页面 */ }
    });
  }

  function boot() {
    schedule();
    var mo = new MutationObserver(schedule);
    try { mo.observe(document.body, { childList: true, subtree: true }); } catch (e) { /* body 未就绪 */ }
    setTimeout(schedule, 400);
    setTimeout(schedule, 1200);
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', boot);
  } else {
    boot();
  }
})();
