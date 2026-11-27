/**
 * TCM KG 详情页编辑注入脚本 (editor-inject.js)
 * ------------------------------------------------------------
 * 在原 webui 详情页叠加两样能力，不改动原构建产物：
 *  1) 「✏️ 编辑内容」按钮 + 编辑面板（属性/类型/笔记/JSON，自动审计+回滚）
 *  2) 「📝 用户笔记」区块 —— 注入到所有非方剂详情页（方剂页内置已有）
 *     后端通用端点：GET/POST /api/nodes/{id}/user_notes
 */
(function () {
  'use strict';
  if (window.__kgEditorInjected) return;
  window.__kgEditorInjected = true;

  // ===== 配置 =====
  var STYLE_ID = 'kg-editor-inject-style';
  var MODAL_ID = 'kg-editor-modal';
  var BTN_CLS = 'kg-edit-btn';
  var NOTES_CLS = 'kg-notes-block';
  var DETAIL_TYPES = {
    formulas: 'FORMULA', herbs: 'HERB', symptoms: 'SYMPTOM',
    acupoints: 'ACUPOINT', diseases: 'DISEASE', syndromes: 'SYNDROME',
    flavors: 'FLAVOR', meridians: 'MERIDIAN', natures: 'NATURE',
    toxicity: 'TOXICITY', organs: 'ORGAN'
  };
  var COMMON_KEYS = ['name', 'text', 'nihai_notes', 'indications', 'effects',
    'source', 'category', 'confidence', 'description', 'usage', 'dosage',
    'shennong_original', 'usage_standard', 'channel_tropism'];

  // ===== 工具 =====
  function $(sel, root) { return (root || document).querySelector(sel); }
  function $$(sel, root) { return Array.prototype.slice.call((root || document).querySelectorAll(sel)); }
  function esc(s) {
    return String(s == null ? '' : s).replace(/&/g, '&amp;').replace(/</g, '&lt;')
      .replace(/>/g, '&gt;').replace(/"/g, '&quot;');
  }
  function parseDetail() {
    var p = location.pathname;
    var m2 = p.match(/^\/nodes\/([A-Z_]+)\/(\d+)/);
    if (m2) return { type: m2[1], id: m2[2] };
    var m = p.match(/^\/(formulas|herbs|symptoms|acupoints|diseases|syndromes|flavors|meridians|natures|toxicity|organs)\/(\d+)/);
    if (m) return { type: DETAIL_TYPES[m[1]] || m[1].toUpperCase(), id: m[2] };
    return null;
  }
  function api(path, opts) {
    opts = opts || {};
    opts.cache = opts.cache || 'no-store';
    return fetch(path, opts).then(function (r) {
      return r.json().then(function (j) {
        if (!r.ok || j.ok === false) throw new Error(j.detail || j.error || ('HTTP ' + r.status));
        return j;
      });
    });
  }

  // ===== 样式（暗色精致版） =====
  function injectStyle() {
    if ($('#' + STYLE_ID)) return;
    var css = [
      '#' + MODAL_ID + ' *{box-sizing:border-box;margin:0;padding:0}',
      '#' + MODAL_ID + '{position:fixed;inset:0;z-index:99999;display:none;align-items:center;justify-content:center;background:rgba(8,8,10,.68);backdrop-filter:blur(3px);font-family:-apple-system,BlinkMacSystemFont,"Segoe UI","Microsoft YaHei",sans-serif}',
      '#' + MODAL_ID + '.open{display:flex}',
      '#kg-editor-modal .kg-editor-box{width:min(900px,94vw);max-height:90vh;display:flex;flex-direction:column;background:linear-gradient(160deg,#232327 0%,#1a1a1e 45%,#151517 100%);color:#e6e6e6;border:1px solid #3a3a40;border-radius:14px;overflow:hidden;box-shadow:0 24px 80px rgba(0,0,0,.65),0 0 0 1px rgba(198,138,34,.12),inset 0 1px 0 rgba(255,255,255,.05);animation:kgPop .22s cubic-bezier(.2,.9,.3,1.2)}',
      '@keyframes kgPop{from{opacity:0;transform:translateY(14px) scale(.97)}to{opacity:1;transform:none}}',
      '#kg-editor-modal .kg-editor-head{display:flex;align-items:center;justify-content:space-between;padding:.85rem 1.2rem;background:linear-gradient(90deg,rgba(194,48,32,.28),rgba(20,20,24,.4) 60%,rgba(20,20,24,.4));border-bottom:1px solid #33333a}',
      '#kg-editor-modal .kg-editor-head h3{font-size:1.02rem;color:#e8b84b;font-weight:700;letter-spacing:.02em;text-shadow:0 1px 2px rgba(0,0,0,.4)}',
      '#kg-editor-modal .kg-editor-head .kg-close{cursor:pointer;background:none;border:none;color:#8a8a92;font-size:1.35rem;line-height:1;transition:color .12s,transform .12s}',
      '#kg-editor-modal .kg-editor-head .kg-close:hover{color:#fff;transform:rotate(90deg)}',
      '#kg-editor-modal .kg-editor-tabs{display:flex;gap:.25rem;padding:.5rem .9rem 0;background:rgba(20,20,24,.6);border-bottom:1px solid #2e2e34}',
      '#kg-editor-modal .kg-editor-tabs button{background:none;border:none;color:#8a8a92;padding:.5rem 1rem;cursor:pointer;font-size:.86rem;border-bottom:2px solid transparent;transition:color .12s,border-color .12s}',
      '#kg-editor-modal .kg-editor-tabs button:hover{color:#c9c9d0}',
      '#kg-editor-modal .kg-editor-tabs button.active{color:#e8b84b;border-bottom-color:#e8b84b}',
      '#kg-editor-modal .kg-editor-body{flex:1;overflow-y:auto;padding:1.1rem 1.3rem}',
      '#kg-editor-modal .kg-editor-body::-webkit-scrollbar{width:8px}',
      '#kg-editor-modal .kg-editor-body::-webkit-scrollbar-thumb{background:#3a3a40;border-radius:4px}',
      '#kg-editor-modal .kg-field{margin-bottom:.85rem}',
      '#kg-editor-modal label{display:block;font-size:.74rem;color:#9a9aa2;margin-bottom:.25rem;font-weight:600;letter-spacing:.01em}',
      '#kg-editor-modal input,#kg-editor-modal textarea,#kg-editor-modal select{width:100%;padding:.5rem .75rem;border:1px solid #3c3c44;border-radius:8px;font-size:.86rem;outline:none;background:#1e1e23;color:#e6e6e6;font-family:inherit;transition:border-color .15s,box-shadow .15s,background .15s}',
      '#kg-editor-modal input:focus,#kg-editor-modal textarea:focus,#kg-editor-modal select:focus{border-color:#c48a22;box-shadow:0 0 0 3px rgba(196,138,34,.15);background:#22222a}',
      '#kg-editor-modal textarea{resize:vertical;line-height:1.6}',
      '#kg-editor-modal .kg-json{min-height:230px;font-family:Consolas,Menlo,monospace;font-size:.8rem;white-space:pre;background:#17171b !important}',
      '#kg-editor-modal .kg-row{display:flex;gap:.8rem}',
      '#kg-editor-modal .kg-row .kg-field{flex:1}',
      '#kg-editor-modal .kg-hint{font-size:.7rem;color:#6e6e76;margin-top:.2rem}',
      '#kg-editor-modal .kg-editor-foot{display:flex;align-items:center;gap:.6rem;justify-content:flex-end;padding:.8rem 1.2rem;background:rgba(20,20,24,.7);border-top:1px solid #2e2e34}',
      '#kg-editor-modal .kg-btn{padding:.5rem 1.2rem;border:none;border-radius:8px;cursor:pointer;font-size:.86rem;font-weight:600;transition:all .15s}',
      '#kg-editor-modal .kg-btn-primary{background:linear-gradient(135deg,#d63e2e,#b8432f);color:#fff;box-shadow:0 2px 10px rgba(194,48,32,.35)}',
      '#kg-editor-modal .kg-btn-primary:hover{filter:brightness(1.12)}',
      '#kg-editor-modal .kg-btn-primary:disabled{background:#555;box-shadow:none;cursor:default}',
      '#kg-editor-modal .kg-btn-ghost{background:transparent;border:1px solid #44444c;color:#9a9aa2}',
      '#kg-editor-modal .kg-btn-ghost:hover{color:#ddd;border-color:#66666e}',
      '#kg-editor-modal .kg-btn-danger{background:transparent;border:1px solid #c23020;color:#e57373;padding:.22rem .65rem;font-size:.74rem;border-radius:6px;cursor:pointer;transition:all .12s}',
      '#kg-editor-modal .kg-btn-danger:hover{background:#c23020;color:#fff}',
      '#kg-editor-modal .kg-admin-link{margin-right:auto;text-decoration:none;color:#c48a22;border-color:#5a4a22;background:rgba(196,138,34,.06)}',
      '#kg-editor-modal .kg-admin-link:hover{color:#e8b84b;border-color:#c48a22;background:rgba(196,138,34,.14)}',
      '#kg-editor-modal .kg-msg{font-size:.82rem}',
      '#kg-editor-modal .kg-msg.ok{color:#7bc47f}.kg-msg.err{color:#ef7d6b}.kg-msg.info{color:#c48a22}',
      '#kg-editor-modal .kg-log-item{background:#1b1b20;border:1px solid #33333a;border-radius:10px;padding:.8rem 1rem;margin-bottom:.65rem}',
      '#kg-editor-modal .kg-log-head{display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:.35rem;font-size:.78rem;color:#8a8a92}',
      '#kg-editor-modal .kg-log-head b{color:#e8b84b}',
      '#kg-editor-modal .kg-log-diff{margin-top:.5rem;font-size:.72rem;font-family:Consolas,Menlo,monospace;line-height:1.55;background:#131317;border:1px solid #2a2a30;border-radius:6px;padding:.5rem .7rem;max-height:150px;overflow:auto;white-space:pre-wrap}',
      '#kg-editor-modal .kg-log-diff .old{color:#e58a8a}#kg-editor-modal .kg-log-diff .new{color:#8fd09a}',
      '#kg-editor-modal .kg-empty{text-align:center;color:#6e6e76;padding:1.6rem;font-size:.86rem}',
      // 详情页编辑按钮
      '.kg-edit-btn{display:inline-flex;align-items:center;gap:.35rem;background:linear-gradient(135deg,#d63e2e,#a9322a);color:#fff;border:none;border-radius:7px;padding:.32rem .85rem;cursor:pointer;font-size:.8rem;font-weight:600;margin:.2rem .35rem .35rem 0;box-shadow:0 2px 8px rgba(194,48,32,.3);transition:all .15s}',
      '.kg-edit-btn:hover{filter:brightness(1.12);transform:translateY(-1px)}',
      '.kg-edit-btn:disabled{background:#555;box-shadow:none;cursor:default}',
      // 用户笔记区块（所有详情页注入，置于倪海厦治证之前；方剂页隐藏内置旧区块）
      '.kg-notes-block{background:#fff;border:1px solid #e8e4e0;border-radius:8px;padding:1rem 1.25rem;margin:1.5rem 0}',
      '[data-theme=dark] .kg-notes-block{background:#1e1e1e;border-color:#333}',
      '.kg-notes-block h2{font-size:.95rem;color:var(--ink,#1a1a1a);border-bottom:1px solid var(--border,#e8e4e0);padding-bottom:.4rem;margin-bottom:.8rem;font-weight:600;display:flex;align-items:center;gap:.35rem}',
      '.kg-notes-block textarea{width:100%;padding:.7rem;font-size:.9rem;line-height:1.6;border:1px solid var(--border,#e8e4e0);border-radius:6px;resize:vertical;font-family:inherit;background:var(--input-bg,#fdfcfb);color:var(--ink,#1a1a1a);transition:border-color .12s}',
      '.kg-notes-block textarea:focus{border-color:#b8860b;outline:none}',
      '.kg-notes-block .kg-notes-row{display:flex;align-items:center;gap:.8rem;margin-top:.7rem;flex-wrap:wrap}',
      '.kg-notes-block .kg-notes-status{font-size:.82rem;display:inline-flex;align-items:center;gap:.35rem}',
      '.kg-notes-block .kg-notes-status.pub{color:#b8860b;font-weight:600}',
      '.kg-notes-block .kg-notes-status.unpub{color:#999}',
      '.kg-notes-block .kg-notes-status.ok{color:#2e7d32}',
      '.kg-notes-block .kg-notes-status.err{color:#c62828}',
      '.kg-notes-block .kg-notes-save{padding:.4rem 1.2rem;background:#b8432f;color:#fff;border:none;border-radius:6px;cursor:pointer;font-size:.85rem;font-weight:600;transition:background .12s}',
      '.kg-notes-block .kg-notes-save:hover{background:#962d22}',
      '.kg-notes-block .kg-notes-save:disabled{background:#bbb;cursor:default}',
      '.kg-notes-block .kg-notes-del{background:transparent;border:1px solid #c62828;color:#c62828;border-radius:6px;cursor:pointer;font-size:.8rem;padding:.35rem .9rem;transition:all .12s}',
      '.kg-notes-block .kg-notes-del:hover{background:#c62828;color:#fff}'
    ].join('\n');
    var st = document.createElement('style');
    st.id = STYLE_ID;
    st.textContent = css;
    document.head.appendChild(st);
  }

  // ===== 编辑面板 =====
  var modal = null;
  var curNode = null;

  function buildModal() {
    if ($('#' + MODAL_ID)) return $('#' + MODAL_ID);
    var el = document.createElement('div');
    el.id = MODAL_ID;
    el.innerHTML =
      '<div class="kg-editor-box">' +
      '  <div class="kg-editor-head"><h3>✏️ 编辑内容</h3><button class="kg-close" title="关闭">✕</button></div>' +
      '  <div class="kg-editor-tabs">' +
      '    <button data-tab="edit" class="active">📝 编辑</button>' +
      '    <button data-tab="history">📜 修改记录</button>' +
      '  </div>' +
      '  <div class="kg-editor-body" data-body="edit"></div>' +
      '  <div class="kg-editor-body" data-body="history" style="display:none"></div>' +
      '  <div class="kg-editor-foot">' +
      '    <a href="/editor.html" class="kg-btn kg-btn-ghost kg-admin-link" title="全库搜索 / 边编辑 / 全量审计">📂 管理页</a>' +
      '    <span class="kg-msg" data-msg></span>' +
      '    <button class="kg-btn kg-btn-ghost" data-action="close">关闭</button>' +
      '    <button class="kg-btn kg-btn-primary" data-action="save">💾 保存修改</button>' +
      '  </div>' +
      '</div>';
    document.body.appendChild(el);

    el.querySelector('.kg-close').onclick = closeModal;
    el.querySelector('[data-action=close]').onclick = closeModal;
    el.onclick = function (e) { if (e.target === el) closeModal(); };
    el.querySelector('[data-action=save]').onclick = saveNode;

    $$('.kg-editor-tabs button', el).forEach(function (b) {
      b.onclick = function () {
        $$('.kg-editor-tabs button', el).forEach(function (x) { x.classList.remove('active'); });
        b.classList.add('active');
        var tab = b.dataset.tab;
        $$('.kg-editor-body', el).forEach(function (x) {
          x.style.display = x.dataset.body === tab ? 'block' : 'none';
        });
        if (tab === 'history') loadHistory();
      };
    });
    return el;
  }

  function closeModal() {
    modal.classList.remove('open');
    curNode = null;
  }

  function openModal() {
    var detail = parseDetail();
    if (!detail) return;
    modal = buildModal();
    modal.classList.add('open');
    var body = $('[data-body=edit]', modal);
    body.innerHTML = '<div class="kg-empty">⏳ 加载节点…</div>';
    setMsg('');
    api('/api/editor/nodes/' + detail.id).then(function (r) {
      curNode = r.node;
      renderEditForm(body, r.node);
    }).catch(function (e) {
      body.innerHTML = '<div class="kg-empty">❌ ' + esc(e.message) + '</div>';
    });
  }

  function setMsg(text, kind) {
    var m = $('[data-msg]', modal);
    if (!m) return;
    m.textContent = text || '';
    m.className = 'kg-msg' + (kind ? ' ' + kind : '');
  }

  function renderEditForm(body, node) {
    var p = node.properties || {};
    var typeOptions = '';
    api('/api/editor/types').then(function (t) {
      typeOptions = t.node_types.map(function (x) {
        return '<option value="' + esc(x) + '"' + (x === node.type ? ' selected' : '') + '>' + esc(x) + '</option>';
      }).join('');
      var opts = $('[data-type-select]', body);
      if (opts) opts.innerHTML = typeOptions;
    }).catch(function () { /* 类型列表失败则保留原类型 */ });

    var special = ['name', 'text', 'nihai_notes', 'user_notes'];
    var commonHtml = COMMON_KEYS.filter(function (k) { return special.indexOf(k) < 0; }).map(function (k) {
      var v = p[k];
      var sv = v == null ? '' : (typeof v === 'object' ? JSON.stringify(v) : String(v));
      return '<div class="kg-field"><label>' + esc(k) + '</label>' +
        '<textarea data-common="' + esc(k) + '" style="min-height:52px">' + esc(sv) + '</textarea></div>';
    }).join('');

    body.innerHTML =
      '<div class="kg-field"><label>类型 (label)</label><select data-type-select>' +
      (typeOptions || '<option>' + esc(node.type) + '</option>') + '</select></div>' +
      '<div class="kg-field"><label>名称 (name)</label><input data-name value="' + esc(p.name || '') + '" /></div>' +
      '<div class="kg-field"><label>文本 (text)</label><input data-text value="' + esc(p.text || '') + '" /></div>' +
      '<div class="kg-field"><label>倪师笔记 (nihai_notes)</label><textarea data-nihai style="min-height:180px">' +
      esc(p.nihai_notes || '') + '</textarea></div>' +
      '<div class="kg-field"><label>用户笔记 (user_notes)</label><textarea data-notes style="min-height:80px">' +
      esc(node.user_notes || '') + '</textarea></div>' +
      (commonHtml ? '<div class="kg-field"><label>常用属性</label></div>' + commonHtml : '') +
      '<div class="kg-field"><label>完整属性 JSON（保存时校验；保存 = 合并更新，勾选「整体替换」则以此为准）</label>' +
      '<textarea class="kg-json" data-json>' + esc(JSON.stringify(p, null, 2)) + '</textarea>' +
      '<div class="kg-hint"><label style="display:inline;color:#c48a22;font-weight:400"><input type="checkbox" data-replace style="width:auto" /> 整体替换 properties</label></div></div>';
  }

  function saveNode() {
    if (!curNode) return;
    var btn = $('[data-action=save]', modal);
    btn.disabled = true;
    setMsg('保存中…', 'info');
    var jsonText = $('[data-json]', modal).value;
    var jsonProps;
    try { jsonProps = JSON.parse(jsonText); }
    catch (e) { setMsg('JSON 格式错误: ' + e.message, 'err'); btn.disabled = false; return; }

    var body = {
      label: $('[data-type-select]', modal).value,
      properties: {
        name: $('[data-name]', modal).value,
        text: $('[data-text]', modal).value,
        nihai_notes: $('[data-nihai]', modal).value
      },
      user_notes: $('[data-notes]', modal).value
    };
    $$('[data-common]', modal).forEach(function (el) {
      var k = el.dataset.common;
      var v = el.value.trim();
      if (v === '') { delete body.properties[k]; return; }
      try { body.properties[k] = JSON.parse(v); }
      catch (e) { body.properties[k] = v; }
    });
    if ($('[data-replace]', modal).checked) {
      body.properties_replace = jsonProps;
      delete body.properties;
    }
    api('/api/editor/nodes/' + curNode.id, {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body)
    }).then(function (r) {
      setMsg('✅ 已保存（审计 #' + r.log_id + '，变更: ' + (r.changed || []).join(', ') + '），刷新展示…', 'ok');
      setTimeout(function () { location.reload(); }, 900);
    }).catch(function (e) {
      setMsg('❌ ' + e.message, 'err');
      btn.disabled = false;
    });
  }

  // ===== 修改记录 =====
  function loadHistory() {
    var detail = parseDetail();
    if (!detail) return;
    var box = $('[data-body=history]', modal);
    box.innerHTML = '<div class="kg-empty">⏳ 加载修改记录…</div>';
    api('/api/editor/logs?limit=200').then(function (r) {
      var logs = (r.logs || []).filter(function (l) {
        return l.target_type === 'NODE' && String(l.target_id) === String(detail.id);
      });
      if (!logs.length) {
        box.innerHTML = '<div class="kg-empty">暂无修改记录（本节点尚未被编辑过）</div>';
        return;
      }
      box.innerHTML = logs.map(function (l) {
        var oldStr = JSON.stringify(l.old_value, null, 1);
        var newStr = JSON.stringify(l.new_value, null, 1);
        return '<div class="kg-log-item">' +
          '<div class="kg-log-head"><span><b>#' + l.id + '</b> ' + esc(l.action) +
          (l.field ? ' · ' + esc(l.field) : '') +
          (l.undone ? ' · <span style="color:#ffa726">已回滚</span>' : '') + '</span>' +
          '<span>' + esc(l.ts) +
          (l.action !== 'undo' && !l.undone ? ' <button class="kg-btn-danger" data-undo="' + l.id + '">↩️ 回滚</button>' : '') +
          '</span></div>' +
          '<div class="kg-log-diff"><span class="old">修改前: ' + esc(oldStr.slice(0, 500)) + '</span>\n' +
          '<span class="new">修改后: ' + esc(newStr.slice(0, 500)) + '</span></div>' +
          '</div>';
      }).join('');
      $$('[data-undo]', box).forEach(function (b) {
        b.onclick = function () {
          if (!confirm('确定回滚该次修改？')) return;
          api('/api/editor/undo/' + b.dataset.undo, { method: 'POST' })
            .then(function () { setMsg('✅ 已回滚', 'ok'); loadHistory(); })
            .catch(function (e) { setMsg('❌ ' + e.message, 'err'); });
        };
      });
    }).catch(function (e) {
      box.innerHTML = '<div class="kg-empty">❌ ' + esc(e.message) + '</div>';
    });
  }

  // ===== 注入编辑按钮 =====
  function injectButton() {
    var detail = parseDetail();
    if (!detail) return;
    if ($('.' + BTN_CLS)) return;
    var header = $('.page-header');
    if (!header || !$('h1', header)) return;

    var btn = document.createElement('button');
    btn.className = BTN_CLS;
    btn.textContent = '✏️ 编辑内容';
    btn.title = '修改本页内容的属性与笔记（自动记录修改前后）';
    btn.onclick = openModal;
    var first = $('.page-header > *');
    if (first) header.insertBefore(btn, first);
    else header.appendChild(btn);
  }

  // ===== 注入用户笔记区块（所有详情页，置于倪海厦治证之前；发布制） =====
  var notesBlock = null;
  var notesState = { saving: false };

  function fmtTime(ts) {
    if (!ts) return '';
    return String(ts).replace('T', ' ').slice(0, 16);
  }

  function hideBuiltinNotes() {
    // 方剂页内置旧笔记区块（倪海厦治证之后）：隐藏，避免与注入的发布制区块重复
    $$('.detail-section').forEach(function (s) {
      var h2 = $('h2', s);
      if (!h2) return;
      var txt = h2.textContent || '';
      if (txt.indexOf('用户笔记') >= 0 || txt.indexOf('User Notes') >= 0) {
        var ta = $('textarea', s);
        // 仅隐藏 React 内置的（不含我们注入的 kg-notes-block）
        if (s.classList.contains('kg-notes-block')) return;
        s.style.display = 'none';
        s.setAttribute('data-kg-hidden-builtin', '1');
      }
    });
  }

  function findAnchor() {
    // 目标：把笔记块插到「倪海厦治证」section 之前（与 section 同一父容器）
    var main = $('.main');
    if (!main) return { ref: null };
    var sections = $$('.detail-section', main);
    for (var i = 0; i < sections.length; i++) {
      var h2 = $('h2', sections[i]);
      if (h2 && (h2.textContent || '').indexOf('倪海厦治证') >= 0 && main.contains(sections[i])) {
        return { ref: sections[i], parent: sections[i].parentNode };
      }
    }
    // 无倪海厦治证：插到第一个 detail-section 之后
    if (sections.length && main.contains(sections[0])) {
      return { ref: sections[0].nextSibling || null, parent: sections[0].parentNode, afterFirst: true };
    }
    return { ref: null, parent: null };
  }

  function placeBlock() {
    var main = $('.main');
    if (!main || !notesBlock || !document.body.contains(notesBlock)) return false;
    var anchor = findAnchor();
    if (!anchor.parent) return false;
    // 已就位：块的下一个兄弟正是锚点（治证场景）或紧跟第一个 section 之后
    if (anchor.afterFirst) {
      var first = $('.detail-section', main);
      if (first && notesBlock === first.nextSibling) return true;
      try { anchor.parent.insertBefore(notesBlock, anchor.ref); return true; } catch (e) { return false; }
    }
    if (notesBlock.nextSibling === anchor.ref) return true;
    try {
      anchor.parent.insertBefore(notesBlock, anchor.ref);
      return true;
    } catch (e) { return false; }
  }

  var notesRendered = false;   // 当前 block 是否已渲染 UI 事件
  var notesTimer = null;
  var lastAnchorKey = '';

  function ensureNotesBlock() {
    var detail = parseDetail();
    if (!detail) return;
    var main = $('.main');
    if (!main) return;
    if (!$('.detail-section', main)) return;

    hideBuiltinNotes();

    // 已有块：移到目标位置；若被 React 移除则重建
    if (notesBlock && document.body.contains(notesBlock)) {
      if (placeBlock()) return;
      // 块在但无法定位：重建
      try { notesBlock.remove(); } catch (e) { /* 忽略 */ }
      notesBlock = null;
      notesRendered = false;
    }

    // 重建（首次或已被 React 移除）
    var block = document.createElement('div');
    block.className = 'kg-notes-block';
    block.innerHTML =
      '<h2>📝 用户笔记</h2>' +
      '<textarea data-notes-ta rows="6" placeholder="在此记录临床心得、配伍经验、加减用法...（保存即发布，记录发布时间，可随时修改或删除）"></textarea>' +
      '<div class="kg-notes-row">' +
      '  <button class="kg-notes-save" data-notes-save>📤 发布笔记</button>' +
      '  <button class="kg-notes-del" data-notes-del style="display:none">🗑️ 删除笔记</button>' +
      '  <span class="kg-notes-status unpub" data-notes-status>未发布</span>' +
      '</div>';
    var anchor = findAnchor();
    try {
      if (anchor.parent) anchor.parent.insertBefore(block, anchor.ref);
      else main.appendChild(block);
    } catch (e) { try { main.appendChild(block); } catch (e2) { /* 忽略 */ } }
    notesBlock = block;
    notesRendered = false;
    bindNotesUI();
  }

  function bindNotesUI() {
    if (notesRendered || !notesBlock) return;
    notesRendered = true;
    var detail = parseDetail();
    var block = notesBlock;
    var ta = $('[data-notes-ta]', block);
    var saveBtn = $('[data-notes-save]', block);
    var delBtn = $('[data-notes-del]', block);
    var statusEl = $('[data-notes-status]', block);

    function setStatus(html, kind) {
      statusEl.innerHTML = html;
      statusEl.className = 'kg-notes-status' + (kind ? ' ' + kind : '');
    }

    function render(notes, ts) {
      var has = !!(notes && notes.trim());
      ta.value = notes || '';
      if (has) {
        setStatus('🕐 发布于 ' + fmtTime(ts), 'pub');
        saveBtn.textContent = '💾 保存修改';
        delBtn.style.display = '';
      } else {
        setStatus('未发布', 'unpub');
        saveBtn.textContent = '📤 发布笔记';
        delBtn.style.display = 'none';
      }
    }

    // 加载已有笔记（含发布时间）
    api('/api/nodes/' + detail.id + '/user_notes').then(function (r) {
      // 仅当块仍在页面中才更新
      if (document.body.contains(block)) render(r.user_notes, r.updated_at);
    }).catch(function () { /* 忽略加载失败 */ });

    saveBtn.onclick = function () {
      if (notesState.saving) return;
      notesState.saving = true;
      saveBtn.disabled = true;
      setStatus('保存中…', '');
      api('/api/nodes/' + detail.id + '/user_notes', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ user_notes: ta.value })
      }).then(function (r) {
        render(ta.value, r.updated_at);
        setStatus('✅ 已发布 ' + fmtTime(r.updated_at), 'ok');
        setTimeout(function () {
          if (document.body.contains(block) && ta.value.trim()) {
            setStatus('🕐 发布于 ' + fmtTime(r.updated_at), 'pub');
          }
        }, 2500);
      }).catch(function (e) {
        setStatus('❌ ' + e.message, 'err');
      }).then(function () {
        notesState.saving = false;
        saveBtn.disabled = false;
      });
    };

    delBtn.onclick = function () {
      if (!confirm('确定删除这条用户笔记？（清空内容并解除发布）')) return;
      if (notesState.saving) return;
      notesState.saving = true;
      delBtn.disabled = true;
      api('/api/nodes/' + detail.id + '/user_notes', { method: 'DELETE' })
        .then(function () {
          render('', '');
          setStatus('✅ 已删除', 'ok');
          setTimeout(function () {
            if (document.body.contains(block)) setStatus('未发布', 'unpub');
          }, 2500);
        }).catch(function (e) {
          setStatus('❌ ' + e.message, 'err');
        }).then(function () {
          notesState.saving = false;
          delBtn.disabled = false;
        });
    };
  }

  function scheduleNotes() {
    // React 重渲染会移除手动插入的节点；用延迟确保在其渲染稳定后重建/复位
    clearTimeout(notesTimer);
    notesTimer = setTimeout(ensureNotesBlock, 150);
  }

  // 监听 DOM 变化：SPA 路由切换/数据加载完成后注入
  function watch() {
    injectStyle();
    injectButton();
    scheduleNotes();
    var obs = new MutationObserver(function () {
      injectButton();
      scheduleNotes();
    });
    obs.observe(document.body, { childList: true, subtree: true });
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', watch);
  } else {
    watch();
  }
})();


