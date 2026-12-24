import test from 'node:test';
import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import path from 'node:path';

const here = path.dirname(fileURLToPath(import.meta.url));
const root = path.resolve(here, '..');
const gbJsonPath = path.resolve(root, '..', 'netlab', 'core', 'compute', 'symbols', 'gb.json');
const gbSource = readFileSync(gbJsonPath, 'utf8');
const gb = JSON.parse(gbSource);
const sha256 = createHash('sha256').update(gbSource, 'utf8').digest('hex');

const data = await import('../app/gb_symbols_data.js');
const symbols = await import('../app/gb_symbols.js');
const generator = await import('../scripts/gen_gb_symbols.mjs');

test('生成物与 gb.json 同源：sha256、kind 集合与渲染内容逐字一致', () => {
  assert.equal(data.GB_SYMBOL_SOURCE_SHA256, sha256);
  assert.equal(generator.GB_SYMBOL_MODULE, path.join(root, 'app', 'gb_symbols_data.ts'));
  assert.equal(generator.renderGbSymbolsModule(gbSource).source, readFileSync(generator.GB_SYMBOL_MODULE, 'utf8'));
  assert.deepEqual(Object.keys(data.GB_SYMBOLS).sort(), Object.keys(gb.symbols).sort());
  assert.equal(Object.keys(data.GB_SYMBOLS).length, 40);
});

test('生成器拒绝不合约的 gb.json', () => {
  assert.throws(() => generator.renderGbSymbolsModule(JSON.stringify({ ...gb, schema: 'bad' })), /schema/);
  assert.throws(() => generator.renderGbSymbolsModule(JSON.stringify({ ...gb, coordinate_system: 'y_down' })), /coordinate_system/);
  const broken = structuredClone(gb);
  delete broken.symbols.resistor.pins;
  assert.throws(() => generator.renderGbSymbolsModule(JSON.stringify(broken)), /resistor/);
});

test('符号偏移与旋转后包围盒（与后端绘制公式一致）', () => {
  assert.deepEqual(symbols.gbSymbolOffset(10, 0, 0), { x: 10, y: 0 });
  const rot90 = symbols.gbSymbolOffset(-20, 0, 90);
  assert.ok(Math.abs(rot90.x) < 1e-9 && Math.abs(rot90.y + 20) < 1e-9);
  // 局部 y 向上：opamp 的 V+ (0, 18) 旋转 90° 后应在右侧 (+18, 0)
  const vplus = symbols.gbSymbolOffset(0, 18, 90);
  assert.ok(Math.abs(vplus.x - 18) < 1e-9 && Math.abs(vplus.y) < 1e-9);
  assert.deepEqual(symbols.gbSymbolWorldBBox('opamp', 0), { x: -26, y: -20, w: 52, h: 40 });
  assert.deepEqual(symbols.gbSymbolWorldBBox('opamp', 90), { x: -20, y: -26, w: 40, h: 52 });
  assert.equal(symbols.gbSymbolWorldBBox('not-a-symbol', 0), null);
  assert.deepEqual(symbols.gbSymbolPinOffset('resistor', '1', 90), { dx: 0, dy: -20 });
  assert.equal(symbols.gbSymbolPinOffset('resistor', '9', 0), null);
  assert.deepEqual(symbols.gbSymbolLabelOffset('resistor', 0, 'designator'), { x: 0, y: -18, anchor: 'center' });
});

