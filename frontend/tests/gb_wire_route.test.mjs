// M2：GB 原理图正交绕障布线器（wire_route.ts）的纯函数单测。
import test from 'node:test';
import assert from 'node:assert/strict';
import {
  ROUTE_CLEARANCE,
  ROUTE_LANE_PITCH,
  axisSegmentBlocked,
  detourPoints,
  escapePoint,
  inflateRect,
  normalisePoints,
  orthogonalPoints,
  pointInsideRect,
  routeWires,
  sideNormal,
} from '../app/wire_route.js';

const approx = (a, b, eps = 1e-6) => Math.abs(a - b) <= eps;

function assertOrthogonal(points) {
  for (let i = 1; i < points.length; i += 1) {
    const a = points[i - 1];
    const b = points[i];
    assert.ok(approx(a.x, b.x) || approx(a.y, b.y), `segment ${i} not orthogonal: ${JSON.stringify([a, b])}`);
  }
}

function assertNoBlockedSegment(points, rects) {
  for (let i = 1; i < points.length; i += 1) {
    assert.equal(
      axisSegmentBlocked(points[i - 1], points[i], rects),
      false,
      `segment ${i} ${JSON.stringify([points[i - 1], points[i]])} crosses an obstacle`,
    );
  }
}

test('escapePoint / sideNormal：按 bbox 最近边给出外法线与出线点', () => {
  const bbox = { x: 78, y: 50, w: 44, h: 20 };
  assert.deepEqual(sideNormal({ x: 80, y: 60 }, bbox), { x: -1, y: 0 });
  assert.deepEqual(sideNormal({ x: 120, y: 60 }, bbox), { x: 1, y: 0 });
  assert.deepEqual(sideNormal({ x: 100, y: 51 }, bbox), { x: 0, y: -1 });
  assert.deepEqual(sideNormal({ x: 100, y: 69 }, bbox), { x: 0, y: 1 });
  assert.deepEqual(escapePoint({ x: 80, y: 60 }, bbox), { x: 70, y: 60 });
  assert.deepEqual(escapePoint({ x: 120, y: 60 }, bbox), { x: 130, y: 60 });
});

test('normalisePoints：去重、去共线，preserveCollinear 时保留共线点', () => {
  const pts = [
    { x: 0, y: 0 },
    { x: 0, y: 0 },
    { x: 10, y: 0 },
    { x: 20, y: 0 },
    { x: 20, y: 10 },
    { x: 20, y: 10 },
  ];
  assert.deepEqual(normalisePoints(pts), [
    { x: 0, y: 0 },
    { x: 20, y: 0 },
    { x: 20, y: 10 },
  ]);
  assert.equal(normalisePoints(pts, true).length, 4);
  assert.deepEqual(orthogonalPoints({ x: 0, y: 0 }, { x: 0, y: 10 }), [
    { x: 0, y: 0 },
    { x: 0, y: 10 },
  ]);
});

test('detourPoints：直线被矩形挡住时绕行，且每段都是正交线段', () => {
  const rect = { x: 40, y: 40, w: 20, h: 20 };
  const start = { x: 0, y: 50 };
  const end = { x: 80, y: 50 };
  const detour = detourPoints(start, end, [rect]);
  assert.ok(detour && detour.length >= 4);
  assert.deepEqual(detour[0], start);
  assert.deepEqual(detour[detour.length - 1], end);
  assertOrthogonal(detour);
  assertNoBlockedSegment(detour, [rect]);
  // 不能直接走 y=50 穿过矩形。
  const passesThrough = detour.some(
    (p, i) => i > 0 && approx(detour[i - 1].y, 50) && approx(p.y, 50) && Math.min(detour[i - 1].x, p.x) < 50 && Math.max(detour[i - 1].x, p.x) > 50,
  );
  assert.equal(passesThrough, false);
});

test('routeWires：两器件之间隔着障碍器件时自动绕行，起止于端口且不穿膨胀障碍', () => {
  const a = { x: 0, y: 0, w: 20, h: 40 };
  const b = { x: 120, y: 0, w: 20, h: 40 };
  const blocker = { x: 50, y: 0, w: 20, h: 40 };
  const wire = {
    id: 'w1',
    route: 'orthogonal',
    source: { key: 'pin:a:1', point: { x: 20, y: 20 }, kind: 'pin', nodeId: 'a', bbox: a },
    target: { key: 'pin:b:1', point: { x: 120, y: 20 }, kind: 'pin', nodeId: 'b', bbox: b },
  };
  const routes = routeWires([wire], [a, b, blocker], []);
  const route = routes.get('w1');
  assert.ok(route);
  assert.equal(route.source, 'orthogonal');
  const pts = route.points;
  assert.deepEqual(pts[0], { x: 20, y: 20 });
  assert.deepEqual(pts[pts.length - 1], { x: 120, y: 20 });
  assertOrthogonal(pts);
  const inflated = [a, b, blocker].map((rect) => inflateRect(rect, ROUTE_CLEARANCE));
  // 首尾两段分别是两端引脚到 escape 的 stub，端点在各自器件的膨胀 bbox 内，按设计豁免。
  assertNoBlockedSegment(pts.slice(1, -1), inflated);
  assertNoBlockedSegment(pts, [inflated[2]]);
  // 被挡住时不能还是 3 点直线（必须绕出障碍带）。
  assert.ok(pts.length >= 4);
});

