/* 启动、身份、导航与路由 */
'use strict';
(function (W) {
  var h = W.h;
  var V = W.views;
  W.state = { who: null };
  // 路由表：导航、路由分发和分组都从这里取，只在这里维护一份
  var ROUTES = {
    partner: [
      { key: 'today', title: '今天', group: '上班', view: function () { return V.today(); } },
      { key: 'shifts', title: '我的排班', group: '上班', view: function () { return V.shifts(); } },
      { key: 'training', title: '培训打卡', group: '成长', view: function (parts) { return parts[1] ? V.course(parts[1]) : V.training(); } },
      { key: 'pay', title: '结算单', group: '收入', view: function () { return V.pay(); } },
      { key: 'availability', title: '可工作时段', group: '我的', view: function () { return V.availability(); } },
      { key: 'settings', title: '辅助设置', group: '我的', view: function () { return V.settings(); } }
    ],
    manager: [
      { key: 'schedule', title: '排班', group: '排班与团队', view: function () { return V.schedule(); } },
      { key: 'team', title: '伙伴', group: '排班与团队', view: function () { return V.team(); } },
      { key: 'demand', title: '人手需求', group: '排班与团队', view: function () { return V.demand(); } },
      { key: 'payroll', title: '结算', group: '结算', view: function () { return V.payroll(); } },
      { key: 'ask', title: '排班问答', group: '问答', view: function () { return V.ask(); } },
      { key: 'settings', title: '设置', group: '设置', view: function () { return V.settings(); } }
    ]
  };
  W.ROUTES = ROUTES;

  // 图标与岗位素材
  var paths = {
    mic:'M9 5a3 3 0 1 1 6 0v6a3 3 0 1 1-6 0ZM5 10v1a7 7 0 0 0 14 0v-1M12 18v4M9 22h6',
    access:'M10 4a2 2 0 1 0 4 0 2 2 0 1 0-4 0ZM3 8q9 3 18 0M10 10v4l-3 8m7-12v4l3 8',
    person:'M8 7a4 4 0 1 0 8 0 4 4 0 1 0-8 0ZM4 21v-2a6 6 0 0 1 6-5h4a6 6 0 0 1 6 5v2',
    store:'M3 10v11h18V10M2 9l2-6h16l2 6q0 5-5 2-2 3-5 0-3 3-5 0-5 3-5-2ZM9 21v-6h6v6',
    arrow:'M3 12h17m-7-7 7 7-7 7',
    today:'M3 11l9-8 9 8v10h-6v-6H9v6H3Z',
    schedule:'M3 5h18v16H3zM7 3v4m10-4v4M3 10h18M7 14h2m4 0h3M7 17h2',
    training:'M2 5q5-2 10 1 5-3 10-1v15q-5-2-10 1-5-3-10-1ZM12 6v15',
    pay:'M19 8V4H5a2 2 0 0 0 0 4h16v13H5a2 2 0 0 1-2-2V6M21 12h-6v5h6',
    time:'M2 12a10 10 0 1 0 20 0 10 10 0 1 0-20 0ZM12 6v6l4 2',
    team:'M6 8a3.5 3.5 0 1 0 7 0 3.5 3.5 0 1 0-7 0ZM2 20v-1q0-5 7.5-5t7.5 5v1M16 5a3.5 3.5 0 0 1 0 6m2 4q4 1 4 5',
    ask:'M9 3l2.2 6.8L18 12l-6.8 2.2L9 21l-2.2-6.8L0 12l6.8-2.2ZM19 2v6m-3-3h6M20 16v5m-2.5-2.5h5',
    settings:'M4 6h10m4 0h2M4 18h2m4 0h10M4 12h5m4 0h7M14 4v4M10 10v4M6 16v4',
    demand:'M4 20v-6m8 6V4m8 16V9',
    play:'M7 4v16l13-8Z', pause:'M8 5v14M16 5v14',stop:'M5 5h14v14H5Z',
    check:'M2 12a10 10 0 1 0 20 0 10 10 0 1 0-20 0ZM7 12l3 3 7-7',
    alert:'M12 3 1.5 21h21ZM12 10v4m0 3v.2',
    switch:'M3 8H20l-4-4M21 16H4l4 4',search:'M17 17l5 5M2 10.5a8.5 8.5 0 1 0 17 0 8.5 8.5 0 1 0-17 0Z',
    tour:'M5 21V4m0 1h12l-2.5 3.5L17 12H5'
  };
  W.icon = function (name) {
    var ns = 'http://www.w3.org/2000/svg', svg = document.createElementNS(ns,'svg'), path = document.createElementNS(ns,'path');
    svg.setAttribute('viewBox','0 0 24 24'); svg.setAttribute('aria-hidden','true'); svg.setAttribute('class','ico');
    path.setAttribute('d', paths[name] || paths[name === 'shifts' ? 'schedule' : name === 'payroll' ? 'pay' : 'time']);
    svg.appendChild(path); return svg;
  };
  W.robot = function (station) {
    return h('span', { class: 'robot bot-' + (station || 'greet'), 'aria-hidden': 'true' });
  };
  W.metric = function (icon, label, value, note, href) {
    return h(href ? 'a' : 'div', { class:'metric metric-' + icon, href:href },
      h('span', {class:'metric-title'}, W.icon(icon), label, href ? W.icon('arrow') : null),
      h('strong', null, value), note ? h('span', {class:'meta'}, note) : null);
  };
  W.closePanels = function () {
    W.$$('.flyout').forEach(function (p) { p.hidden = true; });
    W.$$('.utility button[aria-controls]').forEach(function (b) { b.setAttribute('aria-expanded', 'false'); });
  };
  function bindPanels() {
    W.$('#mic').prepend(W.icon('mic'));
    W.$$('.utility button[aria-controls]').forEach(function (b) {
      var panel = document.getElementById(b.getAttribute('aria-controls'));
      b.prepend(W.icon(panel.id === 'speech' ? 'mic' : 'access'));
      b.onclick = function () {
        var open = panel.hidden;
        W.closePanels();
        if (!open) return;
        panel.hidden = false;
        b.setAttribute('aria-expanded','true');
        W.$(panel.id === 'speech' ? '#cmd' : '[data-pref]',panel).focus();
      };
      W.$('.close-panel',panel).onclick = function () { W.closePanels(); b.focus(); };
    });
    document.addEventListener('keydown', function (e) {
      var panel = W.$('.flyout:not([hidden])');
      if (panel && e.key === 'Escape') W.$('.close-panel',panel).click();
    });
    ['click','focusin'].forEach(function (ev) {
      document.addEventListener(ev, function (e) {
        if (!e.target.closest('.flyout,.utility,.msgbar,.helper button')) W.closePanels();
      });
    });
    W.$('.msgbar button').onclick = function () { W.$('.msgbar').hidden = true; };
  }
  function setupCommands(role) {
    var words = role === 'manager' ? ['今天谁在班？','打开结算','打开排班表'] :
      role === 'partner' ? ['今天的班','上岗','本周收入'] : ['我是伙伴','我是店长','放大字体'];
    W.$('#cmd').placeholder = '例如：' + words[0];
    var quick = W.clear(W.$('#quick'));
    words.forEach(function (word) {
      quick.appendChild(h('button', {type:'button', class:'chip', onclick:function () { W.command(word,'text'); }}, word));
    });
    W.clear(W.$('#cmd-out'));
  }
  W.welcomeCommand = function (text, via) {
    var cmd = text.replace(/[，。！\s]/g, '');
    var p = W.state.partners.find(function (x) { return cmd === x.name || cmd === '我是' + x.name; });
    if (p) return login({role:'partner', partner:p.id});
    if (/^(我是|进入)?(伙伴|店长)$/.test(cmd)) {
      W.closePanels();
      if (W.$('#sheet').open) W.$('#sheet').close();
      W.$(cmd.endsWith('伙伴') ? '#choose' : '#manage').click(); return;
    }
    if (cmd === '放大字体' || cmd === '缩小字体') return W.fontStep(cmd === '放大字体' ? 1 : -1);
    if (/^(打开|关闭)高对比$/.test(cmd)) return W.setPref('contrast',cmd.startsWith('打开') ? 'high':'normal',cmd);
    if (cmd === '朗读本页') return W.readPage();
    W.say('请说「我是伙伴」「我是店长」或伙伴的完整姓名。',via);
  };

  W.refreshState = function () {
    return W.api('GET', '/api/state').then(function (s) { W.state = s; W.synced = Date.now(); drawChrome(); return s; });
  };

  W.applyAssist = function () {
    var a = (W.state.who && W.state.who.assist) || [];
    if (a.indexOf('大字') >= 0 && W.prefs.font === '100') W.setPref('font', '150');
    if (a.indexOf('高对比') >= 0) W.setPref('contrast', 'high');
    W.applyPrefs();
  };

  W.drawAiChip = function () {
    var chip = W.$('#ai-chip');
    if (!chip) return;
    var s = W.state.ai || {};
    chip.textContent = s.active ? 'AI 已开启 · ' + s.model : (s.enabled === false ? 'AI 已关闭 · 全部由规则完成' : 'AI 未配置 · 全部由规则完成');
    chip.className = 'meta chip-ai ' + (s.active ? 'on' : 'off');
  };

  function drawChrome() {
    var s = W.state;
    var who = W.clear(W.$('#who'));
    setupCommands(s.who ? s.who.role : 'guest');
    W.drawAiChip();
    if (s.who) {
      who.append(h('span', { class: 'whoami' }, s.who.name),
        h('button', {type:'button',class:'switch-user',onclick: function () {
          W.api('DELETE','/api/session').then(function () {
            W.state.who = null; W.schedWeek = null; W.pendingQuestion = null; W.targetDay = null;
            W.$('#cmd').value = ''; W.clear(W.$('#sheet-body'));
            W.stopSpeaking(); W.$('.msgbar').hidden = true;
            return W.refreshState().then(function () { location.hash = '#/start'; });
          }).catch(W.error);
        }},W.icon('switch'),'切换身份'));
    }
    var nav = W.clear(W.$('#nav'));
    nav.hidden = !s.who;
    if (s.who) {
      var items = [], lastGroup = null;
      ROUTES[s.who.role].forEach(function (r) {
        if (lastGroup && r.group !== lastGroup) items.push(h('li', { class: 'nav-sep', 'aria-hidden': 'true' }));
        items.push(h('li', null, h('a', { href: '#/' + r.key, 'data-nav': r.key },
          h('span', { class: 'sr-only' }, r.group + '：'), W.icon(r.key), r.title)));
        lastGroup = r.group;
      });
      nav.appendChild(h('ul', null, items));
    }
    var dc = W.clear(W.$('#democlock'));
    dc.hidden = !s.who;
    if (s.who) {
      var d = s.demo;
      var off = d.offsetMin;
      dc.appendChild(h('p', null, h('strong', null, '演示时钟：' + d.nowText),
        !off ? '（与真实时间一致）' : '（比真实时间' + (off > 0 ? '快 ' : '慢 ') + W.dur(Math.abs(off)) + '，真实时间 ' + d.real + '）'));
      var bar = h('div', { class: 'row', role: 'group', 'aria-label': '演示时钟' });
      [[30, '快进 30 分钟'], [60, '快进 1 小时'], [120, '快进 2 小时']].forEach(function (x) {
        bar.appendChild(h('button', { type: 'button', class: 'btn-small', onclick: function () {
          W.api('POST', '/api/demo/advance', { minutes: x[0] }).then(function (r) {
            return W.refreshState().then(function () { W.keepFocus = true; return W.route(); }).then(function () {
              W.announce('演示时钟已快进到 ' + r.nowText);
              var again = W.$$('#democlock button').filter(function (b2) { return b2.textContent === x[1]; })[0];
              if (again) again.focus();
            });
          }).catch(W.error);
        } }, x[1]));
      });
      if (d.offsetMin) bar.appendChild(h('button', { type: 'button', class: 'btn-small', onclick: function () {
        W.api('POST', '/api/demo/clock-reset').then(function () { W.announce('演示时钟已恢复为真实时间'); return W.refreshState(); })
          .then(function () { W.route(); }).catch(W.error);
      } }, '恢复真实时间'));
      dc.appendChild(bar);
    }
    markNav();
  }

  function markNav() {
    var cur = (location.hash || '').slice(2).split('/')[0];
    W.$$('[data-nav]').forEach(function (a) {
      if (a.getAttribute('data-nav') === cur) a.setAttribute('aria-current', 'page'); else a.removeAttribute('aria-current');
    });
  }

  function choosePartner() {
    var dlg = W.$('#sheet'), panel = W.clear(W.$('#sheet-body'));
    dlg.classList.add('picker');
    dlg.addEventListener('close', function () { dlg.classList.remove('picker'); }, {once:true});
    W.$('#sheet-title').textContent = '选择伙伴';
    var input = h('input', {type:'search', id:'people-search', placeholder:'搜索姓名、编号或岗位', autocomplete:'off'});
    var result = h('p',{role:'status',class:'meta'});
    var list = h('ul',{class:'people'});
    panel.append(h('label',{class:'search',for:'people-search'},W.icon('search'),h('span',{class:'sr-only'},'搜索伙伴'),input),result,list);
    function filter() {
      var q = input.value.trim().toLowerCase();
      var ps = W.state.partners.filter(function (p) {
        return (p.name + p.id + p.stations.join(' ')).toLowerCase().includes(q);
      });
      result.textContent = ps.length ? '共 ' + ps.length + ' 位伙伴 · 可按 F2 说出姓名' : '没有匹配的伙伴，请换个关键词。';
      W.clear(list);
      ps.forEach(function (p) {
        list.appendChild(h('li',null,h('button',{type:'button',class:'person',onclick:function () { login({role:'partner',partner:p.id}); }},
          h('span',{class:'avatar','aria-hidden':'true'},p.name.slice(-1)),
          h('span',null,h('strong',null,p.name),h('small',null,'  '+p.id),
            h('span',{class:'jobs'},p.stations.length ? p.stations.map(function (station) {return h('span',null,station);}) : '待完成培训')),
          p.id==='P01' ? h('span',{class:'rec-tag'},'推荐') : null)));
      });
    }
    input.oninput = filter;
    filter(); dlg.showModal(); input.focus();
  }
  function startView() {
    var main = W.page('选择身份');
    W.$('h1',main).classList.add('sr-only');
    function entry(id,icon,title,desc,steps,handler) {
      return h('button',{type:'button',id:id,class:'entry',onclick:handler},
        h('span',{class:'entry-icon'},W.icon(icon)),
        h('span',null,h('strong',null,title),h('span',{class:'entry-text'},desc),W.entryFlow(steps)),W.icon('arrow'));
    }
    main.appendChild(h('div',{class:'welcome'},
      h('div',{class:'welcome-copy'},
        h('div',{class:'eyebrow'},'远程工作台'),
        h('p',{class:'headline'},'欢迎来到', h('br'),h('strong',null,'无界咖啡馆'),h('span',{class:'period','aria-hidden':'true'})),
        h('p',{class:'slogan'},'在不同的地方，一起做好每一杯咖啡。'),
        h('p',{class:'first-hint'},'第一次来？点右上角「新手引导」，一分钟上手。'),
        h('div',{class:'choices'},
          entry('choose','person','我是伙伴','查看班次、上岗计时与收入',['看今天的班','上岗计时','培训解锁','结算收入'],choosePartner),
          entry('manage','store','我是店长','安排班次、管理团队与结算',['排班核验','补缺口','确认下岗','问答查数据'],function () { login({role:'manager'}); }))),
      h('div',{class:'scene','aria-hidden':'true'},h('span',{class:'spark'}),h('span',{class:'spark second'}),
        h('img',{src:'/cafe.png',alt:'',width:1344,height:1168,fetchpriority:'high'}))));
    var lines = {greet:'问候顾客，协助下单',deliver:'沿指定路线送餐到桌',barista:'按配方制作咖啡'};
    main.appendChild(h('section',{class:'stations','aria-label':'可远程操作的机器人岗位'},
      W.state.cafe.stations.map(function (st) {
        return h('div',null,W.robot(st.id),h('div',null,h('strong',null,st.robot),h('span',null,lines[st.id])));
      })));
    W.pageSummary = function () { return '欢迎来到无界咖啡馆。选择伙伴，远程操作迎宾、送餐机器人或吧台机械臂；选择店长，管理排班和结算。按 F2 可以说出身份或伙伴姓名。'; };
  }

  function login(body) {
    W.api('POST', '/api/session', body).then(function () { return W.refreshState(); }).then(function (s) {
      W.applyAssist();
      W.$('.msgbar').hidden = true;
      W.announce('已进入：' + (s.who.role === 'manager' ? '店长' : s.who.name), {silentBar:true});
      location.hash = s.who.role === 'manager' ? '#/schedule' : '#/today';
    }).catch(W.error);
  }

  W.route = function () {
    var who = W.state.who;
    var hash = location.hash || '';
    W.$('.msgbar').hidden = true;
    W.onClock = null;
    clearInterval(W.clockTimer);
    clearInterval(W.timeLineTimer);
    W.closePanels();
    var role = !who || hash === '#/start' ? 'guest' : who.role;
    document.body.dataset.role = role;
    document.body.dataset.view = role === 'guest' ? 'start' : hash.slice(2).split('/')[0];
    W.$('#nav').hidden = role === 'guest';
    if (role === 'guest') setupCommands(role);
    if (W.voice) W.voice.stop();
    var dlg = W.$('#sheet'); if (dlg && dlg.open) dlg.close();
    if (!who) { if (hash !== '#/start') { location.replace('#/start'); } markNav(); return startView(); }
    if (hash === '#/start') { markNav(); return startView(); }
    var parts = hash.slice(2).split('/');
    var route = ROUTES[who.role].find(function (r) { return r.key === parts[0]; });
    if (!route) { location.replace(who.role === 'partner' ? '#/today' : '#/schedule'); return; }
    markNav();
    return Promise.resolve(route.view(parts)).catch(W.error);
  };

  function boot() {
    bindPanels();
    W.applyPrefs();
    W.$$('[data-pref]').forEach(function (b) {
      b.addEventListener('click', function () {
        var k = b.getAttribute('data-pref'), v = b.getAttribute('data-value');
        if (k === 'contrast') v = W.prefs.contrast === 'high' ? 'normal' : 'high';
        var names = { '100': '标准', '150': '大', '200': '特大', high: '已打开高对比', normal: '已关闭高对比' };
        W.setPref(k, v, k === 'font' ? '字号：' + names[v] : names[v]);
      });
    });
    W.$('#btn-read').addEventListener('click', W.readPage);
    W.$('#btn-speak').addEventListener('click', function () {
      W.setPref('speak', W.speakOn() ? 'off' : 'on', W.speakOn() ? '已关闭自动朗读' : '已打开自动朗读');
    });
    W.$('#cmdform').addEventListener('submit', function (e) {
      e.preventDefault();
      var input = W.$('#cmd');
      var v = input.value.trim();
      if (!v) { W.announce('请先输入指令', { assertive: true }); input.focus(); return; }
      input.value = '';
      W.command(v, 'text');
    });
    W.$('#mic').addEventListener('click', function () {
      W.voice.toggle('command');
    });
    if (!W.voice.supported) {
      var mic = W.$('#mic');
      mic.setAttribute('aria-disabled', 'true');
      W.$('#cmd-help').textContent = '这个浏览器不支持语音识别（请用 Edge 或 Chrome）。可以直接在这里打字输入指令，效果相同。';
    }
    W.$('#sheet-close').addEventListener('click', function () { W.$('#sheet').close(); });
    window.addEventListener('hashchange', W.route);
    W.refreshState().then(W.route).catch(W.error);
  }
  document.addEventListener('DOMContentLoaded', boot);
})(window.W);
