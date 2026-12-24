// E2E: 独立原理图编辑器（standalone）— import → 拖动/旋转/镜像/走线/文本/图层 → 导出 SVG，全程零写回。
import { readFileSync } from 'node:fs';
import path from 'node:path';
import { chromium } from 'playwright-core';
import { beginFlow, startBackend } from './harness.mjs';

const PORT = 8901;
const BASE = `http://127.0.0.1:${PORT}`;
const scene = JSON.parse(readFileSync(new URL('./fixtures/round2_user_scene.json', import.meta.url), 'utf8'));
const ui = JSON.parse(readFileSync(new URL('./fixtures/round2_user_ui.json', import.meta.url), 'utf8'));
const errors = [];
const backend = await startBackend({ port: PORT, name: 'schematic_studio_standalone' });
let browser;
let flow;
try {
  await fetch(`${BASE}/api/scene`, { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify(scene) });
  await fetch(`${BASE}/api/ui`, { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify(ui) });
  browser = await chromium.launch({ channel: 'msedge' });
  const page = await browser.newPage({ viewport: { width: 1600, height: 1000 } });
  flow = await beginFlow(browser, page, 'schematic_studio_standalone', errors);
  await page.goto(BASE + '/', { waitUntil: 'networkidle' });
  await page.waitForSelector('#btnRun', { state: 'visible', timeout: 15000 });
  if (await page.locator('#guideClose').isVisible().catch(() => false)) await page.locator('#guideClose').click();
  await page.evaluate(() => { const g = document.querySelector('#guide'); if (g) g.style.display = 'none'; });
  await page.waitForTimeout(300);

  const stateBefore = await page.evaluate(async () => (await fetch('/api/state')).json());
  const revBefore = stateBefore.scene?.revision;

  await page.locator('#menuItems .menu > button').filter({ hasText: '文件' }).click();
  await page.locator('.menu.open .menu-item').filter({ hasText: '导出原理图 SVG…' }).click();
  await page.waitForSelector('#modalCard .export-preview-canvas[data-state="ready"] svg', { timeout: 15000 });
  await page.locator('#modalCard .modal-actions .btn').filter({ hasText: '打开绘制编辑器' }).click();
  await page.waitForSelector('.schematic-studio', { timeout: 5000 });
  await page.waitForSelector('.studio-svg-stage [data-dev-id]', { timeout: 15000 });
  await page.screenshot({ path: path.join(flow.dir, 'studio_open.png') });

  const devCount = await page.locator('.studio-svg-stage [data-dev-id]').count();
  const wireCount = await page.locator('.studio-svg-stage [data-wire-id]').count();
  const layerRows = await page.locator('.studio-layer-row').count();
  console.log('studio opened; devices', devCount, 'wires', wireCount, 'layerRows', layerRows);
  if (devCount < 1 || wireCount < 1 || layerRows !== 5) throw new Error('studio did not import scene layers');

  // 记录打开后的所有非只读请求，整段流程必须零写回。
  const mutations = [];
  page.on('request', (req) => {
    if (!['GET', 'HEAD', 'OPTIONS'].includes(req.method())) mutations.push(`${req.method()} ${req.url()}`);
  });

  // 1) 拖动一个元件（自动居中后部分元件在可视区外，挑一个中心可见的）
  const devPick = await page.evaluate(() => {
    const r = document.querySelector('.studio-svg-stage').getBoundingClientRect();
    const els = [...document.querySelectorAll('.studio-svg-stage [data-dev-id]')];
    return els.findIndex((el) => {
      const b = el.getBoundingClientRect();
      const cx = b.x + b.width / 2, cy = b.y + b.height / 2;
      return cx > r.left + 20 && cx < r.right - 20 && cy > r.top + 20 && cy < r.bottom - 20
        && document.elementFromPoint(cx, cy)?.closest('[data-dev-id]') === el;
    });
  });
  console.log('visible device index', devPick);
  if (devPick < 0) throw new Error('no visible device to drag');
  const firstDev = page.locator('.studio-svg-stage [data-dev-id]').nth(devPick);
  const devId = await firstDev.getAttribute('data-dev-id');
  const beforeDev = await firstDev.evaluate((el) => el.innerHTML);
  const db = await firstDev.boundingBox();
  await page.mouse.move(db.x + db.width / 2, db.y + db.height / 2);
  await page.mouse.down();
  await page.mouse.move(db.x + db.width / 2 + 40, db.y + db.height / 2 + 20, { steps: 6 });
  await page.mouse.up();
  const afterDrag = await page.locator(`.studio-svg-stage [data-dev-id="${devId}"]`).evaluate((el) => el.innerHTML);
  console.log('drag changed', afterDrag !== beforeDev);
  if (afterDrag === beforeDev) throw new Error('device drag had no effect');

  // 2) 旋转 90°（刚拖过的元件仍为选中态）
  const beforeRotate = afterDrag;
  await page.locator('.studio-toolbar .btn').filter({ hasText: '旋转90°' }).click();
  const afterRotate = await page.locator(`.studio-svg-stage [data-dev-id="${devId}"]`).evaluate((el) => el.innerHTML);
  console.log('rotate changed', afterRotate !== beforeRotate);
  if (afterRotate === beforeRotate) throw new Error('rotate had no effect');

  // 3) 镜像 X
  await page.locator('.studio-toolbar .btn').filter({ hasText: '镜像X' }).click();
  const afterMirror = await page.locator(`.studio-svg-stage [data-dev-id="${devId}"]`).evaluate((el) => el.innerHTML);
  console.log('mirror changed', afterMirror !== afterRotate);
  if (afterMirror === afterRotate) throw new Error('mirror had no effect');

  // 4) 拖动一段导线（改 manual 后保留；同样挑一个中心可见的线段）
  const wirePick = await page.evaluate(() => {
    const r = document.querySelector('.studio-svg-stage').getBoundingClientRect();
    const els = [...document.querySelectorAll('.studio-svg-stage [data-wire-id], .studio-svg-stage [data-wire-hit-id]')];
    return els.findIndex((el) => {
      const b = el.getBoundingClientRect();
      const cx = b.x + b.width / 2, cy = b.y + b.height / 2;
      return cx > r.left + 20 && cx < r.right - 20 && cy > r.top + 20 && cy < r.bottom - 20
        && document.elementFromPoint(cx, cy)?.closest('[data-wire-id],[data-wire-hit-id]') === el;
    });
  });
  console.log('visible wire index', wirePick);
  if (wirePick < 0) throw new Error('no visible wire to drag');
  const firstWire = page.locator('.studio-svg-stage [data-wire-id], .studio-svg-stage [data-wire-hit-id]').nth(wirePick);
  const wireId = (await firstWire.getAttribute('data-wire-id')) || (await firstWire.getAttribute('data-wire-hit-id'));
  const seg = await firstWire.getAttribute('data-seg');
  const beforeWire = await firstWire.evaluate((el) => [el.getAttribute('x1'), el.getAttribute('y1'), el.getAttribute('x2'), el.getAttribute('y2')].join(','));
  const wb = await firstWire.boundingBox();
  await page.mouse.move(wb.x + wb.width / 2, wb.y + wb.height / 2);
  await page.mouse.down();
  await page.mouse.move(wb.x + wb.width / 2, wb.y + wb.height / 2 + 20, { steps: 5 });
  await page.mouse.up();
  const afterWire = await page.locator(`.studio-svg-stage [data-wire-id="${wireId}"][data-seg="${seg}"]`).evaluate((el) => [el.getAttribute('x1'), el.getAttribute('y1'), el.getAttribute('x2'), el.getAttribute('y2')].join(','));
  console.log('wire drag changed', afterWire !== beforeWire);
  if (afterWire === beforeWire) throw new Error('wire drag had no effect');

  // 5) 添加文字标注
  await page.locator('.schematic-studio-panel input.studio-input').fill('E2E TEXT HELLO');
  await page.locator('.schematic-studio-panel .btn').filter({ hasText: '添加文字' }).click();
  const textCount = await page.locator('.studio-svg-stage [data-text-id]').count();
  const textVisible = await page.locator('.studio-svg-stage').textContent() || '';
  console.log('text added', textCount, textVisible.includes('E2E TEXT HELLO'));
  if (textCount !== 1 || !textVisible.includes('E2E TEXT HELLO')) throw new Error('text add failed');

  // 6) 图层：隐藏「自由文字标注」→ 文本消失，再恢复
  const annRow = page.locator('.studio-layer-row').filter({ hasText: '自由文字标注' });
  await annRow.locator('input').first().uncheck();
  const hiddenCount = await page.locator('.studio-svg-stage [data-text-id]').count();
  await annRow.locator('input').first().check();
  const shownCount = await page.locator('.studio-svg-stage [data-text-id]').count();
  console.log('layer toggle', hiddenCount, '->', shownCount);
  if (hiddenCount !== 0 || shownCount !== 1) throw new Error('layer toggle failed');

  await page.screenshot({ path: path.join(flow.dir, 'studio_after_edit.png') });

  // 7) 导出 SVG（本地 Blob 下载，不走网络、不写回）
  const [download] = await Promise.all([
    page.waitForEvent('download', { timeout: 10000 }),
    page.locator('.studio-toolbar .btn').filter({ hasText: '导出 SVG' }).click(),
  ]);
  const outPath = path.join(flow.dir, 'studio_export.svg');
  await download.saveAs(outPath);
  const exported = readFileSync(outPath, 'utf8');
  console.log('exported svg bytes', exported.length, 'has text', exported.includes('E2E TEXT HELLO'), 'has dev', exported.includes('data-dev-id'));
  if (!exported.includes('E2E TEXT HELLO') || !exported.includes('data-dev-id')) throw new Error('exported svg missing edited content');

  // 8) 零写回：服务端 scene revision 不变，且全程无写请求
  const stateAfter = await page.evaluate(async () => (await fetch('/api/state')).json());
  console.log('revision unchanged', stateAfter.scene?.revision === revBefore, 'mutating requests', mutations.length);
  if (stateAfter.scene?.revision !== revBefore) throw new Error('studio wrote back to server state');
  if (mutations.length) throw new Error('unexpected writes: ' + mutations.join(', '));
  console.log('errors', errors.length, errors.slice(0, 3));
  if (errors.length) throw new Error('console errors: ' + errors.join(' | '));
  await flow.finish({ status: 'ok' });
} catch (e) {
  console.error('FAIL', e);
  if (flow) await flow.finish({ status: 'fail', error: e });
  process.exitCode = 1;
} finally {
  if (browser) await browser.close().catch(() => {});
  await backend.stop();
}
