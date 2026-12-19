/* 语音与指令：Web Speech API 识别（zh-CN）+ 朗读结果；说法先按清单匹配，认不出再交给 AI，规则兜底 */
'use strict';
(function (W) {
  var h = W.h;
  var SR = window.SpeechRecognition || window.webkitSpeechRecognition;
  var rec = null, listening = false;

  W.COMMANDS = {
    partner: [
      ['上岗', '开始计时（会先请你确认）'], ['开始休息', '暂停计时，前 15 分钟照常计薪'], ['结束休息', '继续计时'],
      ['下岗', '结束计时并算出这段的金额'], ['现在的状态', '读出是否在岗、已计多久'], ['今天的班', '读出今天的排班'],
      ['下一个班', '读出下一个班'], ['本周排班', '读出本周所有班次'], ['本周收入', '读出本周已计入的金额'],
      ['打开培训', '进入培训打卡'], ['打开结算', '进入结算单'], ['打开可工作时段', '修改你的可工作时段'],
      ['放大字体 / 缩小字体', '在标准、大、特大之间切换'], ['打开高对比 / 关闭高对比', '切换高对比配色'],
      ['朗读本页', '把这一页的要点读出来'], ['停止朗读', '停下正在朗读的内容'], ['帮助', '读出可以说的指令']
    ],
    manager: [
      ['打开排班表', '查看本周排班和核验'], ['重新排班', '按最新时段和需求重排（会先请你确认）'], ['打开伙伴', '查看伙伴名单'],
      ['打开人手需求', '修改每个岗位需要的人数'], ['打开结算', '查看全部伙伴结算和待确认'],
      ['直接提问', '例如「周日晚上谁能顶吧台」「今天谁在班」'], ['放大字体 / 缩小字体', '切换字号'],
      ['朗读本页', '把这一页的要点读出来'], ['帮助', '读出可以说的指令']
    ]
  };

  function setMic(on) {
    listening = on;
    W.$$('.mic').forEach(function (b) {
      b.setAttribute('aria-pressed', String(on));
      var label = b.querySelector('.mic-label');
      if (label) label.textContent = on ? '正在听…（再按停止）' : (b.getAttribute('data-idle') || '说话');
    });
    var st = W.$('#voice-state');
    if (st) st.textContent = on ? '正在听，请说话' : '';
  }

  W.voice = {
    supported: !!SR,
    listen: function (p, target) {
      if (!SR) {
        W.announce('这个浏览器不支持语音识别。请用 Edge 或 Chrome，或者直接在指令框里打字。', { assertive: true });
        return;
      }
      W.voice.stop();
      // 弹窗内重按 F2 / Alt+V 只处理当前确认，不发起另一条指令。
      var pending = W.pendingConfirm;
      var purpose = pending ? 'confirm' : (p || 'command');
      W.voice.target = target || null;
      var gotFinal = false;
      W.stopSpeaking();
      var session = new SR();
      rec = session;
      rec.lang = 'zh-CN';
      rec.interimResults = true;
      rec.continuous = false;
      rec.maxAlternatives = 1;
      rec.onresult = function (ev) {
        if (session !== rec || gotFinal || pending !== W.pendingConfirm) return;
        var text = '', final = ev.results.length > 0;
        for (var i = 0; i < ev.results.length; i++) {
          text += ev.results[i][0].transcript;
          if (!ev.results[i].isFinal) final = false;
        }
        var heard = W.$('#heard');
        if (heard) heard.textContent = '听到：' + text;
        if (final) { gotFinal = true; handleHeard(text.trim(), purpose); }
      };
      rec.onerror = function (ev) {
        if (session !== rec) return;
        var map = {
          'not-allowed': '没有麦克风权限。请在地址栏左侧允许使用麦克风，或者直接打字输入指令。',
          'service-not-allowed': '浏览器没有开放语音识别服务。可以直接打字输入指令。',
          'no-speech': '没听到声音，可以再按一次 F2 说话。',
          'network': '语音识别需要联网，当前连不上。可以直接打字输入指令。',
          'audio-capture': '没有找到麦克风。可以直接打字输入指令。',
          'aborted': ''
        };
        var msg = map[ev.error] !== undefined ? map[ev.error] : '语音识别出错了，可以直接打字输入指令。';
        if (msg) W.announce(msg, { assertive: true });
        setMic(false);
      };
      rec.onend = function () {
        if (session !== rec) return;
        rec = null;
        setMic(false);
        if (purpose === 'confirm' && !gotFinal && W.pendingConfirm) W.announce('没听清，请按 F2 重试或使用确认、取消按钮。');
      };
      try {
        rec.start(); setMic(true);
        W.announce(purpose === 'confirm' ? '请说确认或取消' : (purpose === 'dictation' ? '请说你的可工作时段' : '请说指令'));
      } catch (e) { rec = null; setMic(false); }
    },
    stop: function () { if (rec) { try { rec.abort(); } catch (e) { /* 忽略 */ } } rec = null; setMic(false); },
    toggle: function (p, target) { if (listening) W.voice.stop(); else W.voice.listen(p, target); },
    target: null
  };

  function handleHeard(text, purpose) {
    if (!text) return;
    if (purpose === 'confirm') {
      if (!W.pendingConfirm) return;
      // 只有完整、明确的肯定答复或本次按钮文字才提交；疑问和不匹配的动作都不提交。
      var reply = text.replace(/\s/g, '').replace(/[。！!.,，]+$/, '');
      var label = W.$('#confirm-ok').textContent.trim();
      if (/不|别|算了|^否$|^取消|[，,]取消$/.test(reply)) W.pendingConfirm(false);
      else if (/^(确认|确定|是的|是|好的|好|对|没错|可以)$/.test(reply) ||
               (label.indexOf('确认') === 0 && reply === label)) W.pendingConfirm(true);
      else W.announce('没听清「' + text + '」，请按 F2 重试或使用确认、取消按钮。');
      return;
    }
    if (purpose === 'dictation' && W.voice.target) {
      var t = W.voice.target;
      t.value = (t.value ? t.value + '，' : '') + text;
      t.focus();
      W.announce('已填入：' + text);
      return;
    }
    W.command(text, 'voice');
  }

  // ---------- 指令 ----------
  W.command = function (text, via) {
    W.lastVia = via;
    if (document.body.dataset.role === 'guest') return W.welcomeCommand(text, via);
    var out = W.$('#cmd-out');
    if (out) W.clear(out).appendChild(h('span', null, '正在理解「' + text + '」…'));
    return W.api('POST', '/api/command', { text: text }).then(function (r) {
      if (out) {
        W.clear(out);
        out.appendChild(h('span', null, r.intent === 'unknown' ? '没听懂「' + text + '」' : '理解为：' + r.label));
        out.appendChild(document.createTextNode(' '));
        out.appendChild(W.badge(r.source, '理解指令'));
      }
      return W.exec(r.intent, r, via);
    }).catch(W.error);
  };

  function say(text, via, opts) {
    W.announce(text, Object.assign({ auto: true }, opts || {}));
    if (via === 'voice') W.speak(text);
  }
  W.say = say;

  W.exec = function (intent, r, via) {
    var role = W.state.who && W.state.who.role;
    var go = function (hash) { location.hash = hash; };
    switch (intent) {
      case 'font_up': return W.fontStep(1);
      case 'font_down': return W.fontStep(-1);
      case 'font_reset': return W.setPref('font', '100', '字号：标准');
      case 'contrast_on': return W.setPref('contrast', 'high', '已打开高对比');
      case 'contrast_off': return W.setPref('contrast', 'normal', '已关闭高对比');
      case 'motion_reduce': return W.setPref('motion', 'reduce', '已减少动效');
      case 'read_page': return W.readPage();
      case 'stop_speaking': W.stopSpeaking(); return W.announce('已停止朗读');
      case 'switch_role': return go('#/start');
      case 'confirm': case 'cancel':
        if (W.pendingConfirm) return W.pendingConfirm(intent === 'confirm');
        return say('现在没有需要确认的操作。', via);
      case 'help':
        var list = (W.COMMANDS[role] || W.COMMANDS.partner).slice(0, 9).map(function (x) { return x[0]; }).join('、');
        return say('可以说：' + list + '。完整清单在「辅助设置」里。', via, { speak: true });
      case 'unknown':
        return say('没听懂「' + r.text + '」。可以说「帮助」听指令清单，也可以点按钮操作。', via);
    }
    if (role === 'manager') {
      switch (intent) {
        case 'open_schedule': return go('#/schedule');
        case 'open_team': return go('#/team');
        case 'open_demand': return go('#/demand');
        case 'open_payroll': return go('#/payroll');
        case 'open_ask': return go('#/ask');
        case 'run_schedule':
          return W.confirm('按最新的可工作时段、培训和人手需求重新排本周的班？已经开始的班不会变。', { via: via }).then(function (ok) {
            if (!ok) return;
            return W.api('POST', '/api/schedule/run', { week: 'this' }).then(function (rep) {
              say('已重新排班：' + rep.shifts.length + ' 个班次，需求覆盖 ' + W.pct(rep.report.coverage.rate) + '。', via);
              go('#/schedule'); if (W.route) W.route();
            });
          }).catch(W.error);
        case 'ask':
          W.pendingQuestion = r.question || r.text;
          if (location.hash === '#/ask' && W.route) return W.route();
          return go('#/ask');
      }
      return say('这个指令在店长页面用不了。', via);
    }
    // 伙伴
    switch (intent) {
      case 'open_home': return go('#/today');
      case 'open_shifts': return go('#/shifts');
      case 'open_training': return go('#/training');
      case 'open_pay': return go('#/pay');
      case 'open_availability': return go('#/availability');
      case 'open_settings': return go('#/settings');
      case 'clock_in': return W.clockAction('in', via);
      case 'break_start': return W.clockAction('break_start', via);
      case 'break_end': return W.clockAction('break_end', via);
      case 'clock_out': return W.clockAction('out', via);
      case 'status': case 'today_shift': case 'next_shift': case 'week_pay':
        return W.api('GET', '/api/me').then(function (me) { say(W.describe(intent, me), via); }).catch(W.error);
      case 'week_shifts':
        return W.api('GET', '/api/my/shifts?week=this').then(function (r2) {
          if (!r2.shifts.length) return say('本周没有排班。', via);
          var total = r2.shifts.reduce(function (s, x) { return s + x.hours; }, 0);
          say('本周共 ' + r2.shifts.length + ' 个班，' + total + ' 小时：' + r2.shifts.map(function (x) {
            return x.dayName + ' ' + x.stationName + ' ' + x.start + '–' + x.end;
          }).join('；') + '。', via);
        }).catch(W.error);
    }
    return say('这个指令在伙伴页面用不了。', via);
  };

  W.describe = function (intent, me) {
    var c = me.clock;
    if (intent === 'status') {
      if (c.state === 'working') return '现在上岗中，' + c.since + ' 起，已计 ' + W.dur(c.workedMin) + '。';
      if (c.state === 'break') return '现在休息中，' + c.breakSince + ' 开始休息。这段上岗从 ' + c.since + ' 起。';
      return '现在没有上岗。' + (me.today.shifts.length ? '今天的班：' + shiftText(me.today.shifts) + '。' : '今天没有排班。');
    }
    if (intent === 'today_shift') {
      return me.today.shifts.length ? '今天的班：' + shiftText(me.today.shifts) + '。' :
        '今天没有排班。' + (me.next ? '下一个班是' + me.next.dayName + ' ' + me.next.dateText + ' ' + me.next.stationName + ' ' + me.next.start + '–' + me.next.end + '。' : '');
    }
    if (intent === 'next_shift') {
      return me.next ? '下一个班：' + me.next.dayName + ' ' + me.next.dateText + '，' + me.next.stationName + ' ' + me.next.start + '–' + me.next.end + '。' : '接下来两周都没有排班。';
    }
    if (intent === 'week_pay') {
      return '本周已计入 ' + W.dur(me.pay.minutes) + '，合计 ' + me.pay.amount + ' 元。' +
        (me.pay.pending ? '另有 ' + me.pay.pending + ' 段缺下岗时间，等店长确认后计入。' : '') +
        (me.pay.open ? '正在进行的这段下岗后计入。' : '');
    }
    return '';
  };
  function shiftText(list) { return list.map(function (s) { return s.stationName + ' ' + s.start + '–' + s.end; }).join('；'); }

  // ---------- 计时动作（语音、打字、按钮共用）----------
  var LABEL = { 'in': '上岗', 'break_start': '开始休息', 'break_end': '结束休息', 'out': '下岗' };
  W.clockAction = function (action, via) {
    W.lastVia = via;
    var ask = via === 'button' && action !== 'out' ? Promise.resolve(true) : W.confirm('要' + LABEL[action] + '吗？', { via: via, okText: '确认' + LABEL[action] });
    return ask.then(function (ok) {
      if (!ok) return;
      return W.api('POST', '/api/clock', { action: action, via: via === 'voice' ? 'voice' : 'button' }).then(function (r) {
        W.announce(r.message, { auto: true });
        if (via === 'voice' || W.speakOn()) W.speak(r.message);
        if (W.onClock) W.onClock(r.clock);
      });
    }).catch(W.error);
  };

  // ---------- 快捷键 ----------
  document.addEventListener('keydown', function (e) {
    if (e.key === 'F2' || (e.altKey && (e.key === 'v' || e.key === 'V'))) {
      e.preventDefault();
      W.voice.toggle('command');
    } else if (e.key === 'Escape') {
      W.stopSpeaking();
    }
  });
})(window.W);