test('routeWires：lead 点落进相邻器件膨胀区时退回 lanePoint，仍绕开其他器件（two_bjt_regulator 回归）', () => {
  // 取自 netlab/tests/fixtures/schematic_export/two_bjt_regulator.json 的世界坐标：
  // R2（rot 90）的 2 脚在 (380,200)，lead 点 (380,216) 落入 DZ1 的膨胀区 [341,215,40,50]；
  // 修复前 detourPoints 返回 null → 回退正交 L 线，从 Q2 的膨胀区 [271,149,58,62] 中穿过。
  const q2 = { x: 274, y: 152, w: 52, h: 56 };
  const r2 = { x: 370, y: 158, w: 20, h: 44 };
  const dz1 = { x: 344, y: 218, w: 34, h: 44 };
  const r3 = { x: 98, y: 230, w: 44, h: 20 };
  const base2 = { nodeId: 'base2', rect: { x: 188, y: 168, w: 24, h: 24 } };
  const wire = {
    id: 'a0a8c9',
    route: 'orthogonal',
    source: { key: 'pin:r2:2', point: { x: 380, y: 200 }, kind: 'pin', nodeId: 'r2', bbox: r2 },
    target: { key: 'node:base2', point: { x: 200, y: 180 }, kind: 'node', nodeId: 'base2' },
  };
  const routes = routeWires([wire], [q2, r2, dz1, r3], [base2]);
  const pts = routes.get('a0a8c9').points;
  assert.deepEqual(pts[0], { x: 380, y: 200 });
  assert.deepEqual(pts[pts.length - 1], { x: 200, y: 180 });
  assertOrthogonal(pts);
  const inflatedDevices = [q2, r2, dz1, r3].map((rect) => inflateRect(rect, ROUTE_CLEARANCE));
  // 第一段是引脚 → escape 的 stub（在 R2 自己的膨胀 bbox 内）；其余段不得碰任何器件膨胀区。
  assertNoBlockedSegment(pts.slice(1), inflatedDevices);
  // 必须保留从引脚到 escape(380,210) 的 stub，而不是从被挡住的 lead 点直接拉线。
  assert.ok(pts.some((p) => approx(p.x, 380) && p.y >= 208 && p.y <= 212));
  // 不能像旧实现那样从 (301,216) 竖直穿过 Q2。
  const crossesQ2 = pts.some((p, i) => i > 0 && approx(p.x, 301) && approx(pts[i - 1].x, 301));
  assert.equal(crossesQ2, false);
});

test('routeWires：共享同一端口法线的多条线按 lane 分道（间距 6）', () => {
  const a = { x: 0, y: 0, w: 20, h: 40 };
  const n1 = { nodeId: 'n1', rect: { x: 160, y: 0, w: 24, h: 24 } };
  const n2 = { nodeId: 'n2', rect: { x: 160, y: 56, w: 24, h: 24 } };
  const source = { key: 'pin:a:1', point: { x: 20, y: 20 }, kind: 'pin', nodeId: 'a', bbox: a };
  const wires = [
    { id: 'w1', route: 'orthogonal', source, target: { key: 'node:n1', point: { x: 160, y: 12 }, kind: 'node', nodeId: 'n1' } },
    { id: 'w2', route: 'orthogonal', source, target: { key: 'node:n2', point: { x: 160, y: 68 }, kind: 'node', nodeId: 'n2' } },
  ];
  const routes = routeWires(wires, [a], [n1, n2]);
  const p1 = routes.get('w1').points;
  const p2 = routes.get('w2').points;
  for (const pts of [p1, p2]) {
    assert.deepEqual(pts[0], { x: 20, y: 20 });
    assertOrthogonal(pts);
  }
  // points[1] 是 escape 点，points[2] 是 lanePoint（切向分道）。
  assert.ok(approx(p1[1].x, 28) && approx(p1[1].y, 20));
  assert.ok(approx(p2[1].x, 28) && approx(p2[1].y, 20));
  assert.ok(approx(Math.abs(p1[2].y - p2[2].y), ROUTE_LANE_PITCH));
  assert.ok(p1[2].y < p1[1].y && p2[2].y > p2[1].y);
});

test('pointInsideRect：边界算在内，外侧不算', () => {
  const rect = { x: 10, y: 10, w: 20, h: 20 };
  assert.equal(pointInsideRect({ x: 10, y: 10 }, rect), true);
  assert.equal(pointInsideRect({ x: 30, y: 30 }, rect), true);
  assert.equal(pointInsideRect({ x: 9.9, y: 20 }, rect), false);
  assert.equal(pointInsideRect({ x: 20, y: 30.1 }, rect), false);
});

test('routeWires：非 orthogonal 的连线不参与自动布线', () => {
  const a = { x: 0, y: 0, w: 20, h: 40 };
  const b = { x: 120, y: 0, w: 20, h: 40 };
  const wire = {
    id: 'manual',
    route: 'manual',
    source: { key: 'pin:a:1', point: { x: 20, y: 20 }, kind: 'pin', nodeId: 'a', bbox: a },
    target: { key: 'pin:b:1', point: { x: 120, y: 20 }, kind: 'pin', nodeId: 'b', bbox: b },
  };
  const routes = routeWires([wire], [a, b], []);
  assert.equal(routes.has('manual'), false);
});
