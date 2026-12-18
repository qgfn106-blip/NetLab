// M3：导出请求构造（export_request.ts）的纯函数单测。
// 预览与最终导出共用 schematicExportUrl，因此这里锁死参数顺序、解析规则与夹取范围。
import test from 'node:test';
import assert from 'node:assert/strict';
import {
  EXPORT_MARGIN,
  EXPORT_PREVIEW_HEADER,
  EXPORT_SCALE,
  clampMargin,
  clampScale,
  defaultExportChoice,
  formatForMode,
  resolvedExportStyle,
  schematicExportQuery,
  schematicExportUrl,
} from '../app/export_request.js';

const classicContext = { projectStyle: 'classic', projectName: '分压 电路', networkName: '主网络' };
const gbContext = { projectStyle: 'gb', projectName: '放大电路', networkName: 'VOUT' };

test('defaultExportChoice：桌面可用时默认走原生保存对话框', () => {
  const choice = defaultExportChoice(classicContext, 'schematic', true);
  assert.equal(choice.renderer, 'schemdraw');
  assert.equal(choice.style, 'follow-project');
  assert.equal(choice.mode, 'schematic');
  assert.equal(choice.format, 'svg');
  assert.equal(choice.destination, 'desktop-save-dialog');
  assert.equal(choice.route, 'orthogonal');
  assert.equal(choice.includeValues, true);
  assert.equal(choice.margin, 18);
  assert.equal(choice.scale, 1);
  assert.equal(choice.title, '分压 电路');
  assert.equal(choice.subtitle, '主网络');
});

test('defaultExportChoice：无桌面桥回退浏览器下载，场景数据默认 JSON', () => {
  const choice = defaultExportChoice(gbContext, 'scene-data', false);
  assert.equal(choice.destination, 'browser-download');
  assert.equal(choice.mode, 'scene-data');
  assert.equal(choice.format, 'json');
  assert.equal(choice.style, 'follow-project');
});

test('formatForMode：原理图只能 SVG，场景数据只能 JSON', () => {
  assert.equal(formatForMode('schematic'), 'svg');
  assert.equal(formatForMode('scene-data'), 'json');
});

test('resolvedExportStyle：跟随工程解析为工程当前风格，显式选择覆盖工程', () => {
  assert.equal(resolvedExportStyle('follow-project', classicContext), 'classic');
  assert.equal(resolvedExportStyle('follow-project', gbContext), 'gb');
  assert.equal(resolvedExportStyle('gb', classicContext), 'gb');
  assert.equal(resolvedExportStyle('classic', gbContext), 'classic');
});

test('clampMargin / clampScale：越界夹取、非法值回退默认、按步长精度取整', () => {
  assert.deepEqual(EXPORT_MARGIN, { min: 0, max: 120, step: 1, initial: 18 });
  assert.deepEqual(EXPORT_SCALE, { min: 0.25, max: 4, step: 0.05, initial: 1 });
  assert.equal(clampMargin(-5), 0);
  assert.equal(clampMargin(500), 120);
  assert.equal(clampMargin(18.04), 18);
  assert.equal(clampMargin(18.06), 18.1);
  assert.equal(clampMargin(Number.NaN), 18);
  assert.equal(clampMargin(Number.POSITIVE_INFINITY), 18);
  assert.equal(clampMargin(undefined), 18);
  assert.equal(clampScale(0.01), 0.25);
  assert.equal(clampScale(99), 4);
  assert.equal(clampScale(1.234), 1.23);
  assert.equal(clampScale(Number.NaN), 1);
});

test('schematicExportQuery：固定参数顺序、解析样式、裁剪名称、布尔与夹取', () => {
  const choice = {
    ...defaultExportChoice(classicContext, 'schematic', false),
    style: 'follow-project',
  };
  assert.equal(
    schematicExportQuery(choice, classicContext),
    'name=%E5%88%86%E5%8E%8B+%E7%94%B5%E8%B7%AF&network=%E4%B8%BB%E7%BD%91%E7%BB%9C&style=classic&route=orthogonal&values=true&margin=18&scale=1',
  );
  const params = new URLSearchParams(schematicExportQuery(choice, classicContext));
  assert.deepEqual([...params.keys()], ['name', 'network', 'style', 'route', 'values', 'margin', 'scale']);
  assert.equal(params.get('style'), 'classic');
});

test('schematicExportQuery：显式 GB、直连走线、隐藏参数值、越界留白/缩放被夹取', () => {
  const choice = {
    ...defaultExportChoice(gbContext, 'schematic', false),
    style: 'gb',
    route: 'free',
    includeValues: false,
    margin: 999,
    scale: 0.01,
  };
  const query = schematicExportQuery(choice, classicContext);
  const params = new URLSearchParams(query);
  assert.equal(params.get('style'), 'gb');
  assert.equal(params.get('route'), 'free');
  assert.equal(params.get('values'), 'false');
  assert.equal(params.get('margin'), '120');
  assert.equal(params.get('scale'), '0.25');
  // 名称取工程上下文（不是 choice.title 自由输入）；首尾空白被裁掉。
  assert.equal(params.get('name'), '放大电路');
  assert.equal(params.get('network'), 'VOUT');
});

test('schematicExportUrl：预览与导出使用同一路径与同一查询串', () => {
  const choice = {
    ...defaultExportChoice(classicContext, 'schematic', false),
    style: 'classic',
    margin: 36,
    scale: 1.5,
  };
  const url = schematicExportUrl(choice, classicContext);
  assert.ok(url.startsWith('/api/export/schematic?'));
  assert.equal(url, `/api/export/schematic?${schematicExportQuery(choice, classicContext)}`);
  assert.equal(EXPORT_PREVIEW_HEADER, 'X-Netlab-Preview');
});

test('schematicExportQuery：名称与网络名首尾空白裁掉，空值保留空参数', () => {
  const emptyContext = { projectStyle: 'gb', projectName: '  未命名工程  ', networkName: '  ' };
  const choice = defaultExportChoice(emptyContext, 'schematic', false);
  const params = new URLSearchParams(schematicExportQuery(choice, emptyContext));
  assert.equal(params.get('name'), '未命名工程');
  assert.equal(params.get('network'), '');
  assert.equal(params.get('style'), 'gb');
});