test('drawGbSymbol 按 primitive 绘制并在结束时恢复变换', () => {
  const calls = [];
  const ctx = {
    save: () => calls.push(['save']),
    restore: () => calls.push(['restore']),
    translate: (...a) => calls.push(['translate', ...a]),
    rotate: (...a) => calls.push(['rotate', ...a]),
    scale: (...a) => calls.push(['scale', ...a]),
    beginPath: () => calls.push(['beginPath']),
    moveTo: (...a) => calls.push(['moveTo', ...a]),
    lineTo: (...a) => calls.push(['lineTo', ...a]),
    closePath: () => calls.push(['closePath']),
    arc: (...a) => calls.push(['arc', ...a]),
    ellipse: (...a) => calls.push(['ellipse', ...a]),
    rect: (...a) => calls.push(['rect', ...a]),
    stroke: () => calls.push(['stroke']),
    fill: () => calls.push(['fill']),
    fillText: (...a) => calls.push(['fillText', ...a]),
  };
  const ok = symbols.drawGbSymbol(ctx, 'resistor', 'gb', 100, 50, 2, 90, { color: '#111', lineWidth: 1.2 });
  assert.equal(ok, true);
  assert.deepEqual(calls.slice(0, 4), [['save'], ['translate', 100, 50], ['rotate', Math.PI / 2], ['scale', 2, -2]]);
  assert.equal(
    calls.filter((c) => c[0] === 'moveTo').length,
    data.GB_SYMBOLS.resistor.variants.gb.primitives.length,
  );
  assert.ok(calls.filter((c) => c[0] === 'lineTo').length >= 1);
  assert.ok(calls.filter((c) => c[0] === 'stroke').length >= 1);
  assert.equal(calls.at(-1)[0], 'restore');
  assert.equal(calls.filter((c) => c[0] === 'save').length, calls.filter((c) => c[0] === 'restore').length);

  calls.length = 0;
  assert.equal(symbols.drawGbSymbol(ctx, 'opamp', 'gb', 0, 0, 1, 0, { color: '#111', lineWidth: 1 }), true);
  assert.ok(calls.some((c) => c[0] === 'closePath'));
  assert.ok(calls.some((c) => c[0] === 'fillText'));
  assert.equal(calls.at(-1)[0], 'restore');

  calls.length = 0;
  assert.equal(symbols.drawGbSymbol(ctx, 'vsource', 'classic', 0, 0, 1, 0, { color: '#111', lineWidth: 1 }), true);
  assert.ok(calls.some((c) => c[0] === 'arc'));
  assert.equal(calls.at(-1)[0], 'restore');

  calls.length = 0;
  assert.equal(symbols.drawGbSymbol(ctx, 'not-a-symbol', 'gb', 0, 0, 1, 0, { color: '#111', lineWidth: 1 }), false);
  assert.equal(calls.length, 0);
});

test('geometry：旋转后的器件尺寸与引脚局部坐标来自 gb.json', async () => {
  const el = () => ({
    style: {},
    classList: { add() {}, remove() {}, toggle() {}, contains() { return false; } },
    addEventListener() {},
    removeEventListener() {},
    appendChild() {},
    setAttribute() {},
    querySelector: () => el(),
    querySelectorAll: () => [],
    getContext: () => null,
    textContent: '',
  });
  globalThis.document = {
    createElement: () => el(),
    querySelector: () => el(),
    querySelectorAll: () => [],
    getElementById: () => el(),
    body: el(),
    documentElement: el(),
    addEventListener() {},
    readyState: 'complete',
  };
  const geometry = await import('../app/geometry.js');
  const stateModule = await import('../app/state.js');
  stateModule.state.ui = Object.assign({}, stateModule.state.ui, { symbol: 'gb' });
  stateModule.state.scene = { mode: 'circuit', nodes: [] };
  const resistor = (rotation) => ({ kind: 'device', params: { element: 'resistor', R: 1000 }, data: { rotation }, position: { x: 0, y: 0 } });
  assert.deepEqual(geometry.deviceWorldSize(resistor(0)), { w: 44, h: 20 });
  assert.deepEqual(geometry.deviceWorldSize(resistor(90)), { w: 20, h: 44 });
  const pin1 = geometry.devicePinLocal(resistor(0), { name: '1' });
  assert.deepEqual({ x: pin1.x, y: pin1.y, side: pin1.side }, { x: -20, y: 0, side: 'left' });
  const pin1r = geometry.devicePinLocal(resistor(90), { name: '1' });
  assert.ok(Math.abs(pin1r.x) < 1e-9 && Math.abs(pin1r.y + 20) < 1e-9);
  assert.equal(pin1r.side, 'top');
  const opamp = { kind: 'device', params: { element: 'opamp' }, data: { rotation: 90 }, position: { x: 0, y: 0 } };
  const inPlus = geometry.devicePinLocal(opamp, { name: 'IN+' });
  assert.ok(Math.abs(inPlus.x + 6) < 1e-9 && Math.abs(inPlus.y + 24) < 1e-9);
  assert.equal(geometry.deviceWorldSize(opamp).w, 40);
  const glyphs = await import('../app/canvas_glyphs.js');
  assert.equal(glyphs.deviceValueText(resistor(0)), '1000Ω');
  // 未收录 element 走旧尺寸兜底
  const legacy = { kind: 'device', params: { element: 'unknown_block' }, data: { rotation: 0 }, position: { x: 0, y: 0 } };
  assert.ok(geometry.deviceWorldSize(legacy).w >= 120);
  // snapNodePosition: device pins align to grid; magnet to another pin
  const { state } = await import('../app/state.js');
  state.ui = Object.assign({}, state.ui, { snap: true, grid: 20, gridSubdivisions: 1 });
  state.scene = { mode: 'circuit', nodes: [] };
  const snap = geometry.snapNodePosition(resistor(0), 13, 27);
  assert.ok(Math.abs(snap.x % 20) < 1e-9 && Math.abs(snap.y % 20) < 1e-9);
  const opampNode = { kind: 'device', params: { element: 'opamp' }, data: { rotation: 0 }, position: { x: 0, y: 0 } };
  state.scene = { mode: 'circuit', nodes: [opampNode] };
  const near = geometry.snapNodePosition(resistor(0), -24 + 20 + 4, 6 + 3);
  assert.ok(Math.abs(near.x - (-4)) < 1e-9 && Math.abs(near.y - 6) < 1e-9);
  state.scene = { mode: 'circuit', nodes: [] };
  state.ui.snap = false;

  // 2026-12-21 反馈：classic 模式下也要走引脚磁吸对齐（不再因 symbol!=='gb' 早退）。
  state.ui = Object.assign({}, state.ui, { snap: true, grid: 20, symbol: 'classic' });
  const classicResistor = resistor(0);
  const classicSnapped = geometry.snapNodePosition(classicResistor, 13, 27);
  const classicPin = geometry.devicePinLocal(classicResistor, { name: '1' });
  assert.ok(Math.abs((classicSnapped.x + classicPin.x) % 20) < 1e-9);
  state.ui.snap = false;
  state.ui.symbol = 'gb';

  // 引脚镜像：data.mirror 翻转引脚坐标与 side（正负极/接口位置切换）。
  const mirrored = Object.assign({}, resistor(0), { data: { rotation: 0, mirror: 'x' } });
  const mirroredPin = geometry.devicePinLocal(mirrored, { name: '1' });
  assert.deepEqual({ x: mirroredPin.x, y: mirroredPin.y, side: mirroredPin.side }, { x: 20, y: 0, side: 'right' });
});

