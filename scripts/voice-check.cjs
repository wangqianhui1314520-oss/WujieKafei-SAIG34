// 用浏览器识别事件模拟语音输入。调用真实确认对话框逻辑，拦截所有计时写入。
// node scripts/voice-check.cjs                  运行回归测试
// node scripts/voice-check.cjs web/voice.js 不确认  只报告指定输入的实际结果
'use strict';
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const assert = require('node:assert/strict');
const web = path.join(__dirname, '..', 'web');
const core = fs.readFileSync(path.join(web, 'core.js'), 'utf8');
const voice = fs.readFileSync(process.argv[2] || path.join(web, 'voice.js'), 'utf8');

async function tryReply(reply, retry, action = 'in') {
  let mic, keydown, expire;
  const writes = [];
  const dialog = {
    open: false, showModal() { this.open = true; }, close() { this.open = false; },
    addEventListener() {}, removeEventListener() {}
  };
  const elements = { '#confirm': dialog, '#confirm-ok': { focus() {} },
    '#confirm-no': {}, '#confirm-text': {}, '#confirm-hint': {} };
  class Recognition {
    start() { mic = this; }
    abort() {}
    result(text, final = true) {
      const result = [{ transcript: text }];
      result.isFinal = final;
      this.onresult({ resultIndex: 0, results: [result] });
    }
  }
  const env = vm.createContext({
    window: { SpeechRecognition: Recognition },
    document: {
      querySelector: s => elements[s] || null, querySelectorAll: () => [],
      addEventListener(type, f) { if (type === 'keydown') keydown = f; }
    },
    setTimeout(f, ms) { if (ms === 20000) expire = f; return 1; },
    clearTimeout() { expire = null; }
  });
  vm.runInContext(core, env);
  vm.runInContext(voice, env);
  const W = env.window.W;
  W.error = e => { throw e; };
  W.api = async (method, url, body) => {
    writes.push([method, url, body.action, body.via]);
    return { message: '操作完成' };
  };
  const pending = W.clockAction(action, 'voice');
  assert.ok(dialog.open && W.pendingConfirm && mic.lang === 'zh-CN');
  mic.result('确认', false);
  assert.ok(dialog.open, '临时识别结果不应执行操作');
  mic.result(reply);
  if (retry) {
    assert.ok(dialog.open, '含糊的回答应等待重试');
    const first = mic;
    first.onend();
    keydown({ key: retry, altKey: retry === 'v', preventDefault() {} });
    assert.notEqual(mic, first);
    first.result('确认');
    assert.ok(dialog.open, '过期识别回调不得提交');
    mic.result('取消');
  }
  const waiting = dialog.open;
  if (waiting) expire();
  await pending;
  assert.ok(!dialog.open && !W.pendingConfirm);
  if (writes.length) {
    assert.deepEqual(writes, [['POST', '/api/clock', action, 'voice']]);
    return 'CONFIRM';
  }
  return waiting ? 'TIMEOUT' : 'CANCEL';
}

async function main() {
  if (process.argv.length > 3) return console.log(await tryReply(process.argv[3]));
  let n = 0;
  for (const [result, phrases] of Object.entries({
    CANCEL: ['取消', '不确认', '不要确认。', '我不确定', '不可以', '好的，取消', '算了', '否', '别确认', '不是的'],
    CONFIRM: ['确认', '确认。', ' 确 认 ', '好的', '确认上岗', '可以！'],
    TIMEOUT: ['等一下', '可以吗？', '确认还是取消？', '确认吗', '确认下岗', '好像可以', '']
  })) {
    for (const text of phrases) {
      assert.equal(await tryReply(text), result, text);
      n++;
    }
  }
  for (const key of ['F2', 'v']) {
    assert.equal(await tryReply('等一下', key), 'CANCEL');
    n++;
  }
  for (const action of ['break_start', 'break_end', 'out']) {
    assert.equal(await tryReply('不确认', null, action), 'CANCEL');
    assert.equal(await tryReply('确认', null, action), 'CONFIRM');
    n += 2;
  }
  console.log('VOICE ' + n + '/' + n + ' PASS');
}
main().catch(err => { console.error(err); process.exitCode = 1; });
