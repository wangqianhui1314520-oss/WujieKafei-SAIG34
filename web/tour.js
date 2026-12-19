/* 新手引导：聚光灯式逐步讲解。零依赖，键盘可用，读屏友好，跟随字号、高对比与减少动效设置。 */
'use strict';
(function (W) {
  var h = W.h;
  var KEY = 'wj-tour';
  var NAMES = { guest: '首页', partner: '伙伴端', manager: '店长端' };
  var st = { active: false, track: null, idx: 0, target: null, step: null, center: false };
  var layer, dim, spot, card, elTitle, elText, elTry, elStep, btnPrev, btnNext, btnSkip;
  var actCleanup = null, raf = 0;
  var done = load();

  function load() { try { return JSON.parse(localStorage.getItem(KEY) || '{}') || {}; } catch (e) { return {}; } }
  function save() { try { localStorage.setItem(KEY, JSON.stringify(done)); } catch (e) { /* 无痕模式等 */ } }
  function reduced() {
    return W.prefs.motion === 'reduce' || (window.matchMedia && matchMedia('(prefers-reduced-motion: reduce)').matches);
  }

  // ---------- 步骤 ----------
  var TRACKS = {
    guest: [
      { title: '欢迎来到无界咖啡馆', text: '伙伴在家远程操控店里的机器人上岗。这里的所有伙伴、排班和工资都是虚构演示数据。引导约 1 分钟，随时可按 Esc 或「跳过」退出。' },
      { sel: '#choose', title: '我是伙伴', text: '查看班次、上岗计时、培训打卡和收入。第一次体验推荐选「林小禾」。' },
      { sel: '#manage', title: '我是店长', text: '自动排班、缺口提示、结算确认和排班问答都在这一端。' },
      { sel: '#open-tools', title: '无障碍设置', text: '标准字、大字、特大字三档字号，高对比配色，还可以朗读本页。设置只保存在这台浏览器里。' },
      { sel: '#open-voice', title: '语音助手', text: '按 F2 说话，也能打字。选好身份后，再点右上角「新手引导」，会进入对应身份的逐步讲解。' }
    ],
    partner: [
      { route: '#/today', sel: '.clockcard', title: '今天页', text: '大按钮上岗、休息、下岗；计时以服务器时间为准。每段上岗累计休息的前 15 分钟照常计薪。' },
      { sel: '.bigbtns', act: true, title: '上岗、休息与下岗', text: '点「开始上岗」立即开始计时，「开始休息」暂停计时；只有「下岗」会先弹出确认，防止忘记下岗。用语音说的上岗、休息、下岗，都要先说「确认」才生效。', try: '试一试：点「开始上岗」开始计时，或点「下岗」看确认框再取消；引导会自动进入下一步。也可以点「下一步」继续看。' },
      { sel: '#democlock', title: '演示加速器', text: '不用真的等：快进 30 分钟、1 小时、2 小时。演示时钟和真实时间并排显示，计时和结算都按这个时钟计算。' },
      { sel: '.metrics', title: '收入与培训卡片', text: '点卡片直达结算单、培训打卡。本周已计收入、计薪时长、培训进度一目了然。' },
      { route: '#/pay', sel: '.receipt', title: '结算单', text: '每一行都有计算式，展开「查看计算」逐行核对；可导出 CSV；结算规则写在页面底部。' },
      { route: '#/training', sel: '.learning-map', title: '培训打卡', text: '完成课程立即解锁对应岗位，按课程标准时长计薪，每门只计一次。' },
      { route: '#/availability', sel: '#avail-text', title: '一句话说时段', text: '例如「周一到周三下午两点到六点」。整理结果要本人确认后才保存；排班只排在你填的时段内。' },
      { route: '#/today', sel: '#open-voice', title: '语音与显示', text: '按 F2 说「上岗」「本周收入」；字号、高对比在顶部「无障碍设置」。引导随时可从右上角「新手引导」重开。' }
    ],
    manager: [
      { route: '#/schedule', sel: '.checks', open: true, title: '8 项核验', text: '每个班次都由另一套独立代码逐班核对：是否在本人可工作时段、是否完成这个岗位的培训、是否在营业时间内、班次时长、是否与别的班冲突、两个班之间的休息、每天和每周上限。点开可看逐项结果。' },
      { sel: '.metrics.overview', title: '总览与缺口', text: '团队人数、已排班次、需求覆盖率；点「待补缺口」跳到缺口清单。' },
      { sel: 'section[aria-labelledby="gap-h"]', title: '缺口与可顶班人选', text: '排不满就如实列出，按原因分档给出人选；「可直接指派」的一键指派，同样要过核验。' },
      { sel: '.tabs', title: '每日时间轴', text: '点班次看「为什么这样排」和换班核验；斜纹区是缺口，点开看人选。不合规的换班会说明原因、不保存。' },
      { route: '#/payroll', sel: 'section[aria-labelledby="pend-h"]', title: '待确认（忘记下岗）', text: '忘记下岗不自动计薪；店长填写实际下岗时间后才计入。点「明细」看每位伙伴的逐行计算。' },
      { route: '#/ask', sel: '.askform', title: '排班问答', text: '点下面的示例问题试试。AI 只理解问题、组织语言，事实由程序算出；关掉 AI 照样能答。' },
      { route: '#/settings', sel: 'section[aria-labelledby="ai-h"]', title: 'AI 与演示数据', text: '在这里开关 AI；「恢复演示数据」一键回到初始状态。读屏、大字、语音在每一页都可用。' }
    ]
  };

  // ---------- 界面 ----------
  function build() {
    elStep = h('p', { class: 'tour-step meta' });
    elTitle = h('h2', { id: 'tour-title', tabindex: '-1' });
    elText = h('p', { id: 'tour-text' });
    elTry = h('p', { class: 'tour-try', hidden: true });
    btnPrev = h('button', { type: 'button', id: 'tour-prev', class: 'btn-small', onclick: function () { go(st.idx - 1); } }, '上一步');
    btnNext = h('button', { type: 'button', id: 'tour-next', class: 'primary', onclick: function () { next(); } }, '下一步');
    btnSkip = h('button', { type: 'button', id: 'tour-skip', class: 'btn-link', onclick: function () { stop(true); } }, '跳过');
    card = h('section', { class: 'tour-card', role: 'dialog', 'aria-modal': 'true', 'aria-labelledby': 'tour-title', 'aria-describedby': 'tour-text' },
      elStep, elTitle, elText, elTry, h('div', { class: 'tour-btns' }, btnPrev, btnNext, btnSkip));
    dim = h('div', { class: 'tour-dim', 'aria-hidden': 'true' });
    spot = h('div', { class: 'tour-spot', 'aria-hidden': 'true', hidden: true });
    layer = h('div', { id: 'tour-layer', hidden: true }, dim, spot, card);
    document.body.appendChild(layer);
  }

  function visible(el) { return el && el.isConnected && el.getClientRects().length > 0; }

  function waitTarget(sel, timeout) {
    return new Promise(function (resolve) {
      if (!sel) return resolve(null);
      var t0 = Date.now();
      (function poll() {
        var el = W.$(sel);
        if (visible(el)) return resolve(el);
        if (Date.now() - t0 > timeout) return resolve(null);
        setTimeout(poll, 100);
      })();
    });
  }

  // ---------- 步骤切换 ----------
  function go(i) {
    var steps = TRACKS[st.track];
    if (i < 0 || i >= steps.length) return;
    if (actCleanup) { actCleanup(); actCleanup = null; }
    st.idx = i;
    var step = steps[i];
    st.step = step;
    elStep.textContent = NAMES[st.track] + ' · 第 ' + (i + 1) + ' / ' + steps.length + ' 步';
    elTitle.textContent = step.title;
    elText.textContent = step.text;
    elTry.hidden = !step.try;
    elTry.textContent = step.try || '';
    btnPrev.disabled = i === 0;
    btnNext.textContent = i === steps.length - 1 ? '完成引导' : '下一步';
    if (step.route && location.hash !== step.route) location.hash = step.route;
    waitTarget(step.sel, 3500).then(function (el) {
      if (!st.active || st.step !== step) return;
      st.target = el;
      if (el && step.open && 'open' in el) el.open = true;
      place();
      bindAct(step, el);
      elTitle.focus({ preventScroll: true });
      if (W.speakOn()) W.speak(step.title + '。' + step.text + (step.try ? ' ' + step.try : ''));
    });
  }

  function next() { if (st.idx >= TRACKS[st.track].length - 1) finish(); else go(st.idx + 1); }

  function bindAct(step, el) {
    if (!step.act || !el) return;
    var fired = false;
    function advance() {
      if (fired) return;
      fired = true;
      actCleanup = null;
      if (st.active && st.step === step) next();
    }
    function onClick() {
      el.removeEventListener('click', onClick, true);
      actCleanup = null;
      var t0 = Date.now();
      (function waitDialog() {
        var dlg = W.$('dialog[open]');
        if (dlg) { dlg.addEventListener('close', function () { setTimeout(advance, 150); }, { once: true }); return; }
        if (Date.now() - t0 > 1500) return advance();
        setTimeout(waitDialog, 100);
      })();
    }
    el.addEventListener('click', onClick, true);
    actCleanup = function () { el.removeEventListener('click', onClick, true); };
  }

  // ---------- 聚光灯与卡片定位 ----------
  function place() {
    if (!st.active) return;
    var el = st.target;
    var vw = document.documentElement.clientWidth, vh = document.documentElement.clientHeight;
    if (!visible(el)) {
      st.center = true;
      spot.hidden = true;
      dim.hidden = false;
      card.classList.add('center');
      card.style.removeProperty('left');
      card.style.removeProperty('top');
      return;
    }
    st.center = false;
    dim.hidden = true;
    spot.hidden = false;
    card.classList.remove('center');
    var r = el.getBoundingClientRect(), pad = 6;
    var inView = r.top >= 0 && r.bottom <= vh;
    if (!inView) el.scrollIntoView({ block: 'center', behavior: reduced() ? 'auto' : 'smooth' });
    r = el.getBoundingClientRect();
    spot.style.left = Math.max(4, r.left - pad) + 'px';
    spot.style.top = Math.max(4, r.top - pad) + 'px';
    spot.style.width = Math.min(vw - 8, r.width + pad * 2) + 'px';
    spot.style.height = Math.min(vh - 8, r.height + pad * 2) + 'px';
    var cw = card.offsetWidth, ch = card.offsetHeight, gap = 14, margin = 12;
    var left = Math.min(Math.max(margin, r.left + r.width / 2 - cw / 2), vw - cw - margin);
    var top;
    if (r.bottom + gap + ch <= vh - margin) top = r.bottom + gap;
    else if (r.top - gap - ch >= margin) top = r.top - gap - ch;
    else top = Math.min(Math.max(margin, vh / 2 - ch / 2), vh - ch - margin);
    card.style.left = left + 'px';
    card.style.top = top + 'px';
  }

  function onViewport() {
    if (!st.active || raf) return;
    raf = requestAnimationFrame(function () { raf = 0; place(); });
  }

  // ---------- 键盘 ----------
  function focusables() {
    var list = [btnPrev, btnNext, btnSkip].filter(function (b) { return !b.disabled; });
    if (st.step && st.step.act && visible(st.target)) list.push(st.target.querySelector('button') || st.target);
    return list;
  }
  function onKey(e) {
    if (!st.active) return;
    if (W.$('dialog[open]')) return;
    if (e.key === 'Escape') {
      if (W.$('.flyout:not([hidden])')) return;
      e.preventDefault(); stop(true); return;
    }
    if (e.key === 'ArrowRight') { e.preventDefault(); next(); return; }
    if (e.key === 'ArrowLeft') { e.preventDefault(); if (st.idx > 0) go(st.idx - 1); return; }
    if (e.key === 'Tab') {
      var list = focusables();
      var i = list.indexOf(document.activeElement);
      if (e.shiftKey && i <= 0) { e.preventDefault(); list[list.length - 1].focus(); }
      else if (!e.shiftKey && (i === list.length - 1 || i < 0)) { e.preventDefault(); list[0].focus(); }
    }
  }

  function onHash() {
    if (!st.active || !st.step) return;
    waitTarget(st.step.sel, 2500).then(function (el) {
      if (!st.active) return;
      st.target = el;
      place();
    });
  }

  // ---------- 开始 / 结束 ----------
  function currentTrack() { return W.state && W.state.who ? W.state.who.role : 'guest'; }

  function start(track) {
    if (st.active) return;
    track = track || currentTrack();
    if (!TRACKS[track]) track = 'guest';
    if (!layer) build();
    W.closePanels();
    W.stopSpeaking();
    st.active = true; st.track = track; st.target = null;
    layer.hidden = false;
    document.addEventListener('keydown', onKey, true);
    window.addEventListener('resize', onViewport);
    window.addEventListener('scroll', onViewport, true);
    window.addEventListener('hashchange', onHash);
    go(0);
  }

  function stop(skipped) {
    if (!st.active) return;
    st.active = false;
    if (actCleanup) { actCleanup(); actCleanup = null; }
    layer.hidden = true;
    document.removeEventListener('keydown', onKey, true);
    window.removeEventListener('resize', onViewport);
    window.removeEventListener('scroll', onViewport, true);
    window.removeEventListener('hashchange', onHash);
    W.stopSpeaking();
    var btn = W.$('#open-tour');
    if (btn) btn.focus({ preventScroll: true });
    if (skipped) W.announce('已退出新手引导，可随时从右上角重新打开。', { silentBar: true });
  }

  function finish() {
    done[st.track] = true; save();
    stop(false);
    W.announce('新手引导完成。可随时从右上角「新手引导」重新打开。', { auto: true });
  }

  W.tour = { start: start, stop: stop };

  document.addEventListener('DOMContentLoaded', function () {
    var btn = W.$('#open-tour');
    if (!btn) return;
    btn.prepend(W.icon('tour'));
    btn.addEventListener('click', function () { start(); });
  });
})(window.W);