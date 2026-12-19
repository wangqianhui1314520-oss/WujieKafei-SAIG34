// 真实浏览器走查：截图、无障碍树、纯键盘操作、AI 开/关两条路径、控制台报错。
// 用法：先启动服务（python -B -X utf8 server.py --port 18834 --data <临时目录> --start-at 13:52），再运行：
//   node scripts/walkthrough.mjs http://127.0.0.1:18834 <截图目录> <记录文件> [ai|noai]
import { writeFileSync } from 'node:fs';
import { join } from 'node:path';
import { launch, sleep } from './cdp.mjs';

const [base = 'http://127.0.0.1:18834', outDir = '.', logFile = 'walkthrough.json', mode = 'ai'] = process.argv.slice(2);
const log = { mode, steps: [], console: [], ax: {}, keyboard: [] };
const step = (name, data) => { log.steps.push({ name, ...data }); console.log('✓', name, data ? JSON.stringify(data).slice(0, 300) : ''); };

const p = await launch({ port: mode === 'ai' ? 9334 : 9335 });
await p.send('Page.enable'); await p.send('Runtime.enable'); await p.send('Log.enable'); await p.send('DOM.enable'); await p.send('Accessibility.enable');
p.on('Runtime.exceptionThrown', (e) => log.console.push({ type: 'exception', text: e.exceptionDetails?.exception?.description || e.exceptionDetails?.text }));
p.on('Runtime.consoleAPICalled', (e) => { if (e.type === 'error' || e.type === 'warning') log.console.push({ type: e.type, text: e.args.map((a) => a.value || a.description).join(' ') }); });
p.on('Log.entryAdded', (e) => { if (e.entry.level === 'error') log.console.push({ type: 'log', text: e.entry.text, url: e.entry.url }); });
await p.viewport(1440, 900);

const shot = async (name) => { await sleep(350); await p.shot(join(outDir, name)); step('截图 ' + name); };
const scrollTo = (sel) => p.eval(`(() => { const el = document.querySelector(${JSON.stringify(sel)}); if (!el) return false; el.scrollIntoView({block:'start'}); window.scrollBy(0, -12); return true; })()`);
const h1 = () => p.eval('document.querySelector("h1") && document.querySelector("h1").textContent');
const text = (sel) => p.eval(`(() => { const el = document.querySelector(${JSON.stringify(sel)}); return el ? el.innerText : null; })()`);
const resetPrefs = () => p.eval(`(() => { try { localStorage.removeItem('wj-prefs'); } catch (e) {} W.prefs = { font: '100', contrast: 'normal', motion: 'normal', speak: 'off', rate: '1' }; W.applyPrefs(); return true; })()`);
async function login(label) {
  await p.goto(base + '/#/start');
  await p.waitFor('document.querySelector("h1") && document.querySelector("h1").textContent === "选择身份"');
  if (label !== '我是店长') await p.click('我是伙伴');
  await p.click(label);
  await p.waitFor('document.querySelector("nav#nav") && !document.querySelector("nav#nav").hidden && document.querySelector("h1") && document.querySelector("h1").textContent !== "选择身份"');
  await sleep(400);
}
async function command(t) {
  await p.eval(`if (document.querySelector('#speech').hidden) document.querySelector('#open-voice').click(); document.querySelector('#cmd').value = ''`);
  await p.type('#cmd', t);
  await p.eval(`document.querySelector('#cmdform').requestSubmit()`);
  await p.waitFor(`(() => { const o = document.querySelector('#cmd-out'); return o && !o.textContent.startsWith('正在理解'); })()`, 40000);
  return text('#cmd-out');
}
async function confirmDialog() {
  await p.waitFor('document.querySelector("#confirm").open');
  const msg = await text('#confirm-text');
  await p.key('Enter');
  await p.waitFor('!document.querySelector("#confirm").open');
  return msg;
}

