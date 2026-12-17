// M3 E2E：真后端下的统一导出窗口（实时 SVG 预览、两栏布局、参数联动、导出一致性）。
import { readFileSync } from 'node:fs';
import path from 'node:path';
import { chromium } from 'playwright-core';
import { beginFlow, startBackend } from './harness.mjs';

const PORT = Number(process.env.E2E_PORT || 8895);
const BASE = `http://127.0.0.1:${PORT}`;
const errors = [];
const SCENE = JSON.parse(
  readFileSync(new URL('../../netlab/tests/fixtures/schematic_export/two_bjt_regulator.json', import.meta.url), 'utf8'),
);

function assert(condition, message) {
  if (!condition) throw new Error(message);
}

function viewBoxOf(svg) {
  const m = /viewBox="([^"]+)"/.exec(svg);
  if (!m) throw new Error('SVG 缺少 viewBox');
  const nums = m[1].trim().split(/[\s,]+/).map(Number);
  if (nums.length !== 4 || nums.some((n) => !Number.isFinite(n))) throw new Error(`viewBox 非法: ${m[1]}`);
  return nums;
}

const backend = await startBackend({ port: PORT, name: 'export_dialog_preview' });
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
  await page.addInitScript(() => {
    window.__saveTexts = [];
    window.netlabDesktop = {
      saveText: (name, text, callback) => {
        window.__saveTexts.push({ name: String(name), text: String(text) });
        callback(`C:/exports/${name}`);
      },
    };
  });

  flow = await beginFlow(browser, page, 'export_dialog_preview', errors);
  await page.goto(BASE + '/', { waitUntil: 'networkidle' });
  await page.waitForSelector('#btnRun', { state: 'visible', timeout: 15000 });
  if (await page.locator('#guideClose').isVisible()) await page.locator('#guideClose').click();

  const isSchematic = (r) => r.url().includes('/api/export/schematic') && r.request().method() === 'GET';
  const isPreview = (r) => Boolean(r.request().headers()['x-netlab-preview']);

  await page.locator('#menuItems .menu > button').filter({ hasText: '文件' }).click();
  await page.locator('.menu.open .menu-item').filter({ hasText: '导出原理图 SVG…' }).click();
  const dialog = page.locator('#modalCard');
  await dialog.waitFor({ state: 'visible', timeout: 4000 });
  await page.waitForSelector('#modalCard .export-preview-canvas[data-state="ready"] svg', { timeout: 15000 });

  // 1) 默认状态：两栏并排，预览为真实后端返回的 SVG，摘要与默认值一致。
  const previewBox = await dialog.locator('.export-preview-pane').boundingBox();
  const formBox = await dialog.locator('.export-form').boundingBox();
  assert(previewBox && formBox, '预览栏与参数栏应可见');
  assert(previewBox.x + previewBox.width <= formBox.x + 1, '预览栏应在参数栏左侧并排（不得上下堆叠）');
  assert(previewBox.width > 300 && formBox.width > 200, '两栏应有实际宽度');
  const baseSvg = await page.evaluate(() => document.querySelector('#modalCard .export-preview-canvas svg').outerHTML);
  const baseBox = viewBoxOf(baseSvg);
  assert(baseSvg.includes('Ω'), '默认预览应显示参数值（含 Ω）');
  const summaryText = await dialog.locator('.export-preview-summary').innerText();
  assert(summaryText.includes('留白 18') && summaryText.includes('1×'), `默认摘要应含留白 18 / 1×：${summaryText}`);
  await page.screenshot({ path: path.join(flow.dir, 'export_dialog_default.png') });

  // 2) 先切到 GB 符号，记下同一内容在默认留白/缩放下的尺寸（GB 符号与经典符号几何不同）。
  const gbWait = page.waitForResponse(
    (r) => isSchematic(r) && isPreview(r)
      && r.url().includes('style=gb') && r.url().includes('route=orthogonal')
      && r.url().includes('values=true') && r.url().includes('margin=18') && r.url().includes('scale=1'),
    { timeout: 15000 },
  );
  await dialog.locator('select[data-role="style"]').selectOption('gb');
  const gbRes = await gbWait;
  const gbBody = await gbRes.json();
  const gbSvg = String(gbBody.svg || '');
  const gbBox = viewBoxOf(gbSvg);

  // 3) 先改走线与参数值（留白/缩放保持默认），确认隐藏参数值后预览不再含 Ω。
  const freeWait = page.waitForResponse(
    (r) => isSchematic(r) && isPreview(r)
      && r.url().includes('style=gb') && r.url().includes('route=free')
      && r.url().includes('values=false') && r.url().includes('margin=18') && r.url().includes('scale=1'),
    { timeout: 15000 },
  );
  await dialog.locator('select[data-role="route"]').selectOption('free');
  await dialog.locator('input[data-role="values"]').uncheck();
  const freeRes = await freeWait;
  const freeSvg = String((await freeRes.json()).svg || '');
  const freeBox = viewBoxOf(freeSvg);
  assert(!freeSvg.includes('Ω'), '关闭参数值后预览不应再含 Ω');
  assert(gbSvg.includes('Ω'), 'GB 符号默认应显示参数值（含 Ω）');

  // 4) 再改留白 40 + 缩放 1.5：宽高各 +2*(40-18)，再整体乘 1.5。
  const tunedWait = page.waitForResponse(
    (r) => isSchematic(r) && isPreview(r)
      && r.url().includes('style=gb') && r.url().includes('route=free')
      && r.url().includes('values=false') && r.url().includes('margin=40') && r.url().includes('scale=1.5'),
    { timeout: 15000 },
  );
  await dialog.locator('input[data-role="margin"]').fill('40');
  await dialog.locator('input[data-role="scale"]').fill('1.5');
  const tunedRes = await tunedWait;
  const tunedBody = await tunedRes.json();
  const tunedSvg = String(tunedBody.svg || '');
  assert(tunedSvg.includes('<svg'), '预览响应应为 SVG 文本');
  await page.waitForFunction(
    () => {
      const t = document.querySelector('#modalCard .export-preview-summary')?.textContent || '';
      return t.includes('GB') && t.includes('直连') && t.includes('隐藏参数值') && t.includes('留白 40') && t.includes('1.5×');
    },
    null,
    { timeout: 5000 },
  );
  const tunedBox = viewBoxOf(tunedSvg);
  const expectW = (freeBox[2] + 44) * 1.5;
  const expectH = (freeBox[3] + 44) * 1.5;
  assert(Math.abs(tunedBox[2] - expectW) < 0.2, `预览宽应随留白/缩放变化: ${tunedBox[2]} vs ${expectW}`);
  assert(Math.abs(tunedBox[3] - expectH) < 0.2, `预览高应随留白/缩放变化: ${tunedBox[3]} vs ${expectH}`);
  await page.waitForFunction(
    (expected) => {
      const raw = document.querySelector('#modalCard .export-preview-canvas svg')?.getAttribute('viewBox') || '';
      const nums = raw.trim().split(/[\s,]+/).map(Number);
      return nums.length === 4 && nums.every((v, i) => Math.abs(v - expected[i]) < 0.2);
    },
    tunedBox,
    { timeout: 5000 },
  );
  await page.screenshot({ path: path.join(flow.dir, 'export_dialog_tuned.png') });

  // 3) 提交导出：导出 URL 必须与最后预览 URL 完全一致，保存的文本与预览响应逐字节一致。
  const exportWait = page.waitForResponse((r) => isSchematic(r) && !isPreview(r), { timeout: 10000 });
  await dialog.locator('.modal-actions .btn.primary').click();
  const exportRes = await exportWait;
  const exportUrl = new URL(exportRes.url());
  const tunedUrl = new URL(tunedRes.url());
  assert(exportUrl.search === tunedUrl.search, `导出 URL 应与预览一致: ${exportUrl.search} vs ${tunedUrl.search}`);
  await page.waitForFunction(() => window.__saveTexts.length === 1, null, { timeout: 8000 });
  const saved = await page.evaluate(() => window.__saveTexts[0]);
  assert(saved.text === tunedSvg, '保存的 SVG 应与最后预览响应逐字节一致');
  assert(saved.name.endsWith('.svg'), `保存文件名应为 .svg: ${saved.name}`);
  await dialog.waitFor({ state: 'hidden', timeout: 5000 });

  assert(errors.length === 0, `控制台错误: ${errors.join(' | ')}`);
  await flow.finish({ status: 'ok' });
  console.log('export dialog preview e2e: OK (two-column, live preview, margin/scale, values, export parity)');
} catch (error) {
  failure = error;
  if (flow) await flow.finish({ status: 'fail', error });
  throw error;
} finally {
  if (browser) await browser.close().catch(() => {});
  await backend.stop();
  if (failure) process.exitCode = 1;
}
