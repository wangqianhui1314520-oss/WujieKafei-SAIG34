/* 店长页面：排班与核验、伙伴、人手需求、结算与待确认、排班问答、AI 与演示设置 */
'use strict';
(function (W) {
  var h = W.h;
  var V = W.views = W.views || {};
  var DAY_NAMES = ['周一', '周二', '周三', '周四', '周五', '周六', '周日'];
  var TIER = { direct: '可直接指派', training: '完成培训后可排', caps: '需本人同意加时', near: '时段差一点', busy: '可从别的班调来' };
  var selDay = null;

  function hm2m(t) { var p = t.split(':'); return Number(p[0]) * 60 + Number(p[1]); }
  function lanes(items) {
    var ends = [];
    items.forEach(function (it) {
      var lane = ends.findIndex(function (e) { return e <= it.s; });
      if (lane < 0) { lane = ends.length; ends.push(0); }
      ends[lane] = it.e; it.lane = lane;
    });
    return ends.length;
  }

  // ---------- 排班 ----------
  V.schedule = function (week) {
    week = week || W.schedWeek || 'this';
    W.schedWeek = week;
    return W.api('GET', '/api/schedule?week=' + week).then(function (r) { drawSchedule(r, week); });
  };

  function nowBJ() {
    return new Date(Date.parse(W.state.demo.now) + (Date.now() - W.synced) + 8*3600000).toISOString();
  }
  function drawSchedule(r, week, previous) {
    clearInterval(W.timeLineTimer);
    var rep = r.report;
    var main = W.page('排班 · ' + r.week.text);
    main.appendChild(W.weekToggle(week, [['last', '上周'], ['this', '本周'], ['next', '下周']], function (w) { V.schedule(w); }));
    var actions = h('div',{class:'schedule-actions'}, main.querySelector('.seg'));
    var busy = false;
    if (r.editable) {
      actions.appendChild(h('button', { type: 'button', class: 'primary', onclick: function () {
        W.confirm('按最新的可工作时段、培训和人手需求重新排' + (week === 'next' ? '下周' : '本周') + '的班？' + (week === 'this' ? '已经开始的班不会变。' : ''), { okText: '重新排班' }).then(function (ok) {
          if (!ok || busy) return;
          busy = true;
          return W.api('POST', '/api/schedule/run', { week: week }).then(function (rep2) {
            W.keepFocus = true; drawSchedule(rep2, week, r);
            W.announce('已重新排班：' + rep2.shifts.length + ' 个班次，需求覆盖 ' + W.pct(rep2.report.coverage.rate) + '，缺口 ' + rep2.report.gaps.filter(function (g) { return !g.past; }).length + ' 段。', { auto: true });
          });
        }).catch(function(e) { busy = false; W.error(e); });
      } }, W.icon('schedule'),'重新排班'));
    }
    var generated = h('span', { class: 'meta generated' }, '生成于 ' + (r.generatedAt ? r.generatedAt.slice(5, 16).replace('T', ' ') : '—') + (r.locked ? ' · 保留已开始的班 ' + r.locked + ' 个' : ''));
    main.appendChild(h('div',{class:'schedule-title'},main.querySelector('h1'), actions));
    main.appendChild(h('p', { class: 'lead' }, '先看核验和覆盖率，再看每天的班；有缺口就按人选指派。'));
    var bad = rep.checks.filter(function (x) {return x.ok !== x.total;}).length;
    var future = rep.gaps.filter(function (g) { return !g.past; });
    main.appendChild(W.nextSlot(bad ? { text: '有 ' + bad + ' 项核验未通过，点开「核验详情」看原因。' }
      : future.length ? { text: '还有 ' + future.length + ' 段没排满，缺口清单里有可顶班的人选。', action: { label: '去看缺口', onClick: function () { W.$('#gap-h').focus(); } } }
      : r.stale && r.editable ? { text: '伙伴的时段、培训或需求有变动，点「重新排班」按最新情况重排。' }
      : { text: '核验全部通过，接下来的班都排满了。' }));
    if (r.stale && r.editable) {
      main.appendChild(h('p', { class: 'notice', role: 'note' }, h('span', { 'aria-hidden': 'true' }, '⚠ '), '伙伴的可工作时段、培训或人手需求有变动，这份排班还没按最新情况重排。'));
    }

    // 核验
    var chk = h('details',{class:'checks',open:!!bad || !!rep.problems.length},h('summary',{id:'chk-h'},
      h('span',{class:bad ? 'warn' : 'ok'},W.icon(bad?'alert':'check'),
        bad ? bad+' 项核验未通过' : rep.checks.length+' 项排班核验全部通过'), h('span',{class:'check-more'},'核验详情')));
    var ul = h('ul', { class: 'checklist' });
    rep.checks.forEach(function (c) {
      var ok = c.ok === c.total;
      ul.appendChild(h('li', { class: ok ? 'ok' : 'bad' }, h('span', { class: 'mark', 'aria-hidden': 'true' }, ok ? '✓' : '✗'),
        h('span', null, (ok ? '通过：' : '未通过：') + c.label + ' ' + c.ok + '/' + c.total)));
    });
    ul.appendChild(h('li', { class: future.length ? 'warn' : 'ok' }, h('span', { class: 'mark', 'aria-hidden': 'true' }, future.length ? '!' : '✓'),
      h('span', null, '需求覆盖 ' + W.pct(rep.coverage.rate) + '（' + rep.coverage.coveredHours + ' / ' + rep.coverage.needHours + ' 小时）；' +
        (future.length ? '还有 ' + future.length + ' 段没排满，见下方' : '接下来的班都排满了'))));
    if (rep.fairRange) ul.appendChild(h('li', { class: 'info' }, h('span', { class: 'mark', 'aria-hidden': 'true' }, 'i'),
      h('span', null, '目标工时完成率 ' + W.pct(rep.fairRange[0]) + '–' + W.pct(rep.fairRange[1]) + '（已完成培训的伙伴）')));
    chk.appendChild(ul);
    if (rep.problems.length) {
      chk.appendChild(h('ul', null, rep.problems.map(function (p) { return h('li', null, p.shift + '：' + p.detail); })));
    }
    var gapStat = W.metric('alert','待补缺口',future.length+' 段');
    var gapLink = h('button',{type:'button',class:'metric metric-alert',onclick:function () {
      W.$('#gap-h').focus();
    }},Array.from(gapStat.childNodes));
    main.appendChild(h('div',{class:'metrics overview'},
      W.metric('team','团队伙伴',rep.fairness.length + ' 位'),
      W.metric('schedule','已排班次',r.shifts.length + ' 个'),
      W.metric('demand','需求覆盖',W.pct(rep.coverage.rate)),gapLink));
    if (previous) {
      var before = previous.report;
      var beforeGaps = before.gaps.filter(function (g) {return !g.past;}).length;
      main.appendChild(h('p',{class:'delta',role:'status'},'重排完成　班次 ' + previous.shifts.length + ' → ' + r.shifts.length +
        '　覆盖率 ' + W.pct(before.coverage.rate) + ' → ' + W.pct(rep.coverage.rate) + '　待补缺口 ' + beforeGaps + ' → ' + future.length + ' 段'));
    }
    main.appendChild(chk);

    // 缺口
    var gapSec = W.section('缺口与可顶班人选', { id: 'gap-h', step: 2, focusable: true });
    if (!rep.gaps.length) gapSec.appendChild(h('p', null, '没有缺口。'));
    var gl = h('ol', { class: 'gaps' });
    function gapItem(g) {
      var li = h('li', { class: g.past ? 'past' : '' },
        h('p', null, h('strong', null, g.dayName + ' ' + g.stationName + ' ' + g.startText + '–' + g.endText), ' 缺 ' + g.missing + ' 人', g.past ? '（已过去）' : ''));
      if (!g.past) {
        if (!g.suggestions.length) li.appendChild(h('p', { class: 'meta' }, '暂时没有可顶班的人：这个时段没有在时段内、已培训、还有余量的伙伴。'));
        else li.appendChild(h('ul', null, g.suggestions.map(function (s) {
          return h('li', null, h('span', { class: 'tag tier-' + s.tier }, TIER[s.tier]), ' ', h('strong', null, s.name), '：' + s.text,
            s.tier === 'direct' && r.editable ? h('button', { type: 'button', class: 'btn-small', onclick: function () {
              W.confirm('确认指派' + s.name + '到' + g.dayName + ' ' + g.stationName + ' ' + s.startText + '–' + s.endText + '？').then(function (ok) {
                if (!ok) return;
                return W.api('POST', '/api/schedule/assign', { week: week, day: g.day, station: g.station, start: s.startText, end: s.endText, partner: s.partner }).then(function (res) {
                if (!res.ok) { W.announce(res.message + res.checks.filter(function (c) { return !c.ok; }).map(function (c) { return c.label + '：' + c.detail; }).join('；'), { assertive: true }); return; }
                W.$('#sheet').close(); W.keepFocus = true; return V.schedule(week).then(function () { W.announce(res.message); });
                });
              }).catch(function (e) { W.error(e); });
            } }, '指派 ' + s.startText + '–' + s.endText) : null);
        })));
      }
      return li;
    }
    future.concat(rep.gaps.filter(function (g) {return g.past;})).forEach(function (g) {gl.appendChild(gapItem(g));});
    gapSec.appendChild(gl);
    function showGap(g) {
      W.$('#sheet-title').textContent = '缺口与可顶班人选';
      var body = W.clear(W.$('#sheet-body'));
      body.appendChild(h('ul',{class:'gaps'},gapItem(g)));
      body.appendChild(h('a',{class:'btn',href:'#/team'},W.icon('team'),'查看伙伴与培训'));
      W.$('#sheet').showModal(); W.$('#sheet-close').focus();
    }

    // 每日时间轴
    var tlSec = W.section('每日排班', { id: 'tl-h', step: 1 });
    var tabs = h('div', { class: 'tabs', role: 'tablist', 'aria-label': '选择星期' });
    var panel = h('div', { class: 'tabpanel', role: 'tabpanel', id: 'day-panel', tabindex: '0' });
    if (W.targetDay != null) { selDay = W.targetDay; W.targetDay = null; }
    if (selDay === null) selDay = week === 'this' ? (new Date(nowBJ()).getUTCDay()+6)%7 : 0;
    tlSec.querySelector('h2').appendChild(generated);
    DAY_NAMES.forEach(function (dn, d) {
      var gaps = rep.gaps.filter(function (g) { return g.day === d && !g.past; }).length;
      var date = new Date(r.week.start + 'T00:00:00'); date.setDate(date.getDate() + d);
      var tab = h('button', { type: 'button', role: 'tab', id: 'tab-' + d, 'aria-controls': 'day-panel', 'aria-selected': String(d === selDay), tabindex: d === selDay ? '0' : '-1',
        onclick: function () { selDay = d; select(); } }, dn + ' ' + (date.getMonth() + 1) + '/' + date.getDate(), gaps ? h('span', { class: 'tabnote' }, ' 缺' + gaps + '段') : null);
      tab.addEventListener('keydown', function (e) {
        var k = e.key;
        if (k === 'ArrowRight' || k === 'ArrowLeft' || k === 'Home' || k === 'End') {
          e.preventDefault();
          selDay = k === 'Home' ? 0 : k === 'End' ? 6 : (selDay + (k === 'ArrowRight' ? 1 : 6)) % 7;
          select(); W.$('#tab-' + selDay).focus();
        }
      });
      tabs.appendChild(tab);
    });
    function select() {
      W.$$('[role=tab]', tabs).forEach(function (t, i) { t.setAttribute('aria-selected', String(i === selDay)); t.setAttribute('tabindex', i === selDay ? '0' : '-1'); });
      panel.setAttribute('aria-labelledby', 'tab-' + selDay);
      drawDay(panel, r, selDay, week, showGap);
    }
    tlSec.appendChild(tabs); tlSec.appendChild(panel);
    main.append(tlSec,gapSec);
    select();
    if (W.targetGap) {
      var picked = future.find(function (g) {return [g.day,g.station,g.start,g.end].join(':') === W.targetGap;});
      W.targetGap = null;
      if (picked) showGap(picked);
      else W.announce('排班已更新，该时段已不在待补列表。');
    }

    // 公平
    var fair = W.section('工时与公平', { id: 'fair-h', step: 3 });
    var t = h('table', { class: 'data compact' }, h('caption', null, '每位伙伴本周排班工时（目标与上限均由本人设定）'),
      h('thead', null, h('tr', null, ['伙伴', '可上岗位', '班次', '已排', '目标', '完成率', '每周上限'].map(function (x) { return h('th', { scope: 'col' }, x); }))));
    var tb = h('tbody');
    rep.fairness.forEach(function (f) {
      tb.appendChild(h('tr', null, h('th', { scope: 'row' }, f.name), h('td', null, f.stationNames.join('、') || '培训未完成'),
        h('td', { class: 'num' }, f.shifts), h('td', { class: 'num' }, f.minutes / 60 + ' 小时'), h('td', { class: 'num' }, f.target / 60 + ' 小时'),
        h('td', { class: 'num' }, f.ratio === null ? '—' : W.pct(f.ratio)), h('td', { class: 'num' }, f.weekly / 60 + ' 小时')));
    });
    t.appendChild(tb);
    fair.appendChild(h('div', { class: 'tablewrap', tabindex: '0', role: 'region', 'aria-label': '工时与公平表' }, t));
    main.appendChild(fair);

    W.pageSummary = function () {
      var bad = rep.checks.filter(function (c) { return c.ok !== c.total; });
      return r.week.text + '，共 ' + r.shifts.length + ' 个班次。' + (bad.length ? '有 ' + bad.length + ' 项核验未通过。' : '8 项核验全部通过，每个班次都在本人可工作时段内。') +
        '需求覆盖 ' + W.pct(rep.coverage.rate) + '。' + (future.length ? '还有 ' + future.length + ' 段没排满：' + future.map(function (g) { return g.dayName + g.stationName + g.startText + '–' + g.endText; }).join('；') + '。' : '');
    };
  }

  function drawDay(panel, r, d, week, showGap) {
    W.clear(panel);
    var open = hm2m(r.open), close = hm2m(r.close), slots = (close - open) / 30;
    var axis = h('div', { class: 'tl-axis', 'aria-hidden': 'true' });
    axis.style.setProperty('--slots', slots);
    for (var t = open; t < close; t += 60) {
      var tick = h('span', null, ('0' + t / 60).slice(-2) + ':00');
      tick.style.gridColumn = ((t - open) / 30 + 1) + ' / span 2';
      axis.appendChild(tick);
    }
    panel.appendChild(axis);
    r.stations.forEach(function (st) {
      var items = r.shifts.filter(function (s) { return s.day === d && s.station === st.id; })
        .map(function (s) { return { kind: 'shift', s: s.startMin, e: s.endMin, x: s }; });
      r.report.gaps.filter(function (g) { return g.day === d && g.station === st.id; }).forEach(function (g) {
        for (var k = 0; k < g.missing; k++) items.push({ kind: 'gap', s: g.start, e: g.end, x: g });
      });
      var need = r.need.filter(function (n) { return n.day === d && n.station === st.id; });
      items.sort(function (a, b) { return a.s - b.s || (a.kind === 'gap') - (b.kind === 'gap'); });
      var nl = lanes(items);
      var hid = W.id('st');
      var sec = h('div', { class: 'tl-station station-' + st.id }, h('h3', { id: hid }, st.name,
        h('span', { class: 'meta' }, ' · 需要：' + (need.length ? need.map(function (n) { return W.fmtHM(n.start) + '–' + W.fmtHM(n.end) + ' ' + n.count + ' 人'; }).join('，') : '不需要'))));
      var list = h('ul', { class: 'tl-grid', 'aria-labelledby': hid });
      list.style.setProperty('--slots', slots);
      list.style.setProperty('--lanes', Math.max(1, nl));
      items.forEach(function (it) {
        var li = h('li', { class: 'tl-item ' + it.kind });
        li.style.gridColumn = ((it.s - open) / 30 + 1) + ' / ' + ((it.e - open) / 30 + 1);
        li.style.gridRow = String(it.lane + 1);
        if (it.kind === 'shift') {
          var s = it.x;
          li.appendChild(h('button', { type: 'button', class: 'shift-btn' + (s.valid === false ? ' invalid' : '') + (s.locked ? ' locked' : ''),
            onclick: function () { openShift(s, week, r); } },
            h('span', { class: 'tl-time' }, s.start + '–' + s.end), ' ', h('span', { class: 'tl-name' }, s.partnerName),
            s.manual ? h('span', { class: 'sr-only' }, '（店长调整）') : null, s.locked ? h('span', { class: 'sr-only' }, '（已开始，不再变动）') : null));
        } else {
          var desc = (it.x.past ? '已过去 · ' : '')+ it.x.startText+'–'+it.x.endText+' 缺 '+it.x.missing+' 人';
          li.appendChild(h('button',{type:'button',class:'gap-label','aria-label':st.name+' '+desc+'，查看人选',title:desc,
            onclick:function () { showGap(it.x); }}, W.icon('alert'),h('span',null,desc)));
        }
        list.appendChild(li);
      });
      if (!items.length) list.appendChild(h('li', { class: 'tl-empty' }, '这天这个岗位不需要排人'));
      sec.appendChild(list);
      panel.appendChild(sec);
    });
    clearInterval(W.timeLineTimer);
    function markTime() {
      var now = nowBJ(), date = new Date(r.week.start+'T00:00:00Z');
      date.setUTCDate(date.getUTCDate()+d);
      var minute = hm2m(now.slice(11,16));
      var show = date.toISOString().slice(0,10) === now.slice(0,10) && minute >= open && minute < close;
      panel.classList.toggle('now',show);
      if (show) panel.style.setProperty('--hand',((minute-open)/(close-open)*100)+'%');
    }
    markTime(); W.timeLineTimer = setInterval(markTime,15000);
  }
  W.fmtHM = function (m) { return ('0' + Math.floor(m / 60)).slice(-2) + ':' + ('0' + m % 60).slice(-2); };

  function openShift(s, week, r) {
    var dlg = W.$('#sheet');
    var body = W.clear(W.$('#sheet-body'));
    W.$('#sheet-title').textContent = s.dayName + ' ' + s.dateText + ' · ' + s.stationName + ' ' + s.start + '–' + s.end;
    body.appendChild(h('p', { class: 'lead' }, '当前：' + s.partnerName + (s.manual ? '（店长调整过）' : '') + (s.locked ? '（已开始，不再变动）' : '')));
    var why = h('div', { class: 'why' }, '正在整理排班理由…');
    body.appendChild(h('h3', null, '为什么这样排'));
    body.appendChild(why);
    W.api('GET', '/api/explain?week=' + week + '&shift=' + encodeURIComponent(s.id)).then(function (x) {
      W.clear(why);
      why.appendChild(h('p', null, x.text));
      why.appendChild(h('p', null, W.badge(x.source)));
      why.appendChild(h('details', null, h('summary', null, '依据（程序核对过的事实）'), h('ul', null, x.lines.map(function (l) { return h('li', null, l); }))));
    }).catch(function (e) { why.textContent = e.message; });
    if (s.past) {
      body.appendChild(h('p', { class: 'meta' }, '这个班已经开始或已经过去，不能再换人。'));
    } else if (r.editable && !s.locked) {
      body.appendChild(h('h3', null, '换给别的伙伴'));
      var box = h('div', null, '正在核对每位伙伴…');
      body.appendChild(box);
      W.api('GET', '/api/schedule/options?week=' + week + '&shift=' + encodeURIComponent(s.id)).then(function (o) {
        W.clear(box);
        var okList = o.options.filter(function (x) { return x.ok; });
        var sel = h('select', { id: 'swap-to' }, o.options.map(function (x) {
          return h('option', { value: x.partner }, (x.ok ? '✓ ' : '✗ ') + x.name + (x.ok ? '：8 项核验全部通过' : '：' + x.fails[0]));
        }));
        box.appendChild(h('p', { class: 'meta' }, '可以换的有 ' + okList.length + ' 位（排在前面）。不通过的也列出来并写明原因，选了也不会保存。'));
        box.appendChild(h('label', { for: 'swap-to' }, '换给'));
        box.appendChild(sel);
        var res = h('div', { role: 'status', 'aria-live': 'polite', class: 'result' });
        box.appendChild(h('div', { class: 'row' }, h('button', { type: 'button', class: 'primary', onclick: function () {
          W.api('POST', '/api/schedule/swap', { week: week, shift: s.id, partner: sel.value }).then(function (x) {
            if (!x.ok) {
              var fails = x.checks.filter(function (c) { return !c.ok; });
              W.clear(res);
              res.appendChild(h('p', { class: 'notice' }, x.message));
              res.appendChild(h('ul', null, fails.map(function (c) { return h('li', null, '✗ ' + c.label + '：' + c.detail); })));
              W.announce(x.message + fails.map(function (c) { return c.label + '：' + c.detail; }).join('；'), { assertive: true });
              return;
            }
            dlg.close(); W.keepFocus = true;
            return V.schedule(week).then(function () { W.announce(x.message); });
          }).catch(W.error);
        } }, '确认换班')));
        box.appendChild(res);
      }).catch(function (e) { box.textContent = e.message; });
    }
    dlg.showModal();
    W.$('#sheet-close').focus();
  }

  // ---------- 伙伴 ----------
  V.team = function () {
    return W.api('GET', '/api/partners').then(function (r) {
      var main = W.page('伙伴（20 位，均为虚构）', { lead: '「工作辅助偏好」由伙伴本人选择，只有本人和排班员能看到；系统不记录任何健康或身体信息。' });
      var t = h('table', { class: 'data' }, h('caption', null, '伙伴名单'),
        h('thead', null, h('tr', null, ['伙伴', '可工作时段', '可上岗位', '本周已排 / 目标 / 上限', '工作辅助偏好', '培训', ''].map(function (x) { return h('th', { scope: 'col' }, x); }))));
      var tb = h('tbody');
      r.partners.forEach(function (p) {
        var done = p.courses.filter(function (c) { return c.status === 'done'; }).length;
        tb.appendChild(h('tr', null,
          h('th', { scope: 'row' }, p.name, h('span', { class: 'meta' }, ' ' + p.id)),
          h('td', null, p.availabilityText),
          h('td', null, p.stations.join('、') || '完成培训后解锁'),
          h('td', null, p.weekHours + ' / ' + p.targetH + ' / ' + p.weeklyMaxH + ' 小时'),
          h('td', null, p.assist.join('、') || '未设置'),
          h('td', null, done + '/5' + (p.courses.some(function (c) { return c.status === 'started'; }) ? '（有课程学习中）' : '')),
          h('td', null, h('button', { type: 'button', class: 'btn-small', onclick: function () { editPartner(p); } }, '代为修改时段'))));
      });
      t.appendChild(tb);
      main.appendChild(h('div', { class: 'tablewrap', tabindex: '0', role: 'region', 'aria-label': '伙伴名单' }, t));
      W.pageSummary = function () { return '伙伴名单，共 ' + r.partners.length + ' 位虚构伙伴。'; };
    });
  };

  function editPartner(p) {
    var dlg = W.$('#sheet');
    var body = W.clear(W.$('#sheet-body'));
    W.$('#sheet-title').textContent = '代为修改：' + p.name + ' 的可工作时段';
    body.appendChild(h('p', { class: 'notice' }, '可工作时段由伙伴本人决定。代为修改前，请先征得本人同意。'));
    var ed = W.availEditor(p.availability, null);
    body.appendChild(ed);
    var cid = W.id('consent');
    var consent = h('input', { type: 'checkbox', id: cid });
    body.appendChild(h('div', { class: 'opt' }, consent, h('label', { for: cid }, '已征得 ' + p.name + ' 本人同意')));
    body.appendChild(h('button', { type: 'button', class: 'primary', onclick: function () {
      if (!consent.checked) { W.announce('请先勾选“已征得本人同意”。', { assertive: true }); consent.focus(); return; }
      W.api('PUT', '/api/availability?partner=' + p.id, { availability: ed.value().availability, confirmed: true, consent: true }).then(function (x) {
        dlg.close(); W.keepFocus = true; return V.team().then(function () { W.announce(x.message); });
      }).catch(W.error);
    } }, '保存'));
    dlg.showModal();
    W.$('#sheet-close').focus();
  }

  // ---------- 人手需求 ----------
  V.demand = function () {
    return W.api('GET', '/api/demand').then(function (r) {
      var main = W.page('人手需求', { lead: '每个岗位在哪些天、哪些时间需要几位伙伴。营业时间 ' + r.open + '–' + r.close + '，按半小时设置。保存后到「排班」页重新排班生效。' });
      var rows = JSON.parse(JSON.stringify(r.demand));
      var wrap = h('div');
      var HALF = [];
      for (var m = hm2m(r.open); m <= hm2m(r.close); m += 30) HALF.push(W.fmtHM(m));
      function draw() {
        W.clear(wrap);
        var t = h('table', { class: 'data compact' }, h('caption', null, '需求表（共 ' + rows.length + ' 行）'),
          h('thead', null, h('tr', null, ['说明', '岗位', '日期', '开始', '结束', '人数', ''].map(function (x) { return h('th', { scope: 'col' }, x); }))));
        var tb = h('tbody');
        rows.forEach(function (row, i) {
          var n = i + 1;
          var st = h('select', { 'aria-label': '第 ' + n + ' 行岗位', onchange: function (e) { row.station = e.target.value; } },
            r.stations.map(function (s) { return h('option', { value: s.id, selected: s.id === row.station }, s.name); }));
          var days = h('div', { class: 'daypick', role: 'group', 'aria-label': '第 ' + n + ' 行日期' }, DAY_NAMES.map(function (dn, d) {
            var id = W.id('dd');
            var cb = h('input', { type: 'checkbox', id: id, checked: row.days.indexOf(d) >= 0, onchange: function (e) {
              row.days = row.days.filter(function (x) { return x !== d; }); if (e.target.checked) row.days.push(d); row.days.sort();
            } });
            return h('span', { class: 'dd' }, cb, h('label', { for: id }, dn.slice(1)));
          }));
          var mk = function (key, label) {
            return h('select', { 'aria-label': '第 ' + n + ' 行' + label, onchange: function (e) { row[key] = e.target.value; } },
              HALF.map(function (x) { return h('option', { value: x, selected: x === row[key] }, x); }));
          };
          var cnt = h('select', { 'aria-label': '第 ' + n + ' 行人数', onchange: function (e) { row.count = Number(e.target.value); } },
            [1, 2, 3].map(function (c) { return h('option', { value: c, selected: c === row.count }, c + ' 人'); }));
          tb.appendChild(h('tr', null,
            h('td', null, h('input', { type: 'text', value: row.label || '', 'aria-label': '第 ' + n + ' 行说明', maxlength: '20', oninput: function (e) { row.label = e.target.value; } })),
            h('td', null, st), h('td', null, days), h('td', null, mk('start', '开始')), h('td', null, mk('end', '结束')), h('td', null, cnt),
            h('td', null, h('button', { type: 'button', class: 'btn-small', onclick: function () { rows.splice(i, 1); draw(); W.announce('已删除第 ' + n + ' 行'); } }, '删除第 ' + n + ' 行'))));
        });
        t.appendChild(tb);
        wrap.appendChild(h('div', { class: 'tablewrap', tabindex: '0', role: 'region', 'aria-label': '需求表' }, t));
      }
      draw();
      main.appendChild(wrap);
      main.appendChild(h('div', { class: 'row' },
        h('button', { type: 'button', onclick: function () { rows.push({ station: 'greet', days: [5, 6], start: '12:00', end: '14:00', count: 1, label: '新需求' }); draw(); W.announce('已添加一行，在表格最后'); } }, '添加一行'),
        h('button', { type: 'button', class: 'primary', onclick: function () {
          W.api('PUT', '/api/demand', { demand: rows }).then(function () {
            W.keepFocus = true; return V.demand().then(function () { W.announce('需求已保存。到「排班」页点「重新排班」后生效。'); });
          }).catch(W.error);
        } }, '保存需求')));
    });
  };

  // ---------- 结算 ----------
  V.payroll = function (week) {
    week = week || 'this';
    return Promise.all([W.api('GET', '/api/team-pay?week=' + week), W.api('GET', '/api/pending')]).then(function (res) {
      var r = res[0], pend = res[1].pending;
      var main = W.page('结算 · ' + r.week.text, {
        lead: '先确认忘记下岗的记录，再看每位伙伴的逐行结算。',
        next: pend.length ? { text: '有 ' + pend.length + ' 段忘记下岗待确认，填实际下岗时间后才计薪。', action: { label: '去确认', onClick: function () {
          var x = W.$('.pendform input[type=time]'); if (x) x.focus();
        } } } : null
      });
      main.appendChild(W.weekToggle(week, [['last', '上周'], ['this', '本周']], function (w) { V.payroll(w); }));
      var pc = W.section('待确认（忘记下岗）' + (pend.length ? ' · ' + pend.length + ' 段' : ''), { id: 'pend-h' });
      if (!pend.length) pc.appendChild(h('p', null, '没有待确认的记录。'));
      pend.forEach(function (p) {
        var id = W.id('end'), nid = W.id('note');
        var end = h('input', { id: id, type: 'time', value: p.plannedEnd || '', step: '60', required: true });
        var note = h('input', { id: nid, type: 'text', maxlength: '60', placeholder: '例如：本人说明 21:00 已下岗' });
        var f = h('form', { class: 'pendform' },
          h('p', null, h('strong', null, p.name), '：' + p.dateText + ' ' + p.start + ' 上岗，没有下岗记录' + (p.plannedEnd ? '（当天排班到 ' + p.plannedEnd + '）' : '') + '。确认前不计薪。'),
          h('div', { class: 'row' }, h('label', { for: id }, '实际下岗时间'), end, h('label', { for: nid }, '说明'), note,
            h('button', { type: 'submit', class: 'primary' }, '确认并计入')));
        f.addEventListener('submit', function (e) {
          e.preventDefault();
          W.api('POST', '/api/pending/' + p.id + '/resolve', { end: end.value, note: note.value }).then(function (x) {
            W.keepFocus = true; return V.payroll(week).then(function () { W.announce(x.message); });
          }).catch(W.error);
        });
        pc.appendChild(f);
      });
      main.appendChild(pc);

      main.appendChild(h('p', { class: 'bignum' }, r.total, h('span', { class: 'unit' }, ' 元 · 全部伙伴合计（已计入）')));
      var t = h('table', { class: 'data compact' }, h('caption', null, '每位伙伴的结算（点「明细」看逐行计算）'),
        h('thead', null, h('tr', null, ['伙伴', '计薪时长', '其中培训', '金额（元）', '待确认', ''].map(function (x) { return h('th', { scope: 'col' }, x); }))));
      var tb = h('tbody');
      var detail = h('div', { id: 'pay-detail' });
      r.rows.forEach(function (st) {
        tb.appendChild(h('tr', null, h('th', { scope: 'row' }, st.name), h('td', null, W.dur(st.totals.minutes)), h('td', null, st.totals.trainingMinutes + ' 分'),
          h('td', { class: 'num' }, st.totals.amount), h('td', null, st.totals.pending ? st.totals.pending + ' 段' : '—'),
          h('td', null, h('button', { type: 'button', class: 'btn-small', onclick: function () {
            W.clear(detail).appendChild(W.payTable(st, st.name + ' · ' + r.week.text + ' 逐行明细'));
            detail.appendChild(h('p', null, h('a', { class: 'btn', href: '/api/pay.csv?week=' + week + '&partner=' + st.partner, download: '' }, '导出 ' + st.name + ' 的 CSV')));
            var cap = detail.querySelector('.tablewrap'); if (cap) cap.focus();
          } }, '明细'))));
      });
      t.appendChild(tb);
      main.appendChild(h('div', { class: 'tablewrap', tabindex: '0', role: 'region', 'aria-label': '团队结算表' }, t));
      main.appendChild(h('p', null, h('a', { class: 'btn', href: '/api/pay.csv?week=' + week + '&partner=all', download: '' }, '导出全部伙伴 CSV')));
      main.appendChild(detail);
      main.appendChild(h('section', { class: 'card', 'aria-labelledby': 'rules-h2' }, h('h2', { id: 'rules-h2' }, '结算规则'), h('ol', null, r.rules.map(function (x) { return h('li', null, x); }))));
      W.pageSummary = function () { return r.week.text + '，全部伙伴合计 ' + r.total + ' 元。待确认 ' + pend.length + ' 段。'; };
    });
  };

  // ---------- 问答 ----------
  var EXAMPLES = ['周二下午谁能顶迎宾？', '周日晚上谁能顶吧台？', '今天谁在班？', '本周哪些班没排满？', '谁还没完成吧台的培训？', '林小禾这周排了多少小时？', '王安然本周收入多少？'];
  V.ask = function () {
    var main = W.page('排班问答');
    main.appendChild(h('section',{class:'ask-welcome'},W.robot('greet'),
      h('div',null,h('h2',null,'你好，我是小界'),h('p',null,'问我谁能顶班、哪里缺人，或查一查伙伴的培训和工时。答案以排班记录为准。'))));
    var ta = h('input', { type: 'text', id: 'q', maxlength: '200', autocomplete: 'off' });
    var mic = h('button', { type: 'button', class: 'mic', 'aria-pressed': 'false', 'data-idle': '说出问题', onclick: function () { W.voice.toggle('dictation', ta); } },
      W.icon('mic'), h('span', { class: 'mic-label' }, '说出问题'));
    var out = h('section', { class: 'card answer', 'aria-labelledby': 'ans-h', hidden: true }, h('h2', { id: 'ans-h' }, '回答'));
    var form = h('form', { class: 'askform' }, h('label', { for: 'q' }, '问题'), h('div', { class: 'row' }, ta, mic, h('button', { type: 'submit', class: 'primary' }, '提问')));
    var questionId = 0;
    function ask(text) {
      var current = ++questionId;
      ta.value = text;
      out.hidden = false;
      W.clear(out).appendChild(h('h2', { id: 'ans-h' }, '回答'));
      out.appendChild(h('p', null, '正在查数据…'));
      W.api('POST', '/api/ask', { question: text }).then(function (r) {
        if (!out.isConnected || current !== questionId) return;
        W.clear(out).appendChild(h('h2', { id: 'ans-h' }, '回答'));
        var q = r.query;
        out.appendChild(h('p', { class: 'meta' }, '理解为：' + [q.type, q.days.join('、'), q.time, q.station, q.partner].filter(Boolean).join(' · ') + ' ', W.badge(r.source.parse, '理解问题')));
        out.appendChild(h('p', { class: 'lead', id: 'answer-text' }, r.answer));
        out.appendChild(h('p', null, W.badge(r.source.answer, '组织回答')));
        if (q.type === '谁能顶班' || q.type === '哪些班没排满') {
          var cards = h('div', {class:'suggested'});
          out.appendChild(cards);
          W.api('GET','/api/schedule?week=this').then(function (schedule) {
            if (!cards.isConnected) return;
            var range = (q.time || '00:00–24:00').split('–');
            var today = (new Date(nowBJ()).getUTCDay()+6)%7;
            var gaps = schedule.report.gaps.filter(function (g) {
              var dayMatch = q.days.length ? q.days.includes(g.dayName) : q.type === '哪些班没排满' || g.day === today;
              return !g.past && dayMatch && (!q.station || q.station === g.stationName) &&
                g.startText < range[1] && g.endText > range[0];
            });
            gaps.forEach(function (g) {
              cards.appendChild(h('div',{class:'suggestion'},
                h('strong',null,g.dayName+' · '+g.stationName+' '+g.startText+'–'+g.endText+' · 缺 '+g.missing+' 人'),
                g.suggestions.length ? h('ul',null,g.suggestions.map(function (x) {
                  return h('li',null,TIER[x.tier]+' · '+x.name+'：'+x.text);
                })) : h('p',null,'暂无符合条件的人选'),
                h('a',{href:'#/schedule',class:'btn',onclick:function () {
                  W.schedWeek='this'; W.targetDay=g.day; W.targetGap=[g.day,g.station,g.start,g.end].join(':');
                }},'处理此缺口',W.icon('arrow'))));
            });
          }).catch(function (err) { if (cards.isConnected) W.error(err); });
        }
        if (q.type !== '暂不支持') {
          var target = {'培训进度':'team','本周收入':'payroll','本周工时':'team'}[q.type] || 'schedule';
          var label = {team:'查看伙伴与培训',payroll:'查看结算',schedule:'查看当日排班与缺口'}[target];
          out.appendChild(h('a',{class:'btn',href:'#/'+target,onclick:function () {
            if (target === 'schedule') {
              W.schedWeek = 'this';
              W.targetDay = q.days.length ? DAY_NAMES.indexOf(q.days[0]) : (new Date(nowBJ()).getUTCDay()+6)%7;
            }
          }},label,W.icon('arrow')));
        }
        if (r.facts.length) out.appendChild(h('details', { open: true }, h('summary', null, '依据（程序从数据里算出，共 ' + r.facts.length + ' 条）'),
          h('ul', null, r.facts.map(function (f) { return h('li', null, f); }))));
        W.announce(r.answer, { auto: true, silentBar: true });
        if (out.getBoundingClientRect().top > innerHeight * 0.65) out.scrollIntoView({block:'start'});
        if (W.lastVia === 'voice') W.speak(r.answer);
        W.pageSummary = function () { return r.answer; };
      }).catch(W.error);
    }
    form.addEventListener('submit', function (e) { e.preventDefault(); var v = ta.value.trim(); if (v.length >= 2) { W.lastVia = 'text'; ask(v); } else W.announce('请输入问题', { assertive: true }); });
    main.appendChild(form);
    main.appendChild(h('div', { class: 'examples', role: 'group', 'aria-label': '示例问题' }, EXAMPLES.map(function (x) {
      return h('button', { type: 'button', class: 'chip', onclick: function () { W.lastVia = 'text'; ask(x); } }, x);
    })));
    main.appendChild(out);
    if (W.pendingQuestion) { var pq = W.pendingQuestion; W.pendingQuestion = null; ask(pq); }
  };

  // ---------- 店长设置：AI 与演示 ----------
  V.managerSettings = function (main) {
    var sec = W.section('云端 AI', { id: 'ai-h' });
    var info = h('p', { class: 'meta' });
    var sw = h('button', { type: 'button', role: 'switch', class: 'switch', 'aria-checked': 'false', id: 'ai-switch' }, h('span', { class: 'switch-label' }, ''));
    function show(s) {
      sw.setAttribute('aria-checked', String(s.enabled));
      sw.querySelector('.switch-label').textContent = s.enabled ? 'AI 已开启' : 'AI 已关闭';
      info.textContent = (s.configured ? '主模型 ' + s.model + '，备用 ' + s.fallbacks.join('、') : '没有配置密钥（运行「配置AI.cmd」）') +
        '。本次运行：请求 ' + s.requests + ' 次，成功 ' + s.ok + ' 次' + (s.lastMs ? '，最近一次 ' + s.lastMs + ' 毫秒' : '') + (s.lastError ? '，最近错误：' + s.lastError : '') + '。';
      W.state.ai = s; if (W.drawAiChip) W.drawAiChip();
    }
    sw.addEventListener('click', function () {
      W.api('POST', '/api/ai', { enabled: sw.getAttribute('aria-checked') !== 'true' }).then(function (s) {
        show(s); W.announce(s.enabled ? 'AI 已开启' : 'AI 已关闭，全部由规则完成');
      }).catch(W.error);
    });
    sec.appendChild(h('p', null, 'AI 只做四件事：把口语时段整理成表、理解清单外的指令、把排班理由说成人话、理解并回答店长的问题。排班和工资始终由规则计算；AI 的回答若出现事实之外的数字会被拒用并改由规则回答。'));
    sec.appendChild(sw); sec.appendChild(info);
    W.api('GET', '/api/ai').then(show).catch(function () {});
    main.appendChild(sec);

    var demo = W.section('演示数据', { id: 'demo-h' });
    demo.appendChild(h('p', null, '演示时钟可在页面底部快进。恢复演示数据会清空所有改动，重新生成 20 位虚构伙伴上周和本周的排班与计时记录。'));
    demo.appendChild(h('button', { type: 'button', class: 'danger', onclick: function () {
      W.confirm('恢复演示数据？所有改动（时段、培训、计时、排班）都会清空。', { okText: '恢复演示数据' }).then(function (ok) {
        if (!ok) return;
        return W.api('POST', '/api/demo/reset').then(function (x) { W.announce(x.message); return W.refreshState(); });
      }).catch(W.error);
    } }, '恢复演示数据'));
    main.appendChild(demo);
  };
})(window.W);
