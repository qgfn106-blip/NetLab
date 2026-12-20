// E2E: round-2 schematic studio (live preview, edit, mirror, add text, screenshot).
import { readFileSync } from 'node:fs';
import path from 'node:path';
import { chromium } from 'playwright-core';
import { beginFlow, startBackend } from './harness.mjs';

const PORT = 8901;
const BASE = `http://127.0.0.1:${PORT}`;
const scene = JSON.parse(readFileSync(new URL('./fixtures/round2_user_scene.json', import.meta.url), 'utf8'));
const ui = JSON.parse(readFileSync(new URL('./fixtures/round2_user_ui.json', import.meta.url), 'utf8'));
const errors = [];
const backend = await startBackend({ port: PORT, name: 'round2_studio' });
let browser;
let flow;
try {
  await fetch(`${BASE}/api/scene`, { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify(scene) });
  await fetch(`${BASE}/api/ui`, { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify(ui) });
  browser = await chromium.launch({ channel: 'msedge' });
  const page = await browser.newPage({ viewport: { width: 1600, height: 1000 } });
  flow = await beginFlow(browser, page, 'round2_studio', errors);
  await page.goto(BASE + '/', { waitUntil: 'networkidle' });
  await page.waitForSelector('#btnRun', { state: 'visible', timeout: 15000 });
  if (await page.locator('#guideClose').isVisible()) await page.locator('#guideClose').click();
  await page.waitForTimeout(300);
  await page.evaluate(() => { const g = document.querySelector('#guide'); if (g) g.style.display = 'none'; });
  await page.waitForTimeout(300);
  await page.screenshot({ path: path.join(flow.dir, 'round2_after_snap.png') });
  await page.locator('#menuItems .menu > button').filter({ hasText: '文件' }).click();
  await page.locator('.menu.open .menu-item').filter({ hasText: '导出原理图 SVG…' }).click();
  await page.waitForSelector('#modalCard .export-preview-canvas[data-state="ready"] svg', { timeout: 15000 });
  await page.locator('#modalCard .modal-actions .btn').filter({ hasText: '打开绘制编辑器' }).click();
  await page.waitForSelector('.schematic-studio', { timeout: 5000 });
  await page.waitForSelector('.schematic-studio-canvas svg', { timeout: 15000 });
  await page.screenshot({ path: path.join(flow.dir, 'studio_open.png') });
  console.log('studio opened; inputs', await page.locator('.schematic-studio-panel .studio-input').count());
  const inputs = page.locator('.schematic-studio-panel .studio-input');
  const nodeSel = page.locator('.schematic-studio-panel select.studio-input').first();
  const opts = await nodeSel.locator('option').evaluateAll((els) => els.map((o) => ({ value: o.value, text: o.textContent || '' })));
  const op = opts.find((o) => o.text.includes('opamp'));
  console.log('opamp option', JSON.stringify(op));
  if (op) await nodeSel.selectOption(op.value);
  await page.waitForTimeout(200);
  await inputs.nth(2).fill('{"element":"opamp","model":"LM741","gain":999}');
  await inputs.nth(4).selectOption('x');
  await page.locator('.schematic-studio-panel .btn.primary').click();
  await page.waitForTimeout(1500);
  await page.screenshot({ path: path.join(flow.dir, 'studio_after_apply.png') });
  console.log('status:', await page.locator('.studio-status').innerText());
  await inputs.nth(5).fill('HELLO TEXT NOTE');
  await page.locator('.schematic-studio-panel .btn').filter({ hasText: '添加文字' }).click();
  await page.waitForTimeout(5000);
  console.log('cnt', await page.evaluate(() => globalThis.__sceneAnnotationCount));
  console.log('canvasText', (await page.locator('.schematic-studio-canvas').innerText()).slice(0, 80));
  console.log('html has', (await page.locator('.schematic-studio-canvas').innerHTML()).includes('HELLO'));
  console.log('texts', JSON.stringify((await page.locator('.schematic-studio-canvas svg text').evaluateAll((els) => els.map((e) => e.textContent || ''))).slice(-5)));
  const has = await page.locator('.schematic-studio-canvas svg text').evaluateAll((els) => els.some((e) => (e.textContent || '').includes('HELLO TEXT NOTE')));
  console.log('annotations contain', has);
  await page.screenshot({ path: path.join(flow.dir, 'studio_after_text.png') });
  console.log('errors', errors.length, errors.slice(0, 3));
  await flow.finish({ status: 'ok' });
} catch (e) {
  console.error('FAIL', e);
  if (flow) await flow.finish({ status: 'fail', error: e });
  process.exitCode = 1;
} finally {
  if (browser) await browser.close().catch(() => {});
  await backend.stop();
}