try {
  if (mode === 'ai' || mode === 'full') {
    // ---------- 起始页 ----------
    await p.goto(base + '/#/start');
    await p.waitFor('document.querySelector("h1") && document.querySelector("h1").textContent === "选择身份"');
    await resetPrefs();
    log.ax.start = await p.axSummary();
    await shot('00_选择身份_20位虚构伙伴.png');

    // ---------- 店长：排班总览 ----------
    await login('我是店长');
    await p.waitFor('document.querySelectorAll(".checklist li").length >= 8');
    await p.click('核验详情','summary');
    const checks = await p.eval('[...document.querySelectorAll(".checklist li")].map(li => li.textContent.replace(/\\s+/g, " "))');
    if (!checks.slice(0,8).every(t=>t.includes('通过：') && !t.includes('未通过'))) throw new Error('核验异常');
    step('店长排班核验', { checks });
    log.ax.schedule = await p.axSummary();
    await shot('01_排班总览_8项核验全部通过.png');
    await p.click('核验详情','summary');
    await scrollTo('#gap-h'); await shot('14_缺口与可顶班人选.png');
    const gaps = await p.eval('[...document.querySelectorAll(".gaps > li")].map(li => li.textContent.replace(/\\s+/g, " "))');
    step('缺口列表', { gaps });
    await scrollTo('#tl-h');
    await p.eval('document.querySelector("#tab-5").click()');
    await sleep(300);
    await shot('02_每日排班时间轴_缺口醒目.png');
    // 班次详情：为什么这样排 + 换班核验（换到明天：班次还没开始才能换人）
    const tomorrow = await p.eval('((new Date(Date.now() + 8 * 3600000).getUTCDay() + 6) % 7 + 1) % 7');
    await p.eval(`document.querySelector("#tab-${tomorrow}").click()`);
    await sleep(300);
    await p.eval('document.querySelector("#day-panel .shift-btn").click()');
    await p.waitFor('document.querySelector("#sheet").open && document.querySelector("#sheet .why p") && !document.querySelector("#sheet .why").textContent.includes("正在整理")', 40000);
    await p.waitFor('document.querySelector("#swap-to")', 20000);
    const why = await text('#sheet .why');
    const bad = await p.eval(`(() => { const s = document.querySelector('#swap-to'); const o = [...s.options].find(x => x.text.startsWith('✗')); if (!o) return null; s.value = o.value; return o.text; })()`);
    if (bad) {
      await p.click('确认换班');
      await p.waitFor('document.querySelector("#sheet .result .notice")', 15000);
    }
    const swapResult = await text('#sheet .result');
    step('班次详情', { why: why.slice(0, 200), badChoice: bad, swapResult });
    await shot('07_班次详情_为什么这样排与换班核验.png');
    await p.key('Escape');
    await p.waitFor('!document.querySelector("#sheet").open');

    // ---------- 店长问答 ----------
    await p.goto(base + '/#/ask');
    await p.waitFor('document.querySelector("h1").textContent === "排班问答"');
    await p.click('周二下午谁能顶迎宾？');
    await p.waitFor('document.querySelector("#answer-text")', 40000);
    const ans = await text('.answer');
    step('店长问答（完整流程）', { answer: ans.replace(/\s+/g, ' ').slice(0, 400) });
    await shot('09_店长问答_AI理解问题_程序给出依据.png');

    // ---------- 待确认 ----------
    await p.goto(base + '/#/payroll');
    await p.waitFor('document.querySelector("#pend-h")');
    const pend = await text('#pend-h');
    step('待确认', { pend });
    await shot('11_结算_待确认忘记下岗.png');
    if (await p.eval('!!document.querySelector(".pendform")')) {
      await p.eval(`document.querySelector('.pendform input[type=text]').value = '本人说明已按时下岗'`);
      await p.eval(`document.querySelector('.pendform').requestSubmit()`);
      await p.waitFor('document.querySelector("#msgtext").textContent.startsWith("已确认")', 15000);
      step('店长确认下岗时间', { msg: await text('#msgtext') });
    }

    // ---------- 伙伴：大字 + 指令上岗 ----------
    await p.click('切换身份');
    await login('林小禾');
    await p.waitFor('document.querySelector("#clock-state")');
    await p.click('无障碍设置'); await p.click('大字');
    await sleep(300);
    const r1 = await command('我今天几点上班');
    step('指令：我今天几点上班', { result: r1, msg: await text('#msgtext') });
    await p.eval(`if (document.querySelector('#speech').hidden) document.querySelector('#open-voice').click(); document.querySelector('#cmd').value = ''`);
    await p.type('#cmd', '上岗');
    await p.eval(`document.querySelector('#cmdform').requestSubmit()`);
    await p.waitFor('document.querySelector("#confirm").open', 20000);
    await shot('03_伙伴今天_大字_语音指令上岗先确认.png');
    const c1 = await text('#confirm-text');
    await p.key('Enter');
    await p.waitFor('document.querySelector("#clock-state").textContent.includes("上岗中")', 15000);
    step('上岗（指令 + 确认）', { confirm: c1, state: await text('#clock-state'), msg: await text('#msgtext') });
    await shot('15_伙伴今天_上岗中.png');
    // 演示时钟快进，完成一段：上岗 → 休息 20 分钟 → 下岗
    await p.click('快进 1 小时'); await p.waitFor('document.querySelector("#clock-state")');
    await sleep(500);
    await command('休息一下'); const c2 = await confirmDialog();
    await p.waitFor('document.querySelector("#clock-state").textContent.includes("休息中")', 15000);
    await p.eval(`fetch('/api/demo/advance', {method:'POST', headers:{'Content-Type':'application/json'}, body: JSON.stringify({minutes: 15})}).then(r => r.ok)`);
    await p.eval(`fetch('/api/demo/advance', {method:'POST', headers:{'Content-Type':'application/json'}, body: JSON.stringify({minutes: 15})}).then(r => r.ok)`);
    await command('休息好了'); const c3 = await confirmDialog();
    await p.waitFor('document.querySelector("#clock-state").textContent.includes("上岗中")', 15000);
    await p.click('快进 1 小时'); await p.waitFor('document.querySelector("#clock-state")');
    await sleep(500);
    await command('下岗'); const c4 = await confirmDialog();
    await p.waitFor('document.querySelector("#msgtext").textContent.startsWith("已下岗")', 15000);
    step('休息与下岗（指令 + 确认）', { confirms: [c2, c3, c4], msg: await text('#msgtext') });
    const pay = await command('这周挣了多少');
    step('指令：这周挣了多少', { result: pay, msg: await text('#msgtext') });
    await p.goto(base + '/#/pay');
    await p.waitFor('document.querySelector("table.data tbody tr")');
    await p.click('无障碍设置'); await p.click('标准字'); await p.click('无障碍设置'); await sleep(200);
    await p.eval('document.querySelectorAll(".calculation").forEach(e=>e.open=true)'); await scrollTo('.receipt');
    const lastLine = await p.eval('(() => { const rows = [...document.querySelectorAll("table.data tbody tr")]; return rows[rows.length - 1].innerText.replace(/\\s+/g, " "); })()');
    step('结算单最后一行', { lastLine });
    await shot('05_结算单_逐行明细与结算规则.png');

    // ---------- 可工作时段：一句话 → 确认后保存 ----------
    await p.goto(base + '/#/availability');
    await p.waitFor('document.querySelector("#avail-text")');
    await p.type('#avail-text', '周一到周三下午两点到六点，周五上午九点到十二点，周末不行');
    await p.click('整理成时段');
    await p.waitFor('document.querySelector(".preview h3")', 40000);
    const prev = await text('.preview');
    step('一句话整理可工作时段（完整流程）', { preview: prev.replace(/\s+/g, ' ').slice(0, 300) });
    await scrollTo('.preview'); await shot('10_一句话说时段_确认后才保存.png');
    await p.click('放弃');

    // ---------- 键盘走查 + 无障碍树（伙伴今天页）----------
    await p.goto(base + '/#/today');
    await p.waitFor('document.querySelector("#clock-state")');
    log.ax.today = await p.axSummary();
    await p.eval('document.activeElement.blur(); window.scrollTo(0,0); document.body.focus()');
    for (let i = 0; i < 16; i++) { await p.key('Tab'); log.keyboard.push(await p.focused()); }
    // 用键盘按“上岗”：找到焦点落在“上岗”按钮时按回车
    await p.eval('document.querySelector(".bigbtns button").focus()');
    const fb = await p.focused();
    await p.key('Enter');
    await p.waitFor('document.querySelector("#clock-state").textContent.includes("上岗中")', 15000);
    const afterKey = await text('#clock-state');
    await p.eval('document.querySelector(".bigbtns button").focus()');
    const nextBtn = await p.focused();
    step('纯键盘按上岗', { focusedBefore: fb, state: afterKey, focusedAfter: nextBtn });
    await p.eval(`fetch('/api/clock', {method:'POST', headers:{'Content-Type':'application/json'}, body: JSON.stringify({action:'out'})}).then(r => r.ok)`);

    // ---------- 培训打卡：吴子默完成吧台机械臂流程 ----------
    await p.click('切换身份');
    await login('吴子默');
    await p.goto(base + '/#/training/barista');
    await p.waitFor('document.querySelector(".quiz")');
    if (await p.eval('[...document.querySelectorAll("button")].some(b => b.textContent.includes("开始学习（打卡）"))')) await p.click('开始学习（打卡）');
    await p.eval('document.querySelector("#q0o1").click()');
    await p.eval('document.querySelector(".quiz").requestSubmit()');
    await p.waitFor('document.querySelector(".quiz .result p")', 15000);
    const tr = await text('.quiz .result');
    step('培训打卡完成', { result: tr });
    await scrollTo('#quiz-h'); await shot('04_培训打卡_完成后解锁吧台岗位.png');

    // ---------- 店长：下周重排 ----------
    await p.click('切换身份');
    await login('我是店长');
    await p.goto(base + '/#/schedule');
    await p.waitFor('document.querySelectorAll(".checklist li").length >= 8');
    await p.click('下周');
    await p.waitFor('document.querySelector("h1").textContent.includes("下周")');
    const before = await p.eval('[...document.querySelectorAll(".checklist li")].map(li => li.textContent.replace(/\\s+/g, " ")).find(t => t.includes("需求覆盖"))');
    const stale = await p.eval('!!document.querySelector(".notice[role=note]")');
    await p.click('重新排班');
    await confirmDialog();
    await p.waitFor('document.querySelector("#msgtext").textContent.startsWith("已重新排班")', 30000);
    const after = await p.eval('[...document.querySelectorAll(".checklist li")].map(li => li.textContent.replace(/\\s+/g, " ")).find(t => t.includes("需求覆盖"))');
    if (!before || !after || !(await p.eval("!!document.querySelector('.delta')"))) throw new Error('缺少重排对比');
    step('培训后重排下周', { staleBanner: stale, before, after });
    await shot('12_培训后重排下周_缺口减少.png');

    // ---------- 高对比 + 特大字 ----------
    await p.click('切换身份');
    await login('林小禾');
    await p.click('无障碍设置'); await p.click('特大字'); await p.click('高对比'); await p.click('无障碍设置');
    await sleep(400);
    await scrollTo('.clockcard');
    await shot('06_高对比_特大字_伙伴今天.png');
    await resetPrefs();

    // ---------- 手机 ----------
    await p.viewport(390, 844, true);
    await p.goto(base + '/#/today');
    await p.waitFor('document.querySelector("#clock-state")');
    await sleep(400);
    const overflow = await p.eval('document.documentElement.scrollWidth - document.documentElement.clientWidth');
    step('手机宽度横向溢出（像素）', { overflow });
    await shot('08_手机版_伙伴今天.png');
    await p.viewport(1440, 900);
  } else {
    // ---------- AI 关闭：同样的入口全部由规则完成 ----------
    await login('林小禾');
    await resetPrefs();
    const chip = await text('#ai-chip');
    const r1 = await command('我想请个假');
    const r2 = await command('今天的班');
    step('AI 关闭：指令', { chip, unknown: r1, known: r2 });
    await p.goto(base + '/#/availability');
    await p.waitFor('document.querySelector("#avail-text")');
    await p.type('#avail-text', '工作日晚上七点以后都可以，周日全天');
    await p.click('整理成时段');
    await p.waitFor('document.querySelector(".preview h3")', 20000);
    step('AI 关闭：一句话整理时段', { preview: (await text('.preview')).replace(/\s+/g, ' ').slice(0, 300) });
    await p.click('放弃');
    await p.goto(base + '/#/shifts');
    await p.waitFor('document.querySelector(".why-wrap button")');
    await p.eval('document.querySelector(".why-wrap button").click()');
    await p.waitFor('document.querySelector(".why .why-src")', 20000);
    step('AI 关闭：为什么排我这个班', { why: (await text('.why')).replace(/\s+/g, ' ').slice(0, 300) });
    await p.click('切换身份');
    await login('我是店长');
    await p.goto(base + '/#/ask');
    await p.waitFor('document.querySelector("h1").textContent === "排班问答"');
    await p.click('周二下午谁能顶迎宾？');
    await p.waitFor('document.querySelector("#answer-text")', 20000);
    step('AI 关闭：店长问答', { answer: (await text('.answer')).replace(/\s+/g, ' ').slice(0, 400) });
    await shot('13_AI关闭时由规则回答.png');
  }
} catch (e) {
  process.exitCode = 1;
  log.error = String(e && e.stack || e);
  console.error('走查失败：', e);
  try { await p.shot(join(outDir, `_失败现场_${mode}.png`)); } catch { /* 忽略 */ }
} finally {
  writeFileSync(logFile, JSON.stringify(log, null, 2), 'utf8');
  console.log('控制台报错/警告：', log.console.length);
  await p.close();
}
