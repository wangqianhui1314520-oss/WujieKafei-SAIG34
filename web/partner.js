/* 伙伴页面：今天、我的排班、培训打卡、结算单、可工作时段、辅助设置 */
'use strict';
(function (W) {
  var h = W.h;
  var DAYS = ['mon', 'tue', 'wed', 'thu', 'fri', 'sat', 'sun'];
  var DAY_NAMES = ['周一', '周二', '周三', '周四', '周五', '周六', '周日'];
  var V = W.views = W.views || {};

  function card(title, id) {
    return W.section(title, { id: W.id(id || 'c') });
  }

  // 今天页的「下一步」：只说现在该做什么，动作只跳转页面，不直接触发计时
  function nextForToday(me) {
    var c = me.clock;
    var shift = me.today.shifts.find(function (s) { return s.end > c.nowText; });
    if (c.pending.length) return { text: '有 ' + c.pending.length + ' 段缺少下岗记录，等店长确认后才计薪。', action: { label: '查看结算单', href: '#/pay' } };
    if (c.state === 'break') return { text: '休息中。继续工作点「结束休息」；带薪休息还剩多少见下方。' };
    if (c.state !== 'off') return { text: '正在计时。休息点「开始休息」，下班点「下岗」（会先确认）。' };
    if (shift && shift.start <= c.nowText) return { text: '现在在班次内：点「开始上岗」开始计时。' };
    if (shift) return { text: '下一班 ' + shift.start + ' 开始（' + shift.stationName + '）。现在上岗也照常计薪。' };
    if (me.next) return { text: '今天没有班了。下一班：' + me.next.dayName + ' ' + me.next.dateText + ' ' + me.next.start + ' ' + me.next.stationName + '。', action: { label: '查看排班', href: '#/shifts' } };
    return { text: '今天没有排班。想多排班，可以去「可工作时段」补充时段。', action: { label: '填写时段', href: '#/availability' } };
  }

  // ---------- 为什么排我这个班 ----------
  W.whyButton = function (shift, week) {
    var box = h('div', { class: 'why', id: W.id('why'), hidden: true });
    var btn = h('button', { class: 'btn-link', type: 'button', 'aria-expanded': 'false', 'aria-controls': box.id,
      onclick: function () {
        var open = btn.getAttribute('aria-expanded') === 'true';
        btn.setAttribute('aria-expanded', String(!open));
        box.hidden = open;
        if (open || box.getAttribute('data-loaded')) return;
        box.textContent = '正在整理排班理由…';
        W.api('GET', '/api/explain?week=' + (week || 'this') + '&shift=' + encodeURIComponent(shift.id)).then(function (r) {
          W.clear(box);
          box.setAttribute('data-loaded', '1');
          box.appendChild(h('p', { class: 'why-text' }, r.text));
          box.appendChild(h('p', { class: 'why-src' }, W.badge(r.source, '说明文字')));
          var det = h('details', null, h('summary', null, '依据（程序核对过的事实）'),
            h('ul', null, r.lines.map(function (x) { return h('li', null, x); })));
          box.appendChild(det);
          W.announce(r.text, { auto: true });
        }).catch(function (e) { box.textContent = e.message; });
      } }, '为什么排我这个班');
    return h('div', { class: 'why-wrap' }, btn, box);
  };

  function shiftItem(s, week) {
    return h('li', { class: 'shift-item' },
      h('p', { class: 'shift-line' },
        h('strong', null, s.dayName + ' ' + s.dateText), ' · ', s.stationName, ' · ',
        h('span', { class: 'nowrap' }, s.start + '–' + s.end), '（' + s.hours + ' 小时）',
        s.manual ? h('span', { class: 'tag' }, '店长调整') : null),
      W.whyButton(s, week));
  }

  // ---------- 今天：本地只插值显示，计薪和休息秒数均由服务端核定 ----------
  V.today = function () {
    return W.api('GET', '/api/me').then(function (me) {
      if (location.hash !== '#/today') return;
      var hour = Number(me.clock.nowText.slice(0,2));
      var main = W.page((hour < 6 ? '夜深了' : hour < 12 ? '早上好' : hour < 18 ? '下午好' : '晚上好') + '，' + me.profile.name,
        { lead: '你在家远程操作店里的机器人。计时和工资以服务器时间为准。' });
      var nowText = h('span', null);
      main.append(h('p',{class:'date-line'}, W.icon('schedule'), me.today.date, nowText));
      var nextSlot = W.nextSlot(nextForToday(me));
      var hero = h('section', {class:'clockcard', 'aria-labelledby':'job'});
      var state = h('span',{class:'clock-state',id:'clock-state'});
      var job = h('h2',{id:'job'}), period = h('p',{class:'period-text'});
      var timer = h('div',{class:'elapsed',role:'timer','aria-label':'本次上岗时长（含休息）','aria-live':'off'});
      var rest = h('span',{class:'rest-text'}), details = h('p',{class:'clock-hint'});
      var btns = h('div',{class:'bigbtns',role:'group','aria-label':'计时按钮'});
      var art = h('div',{class:'clock-art','aria-hidden':'true'});
      var pend = h('div'), stats = h('div',{class:'metrics'});
      var label = h('span');
      hero.append(h('div',{class:'clock-content'}, h('div',{class:'job-caption'},label,state),job,period,timer,btns,
        h('div',{class:'clock-meta'},rest,details)),art);
      main.append(nextSlot, hero, pend, stats);
      var todayCard = card('今天的班','today');
      todayCard.querySelector('h2').appendChild(h('a',{class:'see-all',href:'#/shifts'},'查看排班',W.icon('arrow')));
      if (me.today.shifts.length) todayCard.appendChild(h('ul',{class:'plain'},me.today.shifts.map(function (s) { return shiftItem(s,'this'); })));
      else todayCard.appendChild(h('p',null,'今天没有排班。'));
      if (me.next && me.next.date !== me.clock.now.slice(0,10)) {
        todayCard.appendChild(h('p',{class:'next-shift'},'下一班　',me.next.dayName + ' ' + me.next.dateText + ' · ' + me.next.stationName + ' · ' + me.next.start + '–' + me.next.end));
      }
      var help = h('aside',{class:'helper'}, W.robot('greet'),h('h2',null,'小界 · 语音助手'),
        h('p',null,'按 F2 说「今天的班」或「本周收入」，也可以用文字输入。'),
        h('button',{type:'button',onclick:function () { W.$('#open-voice').click(); }},W.icon('mic'),'打开助手'));
      main.appendChild(h('div',{class:'below-clock'},todayCard,help));

      function summary() {
        var p = me.pay, c = me.courses;
        var active = stats.contains(document.activeElement) ? Array.from(stats.children).indexOf(document.activeElement) : -1;
        stats.replaceChildren(
          W.metric('pay','本周已计收入','¥' + p.amount,p.pending ? '另有 ' + p.pending + ' 段待确认' : p.open ? '当前这段下岗后计入' : '时薪 ¥' + me.profile.wage, '#/pay'),
          W.metric('time','本周计薪时长',W.dur(p.minutes),'含培训 ' + p.trainingMinutes + ' 分钟','#/pay'),
          W.metric('training','培训进度',c.done + ' / ' + c.total,c.next ? '下一门 · ' + c.next.title : '全部课程已完成','#/training'));
        if (active >= 0) stats.children[active].focus({preventScroll:true});
      }
      function fmt(sec) {
        return [Math.floor(sec/3600),Math.floor(sec/60)%60,sec%60].map(function (x) {return String(x).padStart(2,'0');}).join(':');
      }
      var synced, revision = 0, fetching = false, retryAt = 0;
      function tick() {
        var c = me.clock;
        var delta = Math.max(0,Math.floor((Date.now()-synced)/1000));
        var time = new Date(Date.parse(c.now)+delta*1000+8*3600000).toISOString().slice(11,16);
        nowText.textContent = '服务器时间 ' + time;
        if (c.state !== 'off') {
          timer.textContent = fmt(Math.max(0,(Date.parse(c.now)-Date.parse(c.sinceIso))/1000 + delta));
          var left = Math.max(0,me.paidBreak*60 - c.breakSeconds - (c.state === 'break' ? delta : 0));
          rest.textContent = left ? '带薪休息剩余 ' + fmt(left).slice(3) : '带薪休息已用完，超出部分不计薪';
        }
        if (delta >= 30 && !fetching && !document.hidden && Date.now() >= retryAt) refresh();
      }
      function refresh() {
        var v = ++revision;
        fetching = true;
        W.api('GET','/api/me').then(function (fresh) {
          if (v !== revision || !hero.isConnected) return;
          if (fresh.today.date !== me.today.date || JSON.stringify(fresh.today.shifts) !== JSON.stringify(me.today.shifts)) {
            return W.route();
          }
          var changed = fresh.clock.state !== me.clock.state ||
            fresh.clock.workedMin !== me.clock.workedMin ||
            fresh.today.shifts.some(function (s) {
              return (s.start > me.clock.nowText) !== (s.start > fresh.clock.nowText) ||
                     (s.end > me.clock.nowText) !== (s.end > fresh.clock.nowText);
            });
          var previousPay = me.pay;
          me = fresh; synced = Date.now();
          if (changed) render(false);
          else { tick(); if (JSON.stringify(previousPay) !== JSON.stringify(me.pay)) summary(); }
        }).catch(function (e) { retryAt = Date.now() + 30000; if (hero.isConnected) W.error(e); })
          .finally(function () { fetching = false; });
      }
      function render(focus) {
        W.setNext(nextSlot, nextForToday(me));
        var focusedAction = btns.contains(document.activeElement) && document.activeElement.dataset.action;
        var c = me.clock, off = c.state === 'off', paused = c.state === 'break';
        var shift = me.today.shifts.find(function (s) { return s.end > c.nowText; });
        var inShift = shift && shift.start <= c.nowText;
        hero.dataset.state = c.state;
        state.textContent = off ? '未上岗' : paused ? '休息中' : '上岗中';
        label.textContent = inShift ? '当前班次' : off && shift ? '即将开始' : '今日工作';
        job.textContent = inShift || (off && shift) ? shift.stationName : !off ? '当前无排班' : me.today.shifts.length ? '今日班次已结束' : '今天没有排班';
        period.textContent = inShift || (off && shift) ? shift.start + ' – ' + shift.end + '　·　' + shift.hours + ' 小时' :
          me.next ? '下一班 · ' + me.next.dayName + ' ' + me.next.dateText + ' ' + me.next.start + ' ' + me.next.stationName : '暂无后续班次';
        art.replaceChildren(W.robot((inShift || off) && shift ? shift.station : 'greet'));
        timer.hidden = off;
        details.textContent = off ? (!inShift ? '现在不在班次内，上岗仍照常计薪。' : '') :
          '上岗 ' + c.since + (paused ? ' · 休息开始 ' + c.breakSince : '') + ' · 已计薪 ' + W.dur(c.workedMin);
        if (off) rest.textContent = '每段上岗累计休息的前 ' + me.paidBreak + ' 分钟照常计薪';
        W.clear(btns);
        function action(type,icon,title) {
          btns.appendChild(h('button',{type:'button',class:'big '+(type === 'out' ? 'end' : 'start'), 'data-action':type,
            onclick:function () { W.clockAction(type,'button'); }}, W.icon(icon),title));
        }
        if (off) action('in','play','开始上岗');
        else {
          if (paused) action('break_end','play','结束休息');
          else action('break_start','pause','开始休息');
          action('out','stop','下岗');
        }
        W.clear(pend);
        c.pending.forEach(function (p) {
          pend.appendChild(h('p',{class:'notice'},p.date + ' ' + p.start + ' 缺少下岗记录，待店长确认后计薪。'));
        });
        synced = Date.now(); tick(); summary();
        if (focus || focusedAction) {
          var restore = !focus && btns.querySelector('[data-action="' + focusedAction + '"]');
          (restore || btns.querySelector('button')).focus({preventScroll:!focus});
        }
      }
      render(false);
      W.clockTimer = setInterval(tick,1000);
      W.onClock = function (c) { me.clock = c; render(true); refresh(); };
      W.pageSummary = function () {
        return W.describe('status',me) + W.describe('today_shift',me) + W.describe('week_pay',me) +
          '培训已完成 ' + me.courses.done + ' 门，共 ' + me.courses.total + ' 门。';
      };
    });
  };

  // ---------- 我的排班 ----------
  V.shifts = function (week) {
    week = week || 'this';
    return W.api('GET', '/api/my/shifts?week=' + week).then(function (r) {
      var total = r.shifts.reduce(function (s, x) { return s + x.hours; }, 0);
      var main = W.page('我的排班 · ' + r.week.text, r.shifts.length
        ? { lead: '共 ' + r.shifts.length + ' 个班，' + total + ' 小时。每个班都在你填写的可工作时段之内。' }
        : week === 'next'
          ? { lead: '下周还没有排班。店长排好后，这里会显示你的班次。' }
          : { lead: '这一周没有排班。', next: { text: '排班只排在你填写的时段内。时段太少，可以去补充。', action: { label: '填写时段', href: '#/availability' } } });
      main.appendChild(weekToggle(week, [['this', '本周'], ['next', '下周']], function (w) { V.shifts(w); }));
      if (!r.shifts.length) return;
      main.appendChild(h('ul', { class: 'plain cards' }, r.shifts.map(function (s) { return shiftItem(s, week); })));
      W.pageSummary = function () {
        return r.week.text + '，共 ' + r.shifts.length + ' 个班：' + r.shifts.map(function (s) { return s.dayName + ' ' + s.stationName + ' ' + s.start + '–' + s.end; }).join('；');
      };
    });
  };

  function weekToggle(cur, opts, cb) {
    return h('div', { class: 'seg', role: 'group', 'aria-label': '选择周' }, opts.map(function (o) {
      return h('button', { type: 'button', 'aria-pressed': String(cur === o[0]), onclick: function () { cb(o[0]); } }, o[1]);
    }));
  }
  W.weekToggle = weekToggle;

  // ---------- 培训 ----------
  V.training = function () {
    return Promise.all([W.api('GET','/api/courses'),W.api('GET','/api/me')]).then(function (data) {
      var r = data[0], me = data[1], nx = me.courses.next;
      var main = W.page('培训打卡', {
        lead: '已完成 ' + me.courses.done + ' / ' + me.courses.total + ' 门。完成课程后按标准时长计薪，每门只计一次。',
        next: nx ? { text: '下一门：' + nx.title + '。完成后解锁对应岗位。', action: { label: '去学习', href: '#/training/' + nx.id } }
          : { text: '全部课程已完成，岗位都已解锁。' }
      });
      main.appendChild(h('section',{class:'learning-map','aria-label':'岗位学习地图'}, r.stations.map(function (s,i) {
        var pending = s.courses.filter(function (t) { return !r.courses.some(function (c) {return c.title === t && c.status === 'done';}); });
        return h('div',null,W.robot(W.state.cafe.stations[i].id),h('h2',null,s.name),
          h('span',{class: pending.length ? 'meta' : 'ok'}, pending.length ? '还需 ' + pending.length + ' 门' : '✓ 已解锁'),
          h('p',{class:'meta'},(pending.length ? pending : s.courses).join(' · ')));
      })));
      main.appendChild(h('h2',null,'全部课程'));
      main.appendChild(h('ul',{class:'plain cards lessons'}, r.courses.slice().sort(function (a,b) {
        return Number(a.status==='done')-Number(b.status==='done');
      }).map(function (c) {
        var st = {done:'✓ 已完成 · ' + c.completed,started:'学习中 · ' + c.started + ' 开始',todo:'未开始'}[c.status];
        var amount = c.payAmount;
        return h('li',{class:'course course-' + c.status},
          h('div',null, h('span',{class:'meta'},st),h('h3',null,c.title),
            h('p',null,c.summary), h('span',{class:'meta'}, c.minutes + ' 分钟 · 培训计薪 ¥' + amount + ' · 适用：' + c.unlocks.join('、'))),
          h('a',{class:'btn' + (c.status==='done'?'':' primary'),href:'#/training/' + c.id},
            c.status==='done'?'复习':c.status==='started'?'继续学习':'开始学习',h('span',{class:'sr-only'},c.title),W.icon('arrow')));
      })));
      W.pageSummary = function () {
        return '培训打卡。' + r.courses.map(function (c) { return c.title + '，' + {done:'已完成',started:'学习中',todo:'未开始'}[c.status]; }).join('；');
      };
    });
  };

  V.course = function (cid) {
    return W.api('GET', '/api/courses/' + encodeURIComponent(cid)).then(function (c) {
      var main = W.page('培训：' + c.title);
      main.appendChild(h('p', null, h('a', { href: '#/training' }, '← 返回培训列表')));
      var status = h('p', { class: 'meta', id: 'course-status' }, c.status === 'done' ? '✓ 已完成打卡：' + c.completed : c.status === 'started' ? '◐ 已开始学习：' + c.started : '○ 还没开始');
      main.appendChild(status);
      main.appendChild(h('p', { class: 'lead' }, c.summary + '标准时长 ' + c.minutes + ' 分钟，完成打卡后按标准时长计薪。'));
      if (c.status === 'todo') {
        main.appendChild(h('p', null, h('button', { type: 'button', class: 'primary', onclick: function (e) {
          W.api('POST', '/api/courses/' + cid + '/start').then(function (r) {
            W.announce(r.message, { auto: true }); e.target.remove(); status.textContent = '◐ ' + r.message;
          }).catch(W.error);
        } }, '开始学习（打卡）')));
      }
      c.sections.forEach(function (s, i) {
        var sec = h('section', { class: 'lesson', 'aria-labelledby': 'les-' + i }, h('h2', { id: 'les-' + i }, (i + 1) + '. ' + s.h));
        (s.p || []).forEach(function (p) { sec.appendChild(h('p', null, p)); });
        if (s.list) sec.appendChild(h('ul', null, s.list.map(function (x) { return h('li', null, x); })));
        main.appendChild(sec);
      });
      var form = h('form', { class: 'quiz', 'aria-labelledby': 'quiz-h' }, h('h2', { id: 'quiz-h' }, '完成打卡前的确认题'));
      c.quiz.forEach(function (q, qi) {
        var fs = h('fieldset', null, h('legend', null, (qi + 1) + '. ' + q.q));
        q.options.forEach(function (o, oi) {
          var id = 'q' + qi + 'o' + oi;
          fs.appendChild(h('div', { class: 'opt' }, h('input', { type: 'radio', name: 'q' + qi, id: id, value: String(oi), required: true }), h('label', { for: id }, o)));
        });
        form.appendChild(fs);
      });
      var result = h('div', { class: 'result', role: 'status', 'aria-live': 'polite' });
      form.appendChild(h('button', { type: 'submit', class: 'primary big' }, c.status === 'done' ? '再确认一次' : '完成打卡'));
      form.appendChild(result);
      form.addEventListener('submit', function (e) {
        e.preventDefault();
        var answers = c.quiz.map(function (_, qi) { var x = form.querySelector('input[name="q' + qi + '"]:checked'); return x ? Number(x.value) : -1; });
        if (answers.indexOf(-1) >= 0) { W.announce('请先选择确认题的答案。', { assertive: true }); return; }
        W.api('POST', '/api/courses/' + cid + '/complete', { answers: answers }).then(function (r) {
          W.clear(result);
          result.appendChild(h('p', { class: r.ok ? 'ok' : 'notice' }, (r.ok ? '✓ ' : '提示：') + r.message));
          if (!r.ok) r.explain.forEach(function (x) { result.appendChild(h('p', null, x)); });
          if (r.ok && !r.already) {
            status.textContent = '✓ ' + r.message;
            result.appendChild(h('a',{class:'btn',href:'#/training'},'查看岗位解锁进度',W.icon('arrow')));
          }
          W.announce(r.message, { auto: true });
        }).catch(W.error);
      });
      main.appendChild(form);
      W.pageSummary = function () {
        return c.title + '。' + c.sections.map(function (s) { return s.h + '：' + (s.p || []).concat(s.list || []).join(''); }).join('。');
      };
    });
  };

  // ---------- 结算单 ----------
  W.payTable = function (st, caption) {
    var t = h('table', { class: 'data' }, h('caption', null, caption));
    t.appendChild(h('thead', null, h('tr', null, ['日期', '类型', '上岗', '下岗', '休息（带薪 / 不计薪）', '计薪时长', '金额（元）', '计算方式与状态'].map(function (x) {
      return h('th', { scope: 'col' }, x);
    }))));
    var tb = h('tbody');
    st.lines.forEach(function (x) {
      var notes = [x.statusText];
      if (x.offSchedule) notes.push('排班外');
      if (x.demo) notes.push('演示时钟');
      if (x.note) notes.push(x.note);
      tb.appendChild(h('tr', { class: x.counted ? '' : 'row-muted' },
        h('th', { scope: 'row' }, x.dateText),
        h('td', null, x.kind === 'training' ? '培训' : '上岗'),
        h('td', null, x.start || '—'), h('td', null, x.end || (x.status === 'pending' ? '缺' : '—')),
        h('td', null, x.kind === 'training' ? '—' : x.breakMin + ' 分（' + x.paidBreakMin + ' / ' + x.unpaidBreakMin + '）'),
        h('td', null, x.counted ? x.minutes + ' 分' : '—'),
        h('td', { class: 'num' }, x.counted ? x.amount : '未计入'),
        h('td', null, h('details', {class:'calculation'}, h('summary',null,notes.join(' · ') + ' · 查看计算'),h('span',{class:'formula'},x.formula)))));
    });
    t.appendChild(tb);
    t.appendChild(h('tfoot', null, h('tr', null, h('th', { scope: 'row', colspan: '5' }, '本周合计（已计入）'),
      h('td', null, st.totals.minutes + ' 分'), h('td', { class: 'num' }, st.totals.amount),
      h('td', null, st.totals.pending ? '另有 ' + st.totals.pending + ' 段待店长确认，未计入' : '—'))));
    return h('div', { class: 'tablewrap', tabindex: '0', role: 'region', 'aria-label': caption }, t);
  };

  V.pay = function (week) {
    week = week || 'this';
    return W.api('GET', '/api/pay?week=' + week).then(function (st) {
      var main = W.page('结算单 · ' + st.week.text, {
        lead: '每一行都写明怎么算出来的。没有下岗的段不计薪，等店长确认后计入。',
        next: st.totals.pending ? { text: '有 ' + st.totals.pending + ' 段没下岗，不计薪；等店长确认后计入。' }
          : !st.lines.length ? { text: '这一周还没有记录。上岗后这里会出现逐行明细。' } : null
      });
      main.appendChild(weekToggle(week, [['last', '上周'], ['this', '本周']], function (w) { V.pay(w); }));
      var paid = st.lines.filter(function (x) { return x.counted; });
      function amount(kind) {
        return '¥' + (paid.filter(function (x) {return x.kind === kind;}).reduce(function (sum,x) {
          return sum + Math.round(Number(x.amount) * 100);
        },0)/100).toFixed(2);
      }
      main.appendChild(h('section',{class:'receipt','aria-label':'结算概览'},
        h('div',null,h('span',null,'已计收入'),h('p',{class:'bignum'},'¥' + st.totals.amount),
          h('p',null,'已计薪 ' + W.dur(st.totals.minutes) + ' · 时薪 ¥' + st.wage)),
        h('div',{class:'receipt-lines'},
          h('div',null,'工作收入',h('strong',null,amount('work'))),
          h('div',null,'培训收入',h('strong',null,amount('training'))),
          h('div',null,'含带薪休息',h('strong',null,W.dur(paid.reduce(function (sum,x) {return sum+x.paidBreakMin;},0)))),
          h('div',null,'待店长确认',h('strong',null,st.totals.pending+' 段')))));
      main.appendChild(h('section',{class:'mobile-lines','aria-label':'逐行明细'},h('h2',null,'逐行明细'),
        st.lines.length ? st.lines.map(function (x) {
          var course = x.kind === 'training';
          var notes = [x.statusText,x.offSchedule ? '排班外' : '',x.demo ? '演示时钟' : '',x.note].filter(Boolean);
          return h('details',{class:'line-item'},h('summary',null,
            h('span',null,x.dateText+' · '+(course?'培训':'上岗')),
            h('strong',null,x.counted ? '¥'+x.amount : '未计入'),
            h('small',null,notes.join(' · '))),
            course ? null : h('p',null,(x.start||'—')+'–'+(x.end||'待确认')+'，休息 '+x.breakMin+' 分钟（带薪 '+x.paidBreakMin+' 分钟，不计薪 '+x.unpaidBreakMin+' 分钟）'),
            h('span',{class:'formula'},x.formula));
        }) : h('p',null,'这一周还没有记录。')));
      main.appendChild(W.payTable(st, st.name + ' · ' + st.week.text + ' 逐行明细'));
      main.appendChild(h('p', null, h('a', { class: 'btn', href: '/api/pay.csv?week=' + week, download: '' }, '导出 CSV（可用 Excel 打开）')));
      var rules = h('section', { class: 'card', 'aria-labelledby': 'rules-h' }, h('h2', { id: 'rules-h' }, '结算规则'),
        h('ol', null, st.rules.map(function (x) { return h('li', null, x); })));
      main.appendChild(rules);
      W.pageSummary = function () {
        return st.week.text + '，已计入 ' + W.dur(st.totals.minutes) + '，合计 ' + st.totals.amount + ' 元。共 ' + st.lines.length + ' 行明细。' +
          (st.totals.pending ? '另有 ' + st.totals.pending + ' 段待店长确认。' : '');
      };
    });
  };

  // ---------- 可工作时段 ----------
  var HALF = [];
  for (var m = 9 * 60; m <= 21 * 60; m += 30) HALF.push(('0' + Math.floor(m / 60)).slice(-2) + ':' + ('0' + m % 60).slice(-2));

  W.availEditor = function (avail, limits, opts) {
    var o = opts || {};
    var state = JSON.parse(JSON.stringify(avail));
    var wrap = h('div', { class: 'availedit' });
    function timeSelect(val, label) {
      return h('select', { 'aria-label': label }, HALF.map(function (t) { return h('option', { value: t, selected: t === val }, t); }));
    }
    function draw() {
      W.clear(wrap);
      DAYS.forEach(function (d, i) {
        var fs = h('fieldset', { class: 'dayrow' }, h('legend', null, DAY_NAMES[i]));
        var spans = state[d] || [];
        if (!spans.length) fs.appendChild(h('p', { class: 'meta' }, '这天不排班'));
        spans.forEach(function (sp, j) {
          var a = timeSelect(sp[0], DAY_NAMES[i] + '第 ' + (j + 1) + ' 段开始时间');
          var b = timeSelect(sp[1], DAY_NAMES[i] + '第 ' + (j + 1) + ' 段结束时间');
          a.addEventListener('change', function () { sp[0] = a.value; });
          b.addEventListener('change', function () { sp[1] = b.value; });
          fs.appendChild(h('div', { class: 'spanrow' }, a, h('span', { 'aria-hidden': 'true' }, ' 到 '), b,
            h('button', { type: 'button', class: 'btn-link', onclick: function () { spans.splice(j, 1); draw(); W.announce(DAY_NAMES[i] + '已删除一段'); } }, '删除这段')));
        });
        fs.appendChild(h('button', { type: 'button', class: 'btn-link', onclick: function () {
          state[d] = spans.concat([['14:00', '18:00']]); draw(); W.announce(DAY_NAMES[i] + '已添加一段 14:00 到 18:00，可以修改');
        } }, '添加' + DAY_NAMES[i] + '的时段'));
        wrap.appendChild(fs);
      });
      if (limits) {
        var lim = h('fieldset', { class: 'limits' }, h('legend', null, '本人设定的上限'));
        [['dailyMaxH', '每天最多（小时）', 1, 10, 0.5], ['weeklyMaxH', '每周最多（小时）', 2, 40, 0.5], ['targetH', '每周目标（小时）', 0, 40, 0.5],
          ['maxContMin', '最长连续上岗（分钟）', 60, 360, 30], ['restMin', '两个班之间至少休息（分钟）', 0, 120, 15]].forEach(function (f) {
          var id = W.id('lim');
          lim.appendChild(h('div', { class: 'field' }, h('label', { for: id }, f[1]),
            h('input', { id: id, type: 'number', min: f[2], max: f[3], step: f[4], value: limits[f[0]], 'data-k': f[0] })));
        });
        wrap.appendChild(lim);
      }
    }
    draw();
    wrap.value = function () {
      var lim = {};
      W.$$('input[data-k]', wrap).forEach(function (x) { lim[x.getAttribute('data-k')] = Number(x.value); });
      return { availability: state, limits: limits ? lim : null };
    };
    return wrap;
  };

  function availTable(av, caption, marks) {
    var t = h('table', { class: 'data compact' }, h('caption', null, caption));
    var tb = h('tbody');
    DAYS.forEach(function (d, i) {
      var spans = av[d] || [];
      var mark = marks && marks[d];
      tb.appendChild(h('tr', null, h('th', { scope: 'row' }, DAY_NAMES[i]),
        h('td', null, spans.length ? spans.map(function (s) { return s[0] + '–' + s[1]; }).join('、') : '不排班'),
        marks ? h('td', null, mark || '') : null));
    });
    t.appendChild(tb);
    return t;
  }

  V.availability = function () {
    return W.api('GET', '/api/me').then(function (me) {
      var p = me.profile;
      var main = W.page('我的可工作时段', { lead: '排班只会排在你填写的时段之内。修改后，店长重新排班时生效。' });
      main.appendChild(availTable(p.availability, '现在保存的可工作时段'));

      var nl = card('用一句话说', 'nl');
      var ta = h('textarea', { id: 'avail-text', rows: '3', maxlength: '300', 'aria-describedby': 'avail-eg' });
      var eg = h('p', { id: 'avail-eg', class: 'meta' }, '例如：「周一到周三下午两点到六点，周五上午九点到十二点，周末不行」。可以打字，也可以按话筒按钮说。');
      var preview = h('div', { class: 'preview', role: 'region', 'aria-label': '整理结果', 'aria-live': 'polite' });
      var mic = h('button', { type: 'button', class: 'mic', 'aria-pressed': 'false', 'data-idle': '说出时段', onclick: function () { W.voice.toggle('dictation', ta); } },
        W.icon('mic'), h('span', { class: 'mic-label' }, '说出时段'));
      var form = h('form', null, h('label', { for: 'avail-text' }, '你的可工作时段'), ta, eg,
        h('div', { class: 'row' }, mic, h('button', { type: 'submit', class: 'primary' }, '整理成时段')));
      form.addEventListener('submit', function (e) {
        e.preventDefault();
        var text = ta.value.trim();
        if (text.length < 2) { W.announce('请先说或输入你的可工作时段。', { assertive: true }); ta.focus(); return; }
        W.clear(preview).appendChild(h('p', null, '正在整理…'));
        W.api('POST', '/api/availability/parse', { text: text }).then(function (r) {
          W.clear(preview);
          var marks = {};
          DAYS.forEach(function (d) { marks[d] = r.changed.indexOf(d) >= 0 ? '将修改' : (r.unmentioned.indexOf(d) >= 0 ? '没提到，保持原样' : '不变'); });
          preview.appendChild(h('h3', null, '请确认：保存后是这样'));
          preview.appendChild(h('p', null, W.badge(r.source, '整理时段')));
          if (r.note) preview.appendChild(h('p', null, '复述：' + r.note));
          preview.appendChild(availTable(r.merged, '整理后的可工作时段（尚未保存）', marks));
          if (r.unclear.length) preview.appendChild(h('p', { class: 'notice' }, '没听明白的部分：' + r.unclear.join('；') + '。可以换个说法，或在下面手动修改。'));
          var save = h('button', { type: 'button', class: 'primary', onclick: function () {
            W.api('PUT', '/api/availability', { availability: r.merged, confirmed: true }).then(function (res) {
              W.keepFocus = true; return V.availability().then(function () { W.announce(res.message, { auto: true }); });
            }).catch(W.error);
          } }, '确认保存');
          var drop = h('button', { type: 'button', onclick: function () { W.clear(preview); W.announce('已放弃，没有保存'); ta.focus(); } }, '放弃');
          preview.appendChild(h('div', { class: 'row' }, save, drop));
          W.announce('整理好了：' + r.mergedText + '。确认后才会保存。', { auto: true });
          save.focus();
        }).catch(W.error);
      });
      nl.appendChild(form); nl.appendChild(preview);
      main.appendChild(nl);

      var man = card('手动修改', 'man');
      var editor = W.availEditor(p.availability, { dailyMaxH: p.dailyMaxH, weeklyMaxH: p.weeklyMaxH, targetH: p.targetH, maxContMin: p.maxContMin, restMin: p.restMin });
      man.appendChild(editor);
      man.appendChild(h('button', { type: 'button', class: 'primary', onclick: function () {
        var v = editor.value();
        W.confirm('保存这些可工作时段和上限？', { okText: '确认保存' }).then(function (ok) {
          if (!ok) return;
          return W.api('PUT', '/api/availability', { availability: v.availability, limits: v.limits, confirmed: true }).then(function (res) {
            W.keepFocus = true; return V.availability().then(function () { W.announce(res.message, { auto: true }); });
          });
        }).catch(W.error);
      } }, '保存修改'));
      main.appendChild(man);
      W.pageSummary = function () { return '我的可工作时段：' + p.availabilityText; };
    });
  };

  // ---------- 辅助设置 ----------
  V.settings = function () {
    var role = W.state.who.role;
    var load = role === 'partner' ? W.api('GET', '/api/me') : Promise.resolve(null);
    return load.then(function (me) {
      var main = W.page(role === 'manager' ? '设置' : '辅助设置',
        { lead: role === 'manager' ? '显示与朗读、云端 AI 和演示数据。' : '字号、配色、朗读，以及你的工作辅助偏好。' });
      var disp = card('显示与朗读（只保存在这台电脑的浏览器里）', 'disp');
      disp.appendChild(W.prefGroup('字号', 'font', [['100', '标准'], ['150', '大'], ['200', '特大']]));
      disp.appendChild(W.prefGroup('配色', 'contrast', [['normal', '标准'], ['high', '高对比']]));
      disp.appendChild(W.prefGroup('动效', 'motion', [['normal', '标准'], ['reduce', '减少动效']]));
      disp.appendChild(W.prefGroup('自动朗读操作结果', 'speak', [['auto', '跟随我的偏好'], ['on', '开'], ['off', '关']]));
      disp.appendChild(W.prefGroup('朗读语速', 'rate', [['0.8', '慢'], ['1', '正常'], ['1.25', '快']]));
      main.appendChild(disp);
      if (me) {
        var pref = card('我的工作辅助偏好', 'assist');
        pref.appendChild(h('p', { class: 'meta' }, '由你本人选择，只有你和排班员能看到。登录时会自动套用对应的显示方式。不需要填写任何健康信息。'));
        var form = h('form');
        var fs = h('fieldset', null, h('legend', null, '我习惯的操作方式（可多选）'));
        ['读屏', '大字', '语音', '键盘', '高对比'].forEach(function (a) {
          var id = W.id('as');
          fs.appendChild(h('div', { class: 'opt' }, h('input', { type: 'checkbox', id: id, value: a, checked: me.profile.assist.indexOf(a) >= 0 }), h('label', { for: id }, a)));
        });
        form.appendChild(fs);
        form.appendChild(h('button', { type: 'submit', class: 'primary' }, '保存偏好'));
        form.addEventListener('submit', function (e) {
          e.preventDefault();
          var sel = W.$$('input[type=checkbox]:checked', fs).map(function (x) { return x.value; });
          W.api('PUT', '/api/assist', { assist: sel }).then(function (r) {
            W.state.who.assist = r.assist; W.applyAssist(true);
            W.announce('已保存：' + (r.assist.join('、') || '未选择'));
          }).catch(W.error);
        });
        pref.appendChild(form);
        main.appendChild(pref);
      }
      var cmds = card('可以说的指令', 'cmds');
      cmds.appendChild(h('p', null, '按 F2（或 Alt+V）开始说话，再按一次停止；也可以打开顶部的语音助手打字。清单之外的说法会交给 AI 理解，AI 不可用时由规则处理。上岗、休息、下岗这类操作会先请你确认。'));
      var t = h('table', { class: 'data compact' }, h('caption', null, '指令清单'),
        h('thead', null, h('tr', null, h('th', { scope: 'col' }, '说'), h('th', { scope: 'col' }, '作用'))),
        h('tbody', null, (W.COMMANDS[role] || []).map(function (c) { return h('tr', null, h('th', { scope: 'row' }, c[0]), h('td', null, c[1])); })));
      cmds.appendChild(t);
      cmds.appendChild(h('h3', null, '键盘'));
      cmds.appendChild(h('ul', null, [
        'Tab / Shift+Tab：在按钮和链接之间移动；回车或空格：按下按钮。',
        'F2 或 Alt+V：开始 / 停止听指令。Esc：停止朗读或关闭对话框。',
        '页面最上方有「跳到主要内容」链接；每一页的标题都会自动获得焦点。'
      ].map(function (x) { return h('li', null, x); })));
      main.appendChild(cmds);
      if (role === 'manager' && W.views.managerSettings) W.views.managerSettings(main);
    });
  };

  W.prefGroup = function (label, key, opts) {
    return h('div', { class: 'prefrow' }, h('span', { class: 'preflabel', id: 'pl-' + key }, label),
      h('div', { class: 'seg', role: 'group', 'aria-labelledby': 'pl-' + key }, opts.map(function (o) {
        return h('button', { type: 'button', 'data-pref': key, 'data-value': o[0], 'aria-pressed': String(W.prefs[key] === o[0]),
          onclick: function () { W.setPref(key, o[0], label + '：' + o[1]); } }, o[1]);
      })));
  };
})(window.W);