test('gbSymbolPinOffset 与 drawGbSymbol 的 Canvas 矩阵一致（rotation×mirror 16 组合）', () => {
  const makeCtx = (calls) => ({
    save: () => calls.push(['save']),
    restore: () => calls.push(['restore']),
    translate: (...a) => calls.push(['translate', ...a]),
    rotate: (...a) => calls.push(['rotate', ...a]),
    scale: (...a) => calls.push(['scale', ...a]),
    beginPath: () => calls.push(['beginPath']),
    moveTo: (...a) => calls.push(['moveTo', ...a]),
    lineTo: (...a) => calls.push(['lineTo', ...a]),
    closePath: () => calls.push(['closePath']),
    arc: (...a) => calls.push(['arc', ...a]),
    ellipse: (...a) => calls.push(['ellipse', ...a]),
    rect: (...a) => calls.push(['rect', ...a]),
    stroke: () => calls.push(['stroke']),
    fill: () => calls.push(['fill']),
    fillText: (...a) => calls.push(['fillText', ...a]),
  });

  for (const kind of ['opamp', 'diode']) {
    for (const rotation of [0, 90, 180, 270]) {
      for (const mirror of ['', 'x', 'y', 'xy']) {
        const calls = [];
        assert.equal(symbols.drawGbSymbol(makeCtx(calls), kind, 'gb', 0, 0, 1, rotation, { color: '#111', lineWidth: 1, mirror }), true);
        const angle = calls.find((c) => c[0] === 'rotate')[1];
        const [, sx, sy] = calls.find((c) => c[0] === 'scale');
        const cos = Math.cos(angle);
        const sin = Math.sin(angle);
        for (const pin of symbols.gbSymbolPins(kind)) {
          const got = symbols.gbSymbolPinOffset(kind, pin.name, rotation, mirror);
          const wantX = cos * sx * pin.x - sin * sy * pin.y;
          const wantY = sin * sx * pin.x + cos * sy * pin.y;
          assert.ok(Math.abs(got.dx - wantX) < 1e-7, `${kind} ${rotation} ${mirror} ${pin.name} dx ${got.dx} != ${wantX}`);
          assert.ok(Math.abs(got.dy - wantY) < 1e-7, `${kind} ${rotation} ${mirror} ${pin.name} dy ${got.dy} != ${wantY}`);
        }
      }
    }
  }
});
