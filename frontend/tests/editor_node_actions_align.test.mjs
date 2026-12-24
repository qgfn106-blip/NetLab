import test from 'node:test';
import assert from 'node:assert/strict';

function makeElement() {
  const element = {
    style: {},
    classList: { add() {}, remove() {}, toggle() {}, contains() { return false; } },
    addEventListener() {},
    removeEventListener() {},
    appendChild() {},
    setAttribute() {},
    querySelector: () => makeElement(),
    querySelectorAll: () => [],
    getContext: () => null,
    textContent: '',
    value: '',
    dataset: {},
    innerHTML: '',
    children: [],
    append() {},
    focus() {},
    blur() {},
    remove() {},
  };
  return element;
}

test('alignSelection 后每个选中 device 至少有一个引脚落在 grid 上', async () => {
  globalThis.document = {
    createElement: () => makeElement(),
    querySelector: () => makeElement(),
    querySelectorAll: () => [],
    getElementById: () => makeElement(),
    body: makeElement(),
    documentElement: makeElement(),
    addEventListener() {},
    readyState: 'complete',
  };
  globalThis.window = {
    addEventListener() {},
    innerWidth: 1000,
    innerHeight: 800,
    location: { search: '', pathname: '/', hash: '' },
    history: { replaceState() {} },
  };
  globalThis.localStorage = { getItem() { return null; }, setItem() {} };

  const { state } = await import('../app/state.js');
  const geometry = await import('../app/geometry.js');
  const actions = await import('../app/editor_node_actions.js');
  const grid = 20;
  state.ui = Object.assign({}, state.ui, { symbol: 'gb', snap: true, grid, gridSubdivisions: 1 });

  const originalFetch = globalThis.fetch;
  const posts = [];
  globalThis.fetch = async (path, options = {}) => {
    if (String(path).includes('positions')) posts.push(JSON.parse(String(options.body)));
    return { ok: true, status: 200, text: async () => JSON.stringify({ ok: true, scene: { nodes: [], edges: [] } }) };
  };

  try {
    const origins = [{ x: 3, y: 7 }, { x: 47, y: 93 }, { x: 23, y: 51 }];
    for (const mode of ['left', 'right', 'centerX', 'top', 'bottom', 'centerY']) {
      const nodes = origins.map((position, index) => ({
        id: `n${index + 1}`,
        kind: 'device',
        params: { element: 'resistor', R: 1000 },
        data: { rotation: 0 },
        position: { ...position },
      }));
      state.scene = { mode: 'circuit', nodes, edges: [] };
      state.multi = { nodes: new Set(nodes.map((node) => node.id)), edges: new Set() };
      state.selection = { type: null, id: null };
      posts.length = 0;
      await actions.alignSelection(mode);
      assert.equal(posts.length, 1, `${mode} 应提交一次 positions 请求`);
      assert.equal(posts[0].positions.length, nodes.length);
      for (const item of posts[0].positions) {
        const node = Object.assign({}, nodes.find((entry) => entry.id === item.id), { position: item.position });
        const pins = ['1', '2'].map((name) => {
          const local = geometry.devicePinLocal(node, { name });
          return { x: item.position.x + local.x, y: item.position.y + local.y };
        });
        assert.ok(
          pins.some((pin) => Math.abs(((pin.x % grid) + grid) % grid) < 1e-9 && Math.abs(((pin.y % grid) + grid) % grid) < 1e-9),
          `${mode} ${item.id} 无引脚落网格: ${JSON.stringify(pins)}`,
        );
      }
    }
  } finally {
    globalThis.fetch = originalFetch;
  }
});
