// 极简 CDP 客户端：启动无头 Edge/Chrome，连接页面，执行脚本、截图、读无障碍树、模拟键盘。
// 只用 Node 自带的 fetch 和 WebSocket（Node 22 及以上），不需要安装任何依赖。
import { spawn } from 'node:child_process';
import { existsSync, mkdtempSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';

export const BROWSERS = [
  'C:\\Program Files (x86)\\Microsoft\\Edge\\Application\\msedge.exe',
  'C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe',
];
export const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

export async function launch({ port = 9334, width = 1440, height = 900 } = {}) {
  const exe = BROWSERS.find((p) => existsSync(p));
  if (!exe) throw new Error('没有找到 Edge 或 Chrome');
  const profile = mkdtempSync(join(tmpdir(), 'wj-cdp-'));
  const proc = spawn(exe, [
    '--headless=new', `--remote-debugging-port=${port}`, `--user-data-dir=${profile}`,
    '--no-first-run', '--no-default-browser-check', '--disable-extensions', '--disable-sync',
    '--hide-scrollbars', `--window-size=${width},${height}`, '--lang=zh-CN', '--force-device-scale-factor=1',
    'about:blank',
  ], { stdio: 'ignore' });
  for (let i = 0; i < 120; i++) {
    try {
      const list = await (await fetch(`http://127.0.0.1:${port}/json/list`)).json();
      const page = list.find((t) => t.type === 'page');
      if (page) {
        const p = new Page(page.webSocketDebuggerUrl);
        await p.open();
        p.browser = { proc, profile, exe };
        return p;
      }
    } catch { /* 还没起来 */ }
    await sleep(150);
  }
  proc.kill();
  throw new Error('浏览器没有启动');
}

export class Page {
  constructor(url) { this.url = url; this.id = 0; this.waiting = new Map(); this.handlers = new Map(); }
  open() {
    return new Promise((resolve, reject) => {
      this.ws = new WebSocket(this.url);
      this.ws.onopen = () => resolve();
      this.ws.onerror = (e) => reject(e);
      this.ws.onmessage = (ev) => {
        const msg = JSON.parse(ev.data);
        if (msg.id && this.waiting.has(msg.id)) {
          const { resolve: ok, reject: bad } = this.waiting.get(msg.id);
          this.waiting.delete(msg.id);
          if (msg.error) bad(new Error(msg.error.message)); else ok(msg.result);
        } else if (msg.method) {
          (this.handlers.get(msg.method) || []).forEach((fn) => fn(msg.params));
        }
      };
    });
  }
  send(method, params = {}) {
    const id = ++this.id;
    this.ws.send(JSON.stringify({ id, method, params }));
    return new Promise((resolve, reject) => this.waiting.set(id, { resolve, reject }));
  }
  on(method, fn) { if (!this.handlers.has(method)) this.handlers.set(method, []); this.handlers.get(method).push(fn); }

  async eval(expr) {
    const r = await this.send('Runtime.evaluate', { expression: expr, awaitPromise: true, returnByValue: true });
    if (r.exceptionDetails) throw new Error('页面脚本出错：' + (r.exceptionDetails.exception?.description || r.exceptionDetails.text));
    return r.result.value;
  }
  async waitFor(expr, timeout = 15000) {
    const t0 = Date.now();
    while (Date.now() - t0 < timeout) {
      try { if (await this.eval(expr)) return true; } catch { /* 页面切换中 */ }
      await sleep(120);
    }
    throw new Error('等待超时：' + expr);
  }
  async goto(url) { await this.send('Page.navigate', { url }); await sleep(300); }
  async click(text, sel = 'button, a, [role=tab]') {
    const ok = await this.eval(`(() => { const t = ${JSON.stringify(text)}; const els = [...document.querySelectorAll(${JSON.stringify(sel)})].filter(e => e.offsetParent !== null || e.closest('dialog[open]'));
      const el = els.find(e => e.textContent.trim() === t) || els.find(e => e.textContent.includes(t)); if (!el) return false; el.scrollIntoView({block:'center'}); el.click(); return true; })()`);
    if (!ok) throw new Error('找不到可点击的：' + text);
    await sleep(250);
  }
  async type(selector, text) {
    await this.eval(`document.querySelector(${JSON.stringify(selector)}).focus()`);
    await this.send('Input.insertText', { text });
  }
  async key(key) {
    const map = {
      Tab: { code: 'Tab', keyCode: 9 }, Enter: { code: 'Enter', keyCode: 13, text: '\r' }, Escape: { code: 'Escape', keyCode: 27 },
      F2: { code: 'F2', keyCode: 113 }, ArrowRight: { code: 'ArrowRight', keyCode: 39 }, ' ': { code: 'Space', keyCode: 32, text: ' ' },
    };
    const k = map[key];
    await this.send('Input.dispatchKeyEvent', { type: 'keyDown', key, code: k.code, windowsVirtualKeyCode: k.keyCode, text: k.text });
    await this.send('Input.dispatchKeyEvent', { type: 'keyUp', key, code: k.code, windowsVirtualKeyCode: k.keyCode });
    await sleep(120);
  }
  async viewport(width, height, mobile = false) {
    await this.send('Emulation.setDeviceMetricsOverride', { width, height, deviceScaleFactor: mobile ? 2 : 1, mobile });
    await sleep(200);
  }
  async shot(file) {
    const r = await this.send('Page.captureScreenshot', { format: 'png' });
    writeFileSync(file, Buffer.from(r.data, 'base64'));
  }
  async focused() {
    const r = await this.send('Runtime.evaluate', { expression: 'document.activeElement' });
    if (!r.result.objectId) return null;
    const ax = await this.send('Accessibility.getPartialAXTree', { objectId: r.result.objectId, fetchRelatives: false });
    const n = ax.nodes.find((x) => !x.ignored) || ax.nodes[0];
    return { role: n?.role?.value, name: n?.name?.value };
  }
  async axSummary() {
    const { nodes } = await this.send('Accessibility.getFullAXTree');
    const keep = new Set(['banner', 'navigation', 'main', 'contentinfo', 'region', 'search', 'form', 'heading', 'button', 'link',
      'textbox', 'combobox', 'radio', 'checkbox', 'switch', 'tab', 'tablist', 'tabpanel', 'table', 'status', 'alert', 'dialog', 'alertdialog', 'group', 'list']);
    return nodes.filter((n) => !n.ignored && keep.has(n.role?.value)).map((n) => {
      const level = (n.properties || []).find((p) => p.name === 'level');
      return { role: n.role.value + (level ? level.value.value : ''), name: (n.name?.value || '').replace(/\s+/g, ' ').slice(0, 80) };
    });
  }
  async close() {
    try { await this.send('Browser.close'); } catch { /* 已关闭 */ }
    await sleep(400);
    try { this.browser.proc.kill(); } catch { /* 已退出 */ }
    try { rmSync(this.browser.profile, { recursive: true, force: true }); } catch { /* 文件被占用时留给系统清理 */ }
  }
}
