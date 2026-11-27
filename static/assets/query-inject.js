/* 数据查询入口注入（不改 bundle）
 * 在 SPA 侧栏 aside.sidebar nav 末尾追加「🔎 数据查询」直达链接。
 * React 重渲染可能清掉注入节点 → MutationObserver 幂等重挂。
 * 失败也不影响使用：直接访问 /query.html 即可。
 */
(function () {
  var HREF = "/query.html";
  function ensure() {
    var nav = document.querySelector("aside.sidebar nav");
    if (!nav) return;
    if (nav.querySelector('a[href="' + HREF + '"]')) return;
    var a = document.createElement("a");
    a.href = HREF;
    a.textContent = "🔎 数据查询";
    a.setAttribute("data-injected", "query-entry");
    // 与 SPA 自身导航项视觉对齐（无内联样式时由 .sidebar nav a 兜底）
    nav.appendChild(a);
  }
  ensure();
  try {
    new MutationObserver(function () { ensure(); }).observe(document.body, {
      childList: true,
      subtree: true
    });
  } catch (e) {
    /* 老浏览器无 MutationObserver：只注入一次 */
  }
  window.addEventListener("load", ensure);
})();
