// 2026-12-18 原理图反馈 e2e：classic 符号/几何回退、预览场景指纹刷新、预览内快速编辑。
import { readFileSync } from 'node:fs';
import { chromium } from 'playwright-core';
import { beginFlow, startBackend } from './harness.mjs';

const PORT = Number(process.env.E2E_PORT || 8896);
const BASE = `http://127.0.0.1:${PORT}`;
const errors = [];
const SCENE = JSON.parse(
  readFileSync(new URL('../../netlab/tests/fixtures/schematic_export/two_bjt_regulator.json', import.meta.url), 'utf8'),
);

function assert(condition, message) {
  if (!condition) throw new Error(message);
}

const backend = await startBackend({ port: PORT, name: 'schematic_ux_feedback' });
let browser;
let flow;
let failure = null;
try {
  const imported = await fetch(`${BASE}/api/scene`, {
    method: 'POST',
    headers: { 'content-type': 'application/json' },
    body: JSON.stringify(SCENE),
  });
  if (!imported.ok) throw new Error(`scene import failed: ${imported.status}`);

  const launchOpts = process.env.E2E_CHANNEL ? { channel: process.env.E2E_CHANNEL } : {};
  try {
    browser = await chromium.launch(launchOpts);
  } catch (error) {
    if (process.env.E2E_CHANNEL) throw error;
    browser = await chromium.launch({ channel: 'msedge' });
  }
  const page = await browser.newPage({ viewport: { width: 1440, height: 900 }, acceptDownloads: true });
  flow = await beginFlow(browser, page, 'schematic_ux_feedback', errors);
  await page.goto(BASE + '/', { waitUntil: 'networkidle' });
  await page.waitForSelector('#btnRun', { state: 'visible', timeout: 15000 });
  if (await page.locator('#guideClose').isVisible()) await page.locator('#guideClose').click();

  // 1) classic 模式恢复旧方框几何（GB 模式才用 gb.json 的符号包围盒）。
  const dims = await page.evaluate(() => {
    const s = window.__netlabDebug.state;
    const device = s.scene.nodes.find((n) => n.kind === 'device' && n.params?.element === 'npn');
    s.ui.symbol = 'gb';
    const gb = window.__netlabDebug.nodeRect(device);
    s.ui.symbol = 'classic';
    const classic = window.__netlabDebug.nodeRect(device);
    const k = s.view.k;
    return { gb: { w: gb.w / k, h: gb.h / k }, classic: { w: classic.w / k, h: classic.h / k } };
  });
  assert(dims.gb.w !== dims.classic.w || dims.gb.h !== dims.classic.h,
    `GB 与 classic 的器件几何应不同: ${JSON.stringify(dims)}`);
  assert(dims.classic.w === 120 && dims.classic.h === 64,
    `classic 应为旧方框尺寸 120x64: ${JSON.stringify(dims.classic)}`);
  await page.evaluate(() => { window.__netlabDebug.state.needsDraw = true; });
  await page.waitForTimeout(200);

  // 2) 打开导出预览（GB 样式，带参数值）。
  await page.evaluate(() => { window.__netlabDebug.state.ui.symbol = 'gb'; });
  await page.locator('#menuItems .menu > button').filter({ hasText: '文件' }).click();
  await page.locator('.menu.open .menu-item').filter({ hasText: '导出原理图 SVG…' }).click();
  const dialog = page.locator('#modalCard');
  await dialog.waitFor({ state: 'visible', timeout: 4000 });
  await page.waitForSelector('#modalCard .export-preview-canvas[data-state="ready"] svg', { timeout: 15000 });
  const previewText = () => dialog.locator('.export-preview-canvas').innerText();
  assert((await previewText()).includes('1000Ω'), '初始预览应含电阻参数 1000Ω');

  // 3) 改数据 → 预览自动刷新（无需改任何导出选项）。
  const rid = await page.evaluate(() => {
    const s = window.__netlabDebug.state;
    return s.scene.nodes.find((n) => n.kind === 'device' && n.params?.element === 'resistor').id;
  });
  await page.evaluate(async (id) => {
    const res = await fetch(`/api/nodes/${encodeURIComponent(id)}`, {
      method: 'PATCH',
      headers: { 'content-type': 'application/json' },
      body: JSON.stringify({ params: { element: 'resistor', R: 4321 } }),
    });
    const body = await res.json();
    const s = window.__netlabDebug.state;
    const index = s.scene.nodes.findIndex((n) => n.id === id);
    s.scene.nodes[index] = body.node;
    s.scene.revision = body.revision ?? (s.scene.revision ?? 0) + 1;
  }, rid);
  await page.waitForFunction(() => document.querySelector('#modalCard .export-preview-canvas')?.innerText.includes('4321Ω'), null, { timeout: 15000 });
  assert((await previewText()).includes('4321Ω'), '改数据后预览应自动出现 4321Ω');

  // 4) 预览内快速编辑：选器件 → 改参数 → 应用 → 预览刷新。
  await dialog.locator('details.export-quick-edit summary').click();
  await dialog.locator('select[data-role="quick-node"]').selectOption(rid);
  await dialog.locator('input[data-role="quick-name"]').fill('R_UX_TEST');
  await dialog.locator('textarea[data-role="quick-params"]').fill('{"element":"resistor","R":7777}');
  await dialog.locator('button[data-role="quick-apply"]').click();
  await page.waitForFunction(() => document.querySelector('[data-role="quick-status"]')?.textContent.includes('已应用'), null, { timeout: 10000 });
  await page.waitForFunction(() => document.querySelector('#modalCard .export-preview-canvas')?.innerText.includes('7777Ω'), null, { timeout: 15000 });
  const afterEdit = await page.evaluate((id) => {
    const n = window.__netlabDebug.state.scene.nodes.find((x) => x.id === id);
    return { name: n.name, r: n.params.R };
  }, rid);
  assert(afterEdit.name === 'R_UX_TEST' && afterEdit.r === 7777, `快速编辑应写回场景: ${JSON.stringify(afterEdit)}`);
  await page.screenshot({ path: `${flow.dir}/schematic_ux_feedback.png` });

  if (errors.length) throw new Error(`console errors: ${errors.join(' | ')}`);
  await flow.finish({ status: 'ok' });
  console.log('schematic UX feedback e2e: OK (classic geometry, live preview refresh, quick edit)');
} catch (error) {
  failure = error;
  if (flow) await flow.finish({ status: 'fail', error });
  throw error;
} finally {
  if (browser) await browser.close().catch(() => {});
  await backend.stop();
}
void failure;
