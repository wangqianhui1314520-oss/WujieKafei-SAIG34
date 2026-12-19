// 把本地 HTML 打印成 PDF（无头 Edge/Chrome，A4，带背景色）。
// 用法：node scripts/pdf.mjs 交付资料/一页说明.html 交付资料/一页说明.pdf
import { writeFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { pathToFileURL } from 'node:url';
import { launch, sleep } from './cdp.mjs';

const [src, out] = process.argv.slice(2);
const p = await launch({ port: 9336 });
try {
  await p.send('Page.enable');
  await p.goto(pathToFileURL(resolve(src)).href);
  await p.waitFor('document.readyState === "complete"');
  await sleep(600);
  const r = await p.send('Page.printToPDF', { printBackground: true, preferCSSPageSize: true, displayHeaderFooter: false });
  writeFileSync(out, Buffer.from(r.data, 'base64'));
  console.log('已生成', out);
} finally {
  await p.close();
}
