/* 无界咖啡馆 · 公共工具：接口、DOM、播报、朗读、显示偏好、确认对话框 */
'use strict';
window.W = window.W || {};
(function (W) {
  // ---------- DOM ----------
  function h(tag, attrs) {
    var el = document.createElement(tag);
    var a = attrs || {};
    Object.keys(a).forEach(function (k) {
      var v = a[k];
      if (v === null || v === undefined || v === false) return;
      if (k === 'class') el.className = v;
      else if (k === 'text') el.textContent = v;
      else if (k === 'style') Object.keys(v).forEach(function (p) { el.style.setProperty(p, v[p]); });
      else if (k.slice(0, 2) === 'on' && typeof v === 'function') el.addEventListener(k.slice(2), v);
      else if (v === true) el.setAttribute(k, '');
      else el.setAttribute(k, String(v));
    });
    for (var i = 2; i < arguments.length; i++) append(el, arguments[i]);
    return el;
  }
  function append(el, c) {
    if (c === null || c === undefined || c === false) return;
    if (Array.isArray(c)) { c.forEach(function (x) { append(el, x); }); return; }
    el.appendChild(typeof c === 'object' ? c : document.createTextNode(String(c)));
  }
  W.h = h;
  W.clear = function (el) { while (el.firstChild) el.removeChild(el.firstChild); return el; };
  W.$ = function (sel, root) { return (root || document).querySelector(sel); };
  W.$$ = function (sel, root) { return Array.prototype.slice.call((root || document).querySelectorAll(sel)); };
  var uid = 0;
  W.id = function (p) { uid += 1; return (p || 'x') + '-' + uid; };

  // ---------- 接口 ----------
  W.api = function (method, path, body) {
    var opt = { method: method, headers: {}, credentials: 'same-origin' };
    if (body !== undefined) { opt.headers['Content-Type'] = 'application/json'; opt.body = JSON.stringify(body); }
    return fetch(path, opt).then(function (r) {
      return r.json().catch(function () { return {}; }).then(function (data) {
        if (r.status === 401) { location.hash = '#/start'; }
        if (!r.ok) { var e = new Error(data.error || ('请求失败（' + r.status + '）')); e.data = data; e.status = r.status; throw e; }
        return data;
      });
    });
  };

  // ---------- 偏好（只存在本机浏览器，失败也不影响使用）----------
  var DEFAULT = { font: '100', contrast: 'normal', motion: 'normal', speak: 'auto', rate: '1' };
  W.prefs = Object.assign({}, DEFAULT);
  // v2：改用新键保存，并清掉旧键。旧键里可能留着验收测试时点开的高对比/关闭自动朗读，
  // 否则正式演示一打开就是黑底黄字（装饰插画在高对比下按设计隐藏），看起来像黑屏。
  var PREF_KEY = 'wj-prefs-v2';
  function loadPrefs() {
    try {
      var raw = localStorage.getItem(PREF_KEY);
      if (raw) Object.assign(W.prefs, JSON.parse(raw));
      localStorage.removeItem('wj-prefs');
    } catch (e) { /* 无痕模式等 */ }
  }
  function savePrefs() { try { localStorage.setItem(PREF_KEY, JSON.stringify(W.prefs)); } catch (e) { /* 忽略 */ } }
  W.applyPrefs = function () {
    var d = document.documentElement;
    d.setAttribute('data-font', W.prefs.font);
    d.setAttribute('data-contrast', W.prefs.contrast);
    d.setAttribute('data-motion', W.prefs.motion);
    W.$$('[data-pref]').forEach(function (b) {
      var k = b.getAttribute('data-pref'), v = b.getAttribute('data-value');
      b.setAttribute('aria-pressed', String(W.prefs[k] === v));
    });
    var sp = W.$('#btn-speak');
    if (sp) { sp.setAttribute('aria-pressed', String(W.speakOn())); sp.textContent = W.speakOn() ? '自动朗读：开' : '自动朗读：关'; }
  };
  W.setPref = function (k, v, say) {
    W.prefs[k] = v; savePrefs(); W.applyPrefs();
    if (say) W.announce(say);
  };
  W.fontStep = function (dir) {
    var steps = ['100', '150', '200'];
    var i = Math.max(0, Math.min(2, steps.indexOf(W.prefs.font) + dir));
    W.setPref('font', steps[i], '字号：' + { '100': '标准', '150': '大', '200': '特大' }[steps[i]]);
  };
  W.speakOn = function () {
    if (W.prefs.speak === 'on') return true;
    if (W.prefs.speak === 'off') return false;
    var who = W.state && W.state.who;
    return !!(who && who.assist && who.assist.indexOf('语音') >= 0);
  };
  loadPrefs();

  // ---------- 播报与朗读 ----------
  var liveTimer = null;
  W.announce = function (text, opts) {
    var o = opts || {};
    var el = W.$(o.assertive ? '#alert' : '#live');
    if (!el) return;
    el.textContent = '';
    clearTimeout(liveTimer);
    liveTimer = setTimeout(function () { el.textContent = text; }, 60);
    var bar = W.$('#msgtext');
    if (bar && !o.silentBar) {
      var box = bar.parentNode;
      bar.textContent = text;
      box.hidden = false;
      box.classList.toggle('alert', !!o.assertive);
      clearTimeout(W.toastTimer);
      W.toastTimer = setTimeout(function () { box.hidden = true; }, Math.max(4500, text.length * 180));
    }
    if (o.speak || (o.speak !== false && W.speakOn() && o.auto)) W.speak(text);
  };
  W.error = function (err) {
    var msg = (err && err.message) || String(err);
    W.announce(msg, { assertive: true });
    var bar = W.$('#msgtext');
    if (bar) bar.textContent = msg;
    if (W.lastVia === 'voice') W.speak(msg);
  };
  var voices = [];
  function loadVoices() { try { voices = window.speechSynthesis ? speechSynthesis.getVoices() : []; } catch (e) { voices = []; } }
  if (window.speechSynthesis) { loadVoices(); speechSynthesis.onvoiceschanged = loadVoices; }
  W.speak = function (text, onend) {
    if (!window.speechSynthesis || !text) { if (onend) onend(); return; }
    try {
      speechSynthesis.cancel();
      var u = new SpeechSynthesisUtterance(String(text).replace(/–/g, '到').replace(/(\d{1,2}):(\d{2})/g, function (_, a, b) { return Number(a) + '点' + (b === '00' ? '' : (b === '30' ? '半' : Number(b) + '分')); }));
      u.lang = 'zh-CN';
      u.rate = Number(W.prefs.rate) || 1;
      var zh = voices.filter(function (v) { return /^zh(-|_)?CN/i.test(v.lang); });
      if (zh.length) u.voice = zh[0];
      if (onend) { u.onend = onend; u.onerror = onend; }
      speechSynthesis.speak(u);
    } catch (e) { if (onend) onend(); }
  };
  W.stopSpeaking = function () { try { if (window.speechSynthesis) speechSynthesis.cancel(); } catch (e) { /* 忽略 */ } };

  // ---------- 来源标签 ----------
  W.badge = function (src, what) {
    if (!src) return null;
    var ai = src.kind === 'ai';
    var text = (what ? what + '：' : '') + (ai ? ('由 AI · ' + src.model + ' 完成') : ('由规则完成' + (src.reason ? '（' + src.reason + '）' : '')));
    return h('span', { class: 'badge ' + (ai ? 'badge-ai' : 'badge-rule') }, h('span', { 'aria-hidden': 'true', class: 'badge-icon' }, ai ? '✦' : '≡'), text);
  };

  // ---------- 格式 ----------
  W.dur = function (min) {
    min = Math.round(min || 0);
    var hh = Math.floor(Math.abs(min) / 60), mm = Math.abs(min) % 60;
    if (hh && mm) return hh + ' 小时 ' + mm + ' 分';
    if (hh) return hh + ' 小时';
    return mm + ' 分';
  };
  W.hours = function (x) { return (Math.round(x * 10) / 10) + ' 小时'; };
  W.pct = function (x) { return Math.round(x * 1000) / 10 + '%'; };

  // ---------- 页面标题与焦点 ----------
  W.page = function (title, opts) {
    var o = opts || {};
    var quiet = o.keepFocus || W.keepFocus;
    W.keepFocus = false;
    var main = W.clear(W.$('#main'));
    document.title = title + ' · 无界咖啡馆';
    var h1 = h('h1', { tabindex: '-1', id: 'page-title' }, title);
    main.appendChild(h1);
    if (o.lead) main.appendChild(h('p', { class: 'lead' }, o.lead));
    if (o.next && W.nextSlot) main.appendChild(W.nextSlot(o.next));
    if (!quiet) window.scrollTo(0, 0);
    setTimeout(function () {
      if (h1.isConnected && !W.$('dialog[open]')) h1.focus({ preventScroll: true });
    }, 30);
    if (!quiet) W.announce('已打开：' + title, { silentBar: true });
    W.pageSummary = null;
    return main;
  };
  W.readPage = function () {
    var text = typeof W.pageSummary === 'function' ? W.pageSummary() : '';
    if (!text) {
      var main = W.$('#main');
      text = (main ? main.innerText : '').replace(/\s+/g, ' ').slice(0, 500);
    }
    W.speak(text);
    W.announce('开始朗读本页');
  };

  // ---------- 确认对话框 ----------
  W.confirm = function (message, opts) {
    var o = opts || {};
    return new Promise(function (resolve) {
      if (W.closePanels) W.closePanels();
      var dlg = W.$('#confirm');
      var done = false;
      var timer = null;
      W.$('#confirm-text').textContent = message;
      W.$('#confirm-hint').textContent = o.via === 'voice' ? '请说「确认」或「取消」，也可以按按钮。20 秒内没有回应会自动取消。' : '按回车确认，按 Esc 取消。';
      var ok = W.$('#confirm-ok'), no = W.$('#confirm-no');
      ok.textContent = o.okText || '确认';
      function finish(v) {
        if (done) return; done = true;
        clearTimeout(timer);
        ok.onclick = no.onclick = null;
        dlg.removeEventListener('cancel', onCancel);
        if (dlg.open) dlg.close();
        W.pendingConfirm = null;
        if (W.voice) W.voice.stop();
        if (!v) W.announce('已取消');
        resolve(v);
      }
      function onCancel(e) { e.preventDefault(); finish(false); }
      ok.onclick = function () { finish(true); };
      no.onclick = function () { finish(false); };
      dlg.addEventListener('cancel', onCancel);
      W.pendingConfirm = finish;
      dlg.showModal();
      ok.focus();
      if (o.via === 'voice') {
        W.speak(message + '。请说确认或取消。', function () { if (!done && W.voice) W.voice.listen('confirm'); });
        timer = setTimeout(function () { finish(false); }, 20000);
      }
    });
  };
})(window.W);
