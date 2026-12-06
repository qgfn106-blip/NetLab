// 插件中心真实浏览器验收：从顶部菜单打开、列表、九标签、权限/依赖/诊断可见。
import { setTimeout as sleep } from 'node:timers/promises';
import { chromium } from 'playwright-core';
import { beginFlow, startBackend } from './harness.mjs';

const PORT = Number(process.env.E2E_PLUGIN_CENTER_PORT || 8897);
const BASE = `http://127.0.0.1:${PORT}`;
const errors = [];

async function waitHealth(timeoutMs = 30000) {
  const started = Date.now();
  while (Date.now() - started < timeoutMs) {
    try {
      const res = await fetch(`${BASE}/api/health`);
      if (res.ok) return;
    } catch {}
    await sleep(300);
  }
  throw new Error('server did not become healthy');
}

const backend = await startBackend({ port: PORT, name: 'plugin_center' });
let browser;
let flow;
let failure = null;
try {
  await waitHealth();
  const launchOpts = process.env.E2E_CHANNEL ? { channel: process.env.E2E_CHANNEL } : {};
  try {
    browser = await chromium.launch(launchOpts);
  } catch (error) {
    if (process.env.E2E_CHANNEL) throw error;
    browser = await chromium.launch({ channel: 'msedge' });
  }
  const page = await browser.newPage();
  page.on('pageerror', (error) => errors.push(String(error)));
  page.on('console', (msg) => { if (msg.type() === 'error') errors.push(msg.text()); });
  flow = await beginFlow(browser, page, 'plugin_center', errors);

  await page.goto(BASE + '/', { waitUntil: 'networkidle' });
  await page.waitForSelector('#btnRun', { state: 'visible', timeout: 15000 });
  await page.waitForFunction(() => document.querySelectorAll('#menuItems > *').length > 0, null, { timeout: 5000 });
  const close = page.locator('#guideClose');
  if (await close.isVisible().catch(() => false)) await close.click().catch(() => {});
  await page.waitForFunction(() => {
    const guide = document.querySelector('#guide');
    if (!guide) return true;
    const style = getComputedStyle(guide);
    return style.display === 'none' || style.visibility === 'hidden'
      || Number(style.opacity) === 0 || guide.classList.contains('hidden');
  }, null, { timeout: 6000 }).catch(() => {});
  await page.evaluate(() => {
    const guide = document.querySelector('#guide');
    if (guide) guide.style.setProperty('display', 'none', 'important');
  });

  await page.locator('#menuItems .menu > button', { hasText: '插件' }).click();
  await page.locator('.menu-panel .menu-item', { hasText: '插件中心' }).click();
  await page.waitForSelector('.plugin-center', { state: 'visible', timeout: 10000 });

  const title = await page.locator('.plugin-center .pc-title h2').textContent();
  if (title !== '插件中心') throw new Error('plugin center title mismatch: ' + title);
  await page.waitForSelector('.plugin-center .pc-plugin-item', { timeout: 15000 });
  const pluginCount = await page.locator('.plugin-center .pc-plugin-item').count();
  if (pluginCount < 1) throw new Error('plugin list is empty');

  await page.locator('.plugin-center .pc-plugin-item').first().click();
  await page.waitForSelector('.plugin-center .pc-tabs', { timeout: 10000 });
  const tabCount = await page.locator('.plugin-center .pc-tab').count();
  if (tabCount !== 10) throw new Error(`expected 10 plugin center tabs, got ${tabCount}`);

  await page.locator('.plugin-center .pc-tab', { hasText: '权限' }).click();
  await page.waitForSelector('.plugin-center .pc-main .pc-section', { timeout: 5000 });
  const permissionText = await page.locator('.plugin-center .pc-main').innerText();
  if (!permissionText.includes('权限清单') || !permissionText.includes('manifest 闸门')) {
    throw new Error('permission tab missing manifest gate copy: ' + permissionText.slice(0, 300));
  }

  await page.locator('.plugin-center .pc-tab', { hasText: '安全' }).click();
  await page.waitForSelector('.plugin-center .pc-main .pc-section', { timeout: 5000 });
  const securityText = await page.locator('.plugin-center .pc-main').innerText();
  if (!securityText.includes('信任与隔离能力') || !securityText.includes('安全模式')) {
    throw new Error('security tab missing trust/security mode: ' + securityText.slice(0, 300));
  }

  await page.locator('.plugin-center .pc-tab', { hasText: '依赖' }).click();
  await page.waitForSelector('.plugin-center .pc-main .pc-section', { timeout: 5000 });
  if (!(await page.locator('.plugin-center .pc-main').innerText()).includes('依赖明细')) {
    throw new Error('dependency tab missing detail section');
  }

  await page.locator('.plugin-center .pc-tab', { hasText: '诊断' }).click();
  await page.waitForTimeout(300);
  const diagText = await page.locator('.plugin-center .pc-main').innerText();
  if (!diagText) throw new Error('diagnostics tab is empty');

  await page.locator('.plugin-center .pc-header-actions button', { hasText: '关闭' }).click();
  await page.waitForFunction(() => !document.querySelector('.plugin-center'), null, { timeout: 5000 });

  if (errors.length) throw new Error('console/page errors:\n' + errors.join('\n'));
  console.log(`OK: plugin center browser flow passed (plugins=${pluginCount}, tabs=${tabCount})`);
} catch (error) {
  failure = error;
  throw error;
} finally {
  if (flow) await flow.finish({ status: failure || errors.length ? 'failed' : 'ok', error: failure });
  if (browser) await browser.close();
  await backend.stop();
}
