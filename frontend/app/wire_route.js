const EPSILON = 1e-9;
const ROUTE_CLEARANCE = 3;
const ROUTE_ESCAPE = 8;
const ROUTE_LEAD = 6;
const ROUTE_BEND_PENALTY = 1.2;
const ROUTE_LANE_PITCH = 6;
const NODE_OBSTACLE_HALF = 15;
const NODE_ESCAPE = 16;
function routeCoord(value) {
  const rounded = Math.round(value * 1e9) / 1e9;
  return Object.is(rounded, -0) ? 0 : rounded;
}
function normalisePoints(points, preserveCollinear = false) {
  const deduped = [];
  for (const point of points) {
    const last = deduped[deduped.length - 1];
    if (last && Math.hypot(point.x - last.x, point.y - last.y) <= EPSILON) continue;
    deduped.push({ x: point.x, y: point.y });
  }
  if (preserveCollinear || deduped.length <= 2) return deduped;
  const out = [deduped[0]];
  for (let i = 1; i < deduped.length - 1; i += 1) {
    const a = out[out.length - 1];
    const b = deduped[i];
    const c = deduped[i + 1];
    const cross = (b.x - a.x) * (c.y - a.y) - (b.y - a.y) * (c.x - a.x);
    if (Math.abs(cross) > EPSILON) out.push(b);
  }
  out.push(deduped[deduped.length - 1]);
  return out;
}
function orthogonalPoints(start, end) {
  const dx = end.x - start.x;
  const dy = end.y - start.y;
  if (Math.abs(dx) <= EPSILON || Math.abs(dy) <= EPSILON) return [start, end];
  if (Math.abs(dx) >= Math.abs(dy)) {
    const midX = (start.x + end.x) / 2;
    return [start, { x: midX, y: start.y }, { x: midX, y: end.y }, end];
  }
  const midY = (start.y + end.y) / 2;
  return [start, { x: start.x, y: midY }, { x: end.x, y: midY }, end];
}
function escapePoint(pin, bbox) {
  if (!bbox) return { x: pin.x, y: pin.y };
  const left = pin.x - bbox.x;
  const right = bbox.x + bbox.w - pin.x;
  const top = pin.y - bbox.y;
  const bottom = bbox.y + bbox.h - pin.y;
  if (left <= right && left <= top && left <= bottom) return { x: bbox.x - ROUTE_ESCAPE, y: pin.y };
  if (right <= top && right <= bottom) return { x: bbox.x + bbox.w + ROUTE_ESCAPE, y: pin.y };
  if (top <= bottom) return { x: pin.x, y: bbox.y - ROUTE_ESCAPE };
  return { x: pin.x, y: bbox.y + bbox.h + ROUTE_ESCAPE };
}
function sideNormal(pin, bbox) {
  const left = pin.x - bbox.x;
  const right = bbox.x + bbox.w - pin.x;
  const top = pin.y - bbox.y;
  const bottom = bbox.y + bbox.h - pin.y;
  if (left <= right && left <= top && left <= bottom) return { x: -1, y: 0 };
  if (right <= top && right <= bottom) return { x: 1, y: 0 };
  if (top <= bottom) return { x: 0, y: -1 };
  return { x: 0, y: 1 };
}
function inflateRect(rect, amount) {
  return { x: rect.x - amount, y: rect.y - amount, w: rect.w + amount * 2, h: rect.h + amount * 2 };
}
function pointInsideRect(point, rect) {
  return point.x >= rect.x - EPSILON && point.x <= rect.x + rect.w + EPSILON && point.y >= rect.y - EPSILON && point.y <= rect.y + rect.h + EPSILON;
}
function segmentHitsRect(a, b, rect) {
  const x1 = rect.x;
  const y1 = rect.y;
  const x2 = rect.x + rect.w;
  const y2 = rect.y + rect.h;
  const inside = (p2) => p2.x >= x1 - 1e-12 && p2.x <= x2 + 1e-12 && p2.y >= y1 - 1e-12 && p2.y <= y2 + 1e-12;
  if (inside(a) || inside(b)) return true;
  const dx = b.x - a.x;
  const dy = b.y - a.y;
  let t0 = 0;
  let t1 = 1;
  const p = [-dx, dx, -dy, dy];
  const q = [a.x - x1, x2 - a.x, a.y - y1, y2 - a.y];
  for (let i = 0; i < 4; i += 1) {
    if (Math.abs(p[i]) < EPSILON) {
      if (q[i] < 0) return false;
      continue;
    }
    const ratio = q[i] / p[i];
    if (p[i] < 0) {
      if (ratio > t1) return false;
      if (ratio > t0) t0 = ratio;
    } else {
      if (ratio < t0) return false;
      if (ratio < t1) t1 = ratio;
    }
  }
  return true;
}
function axisSegmentBlocked(a, b, rects) {
  for (const rect of rects) {
    const inner = {
      x: rect.x + 1e-7,
      y: rect.y + 1e-7,
      w: rect.w - 2e-7,
      h: rect.h - 2e-7
    };
    if (inner.w <= 0 || inner.h <= 0) continue;
    if (segmentHitsRect(a, b, inner)) return true;
  }
  return false;
}
class RouteHeap {
  constructor() {
    this.costs = [];
    this.states = [];
  }
  get size() {
    return this.states.length;
  }
  push(cost, state) {
    this.costs.push(cost);
    this.states.push(state);
    let index = this.states.length - 1;
    while (index > 0) {
      const parent = index - 1 >> 1;
      if (this.costs[parent] < cost || this.costs[parent] === cost && this.states[parent] <= state) break;
      this.costs[index] = this.costs[parent];
      this.states[index] = this.states[parent];
      index = parent;
    }
    this.costs[index] = cost;
    this.states[index] = state;
  }
  pop() {
    if (!this.states.length) return null;
    const topCost = this.costs[0];
    const topState = this.states[0];
    const lastCost = this.costs.pop();
    const lastState = this.states.pop();
    const length = this.states.length;
    if (length) {
      let index = 0;
      for (; ; ) {
        const left = index * 2 + 1;
        if (left >= length) break;
        const right = left + 1;
        let child = left;
        if (right < length && (this.costs[right] < this.costs[left] || this.costs[right] === this.costs[left] && this.states[right] < this.states[left])) child = right;
        if (lastCost < this.costs[child] || lastCost === this.costs[child] && lastState <= this.states[child]) break;
        this.costs[index] = this.costs[child];
        this.states[index] = this.states[child];
        index = child;
      }
      this.costs[index] = lastCost;
      this.states[index] = lastState;
    }
    return { cost: topCost, state: topState };
  }
}
const NEIGHBOURS = [
  [1, 0, 1],
  [-1, 0, 1],
  [0, 1, 2],
  [0, -1, 2]
];
function detourPoints(start, end, rects) {
  if (!rects.length) return null;
  const xsSet = /* @__PURE__ */ new Set();
  const ysSet = /* @__PURE__ */ new Set();
  xsSet.add(routeCoord(start.x));
  xsSet.add(routeCoord(end.x));
  ysSet.add(routeCoord(start.y));
  ysSet.add(routeCoord(end.y));
  for (const rect of rects) {
    xsSet.add(routeCoord(rect.x));
    xsSet.add(routeCoord(rect.x + rect.w));
    ysSet.add(routeCoord(rect.y));
    ysSet.add(routeCoord(rect.y + rect.h));
  }
  const xs = [...xsSet].sort((a, b) => a - b);
  const ys = [...ysSet].sort((a, b) => a - b);
  const xIndex = /* @__PURE__ */ new Map();
  const yIndex = /* @__PURE__ */ new Map();
  xs.forEach((value, index) => xIndex.set(value, index));
  ys.forEach((value, index) => yIndex.set(value, index));
  const startXi = xIndex.get(routeCoord(start.x));
  const startYi = yIndex.get(routeCoord(start.y));
  const goalXi = xIndex.get(routeCoord(end.x));
  const goalYi = yIndex.get(routeCoord(end.y));
  const nx = xs.length;
  const ny = ys.length;
  const startCell = startYi * nx + startXi;
  const goalCell = goalYi * nx + goalXi;
  const startState = startCell * 3;
  const total = nx * ny * 3;
  const dist = new Float64Array(total).fill(Infinity);
  const previous = new Int32Array(total).fill(-1);
  dist[startState] = 0;
  const heap = new RouteHeap();
  heap.push(0, startState);
  let goalState = -1;
  while (heap.size) {
    const item = heap.pop();
    if (!item) break;
    const { cost, state } = item;
    if (cost > dist[state] + 1e-12) continue;
    const direction = state % 3;
    const cell = (state - direction) / 3;
    if (cell === goalCell) {
      goalState = state;
      break;
    }
    const xi = cell % nx;
    const yi = (cell - xi) / nx;
    const here = { x: xs[xi], y: ys[yi] };
    for (const [dx, dy, nextDirection] of NEIGHBOURS) {
      const nextXi = xi + dx;
      const nextYi = yi + dy;
      if (nextXi < 0 || nextXi >= nx || nextYi < 0 || nextYi >= ny) continue;
      const there = { x: xs[nextXi], y: ys[nextYi] };
      if (axisSegmentBlocked(here, there, rects)) continue;
      const step = Math.hypot(there.x - here.x, there.y - here.y);
      const turn = direction !== 0 && direction !== nextDirection ? ROUTE_BEND_PENALTY : 0;
      const nextCost = cost + step + turn;
      const nextState = (nextYi * nx + nextXi) * 3 + nextDirection;
      if (nextCost < dist[nextState] - EPSILON) {
        dist[nextState] = nextCost;
        previous[nextState] = state;
        heap.push(nextCost, nextState);
      }
    }
  }
  if (goalState < 0) return null;
  const path = [];
  let cursor = goalState;
  while (cursor >= 0) {
    const direction = cursor % 3;
    const cell = (cursor - direction) / 3;
    const xi = cell % nx;
    const yi = (cell - xi) / nx;
    path.push({ x: xs[xi], y: ys[yi] });
    cursor = previous[cursor];
  }
  path.reverse();
  return path;
}
function endNormal(terminal, otherPoint) {
  if (terminal.kind === "pin" && terminal.bbox) return sideNormal(terminal.point, terminal.bbox);
  const dx = otherPoint.x - terminal.point.x;
  const dy = otherPoint.y - terminal.point.y;
  if (Math.abs(dx) >= Math.abs(dy)) return { x: dx >= 0 ? 1 : -1, y: 0 };
  return { x: 0, y: dy >= 0 ? 1 : -1 };
}
function tangentOf(normal) {
  return normal.x !== 0 ? { x: 0, y: 1 } : { x: 1, y: 0 };
}
function endStub(plan) {
  const terminal = plan.terminal;
  let escape;
  if (terminal.kind === "pin" && terminal.bbox) {
    escape = escapePoint(terminal.point, terminal.bbox);
  } else {
    const distance = terminal.kind === "node" ? NODE_ESCAPE : ROUTE_ESCAPE;
    escape = { x: terminal.point.x + plan.normal.x * distance, y: terminal.point.y + plan.normal.y * distance };
  }
  const lanePoint = {
    x: escape.x + plan.tangent.x * plan.lane,
    y: escape.y + plan.tangent.y * plan.lane
  };
  const leadPoint = {
    x: lanePoint.x + plan.normal.x * ROUTE_LEAD,
    y: lanePoint.y + plan.normal.y * ROUTE_LEAD
  };
  const prefix = normalisePoints([terminal.point, escape, lanePoint], true);
  return {
    stub: normalisePoints([...prefix, leadPoint], true),
    prefix,
    lanePoint,
    leadPoint
  };
}
function routeWires(wires, deviceObstacles, nodeObstacles) {
  const results = /* @__PURE__ */ new Map();
  const plans = /* @__PURE__ */ new Map();
  const groups = /* @__PURE__ */ new Map();
  for (const wire of wires) {
    if (wire.route !== "orthogonal") continue;
    const sourceNormal = endNormal(wire.source, wire.target.point);
    const targetNormal = endNormal(wire.target, wire.source.point);
    const source = { terminal: wire.source, normal: sourceNormal, tangent: tangentOf(sourceNormal), lane: 0 };
    const target = { terminal: wire.target, normal: targetNormal, tangent: tangentOf(targetNormal), lane: 0 };
    plans.set(wire.id, { source, target });
    for (const plan of [source, target]) {
      const key = `${plan.terminal.key}|${plan.normal.x},${plan.normal.y}`;
      const list = groups.get(key);
      if (list) list.push(plan);
      else groups.set(key, [plan]);
    }
  }
  for (const list of groups.values()) {
    const count = list.length;
    list.forEach((plan, index) => {
      plan.lane = (index - (count - 1) / 2) * ROUTE_LANE_PITCH;
    });
  }
  const inflatedDevices = deviceObstacles.map((rect) => inflateRect(rect, ROUTE_CLEARANCE));
  const inflatedNodes = nodeObstacles.map((item) => ({ nodeId: item.nodeId, rect: inflateRect(item.rect, ROUTE_CLEARANCE) }));
  for (const wire of wires) {
    const pair = plans.get(wire.id);
    if (!pair) continue;
    const start = endStub(pair.source);
    const end = endStub(pair.target);
    const obstacles = [...inflatedDevices];
    for (const item of inflatedNodes) {
      if (item.nodeId === wire.source.nodeId || item.nodeId === wire.target.nodeId) continue;
      obstacles.push(item.rect);
    }
    let startAnchor = start.leadPoint;
    let startPrefix = start.stub;
    if (obstacles.some((rect) => pointInsideRect(start.leadPoint, rect))) {
      startAnchor = start.lanePoint;
      startPrefix = start.prefix;
    }
    let endAnchor = end.leadPoint;
    let endTail = end.stub.slice(0, -1).reverse();
    if (obstacles.some((rect) => pointInsideRect(end.leadPoint, rect))) {
      endAnchor = end.lanePoint;
      endTail = end.prefix.slice(0, -1).reverse();
    }
    const freeObstacles = obstacles.filter(
      (rect) => !pointInsideRect(startAnchor, rect) && !pointInsideRect(endAnchor, rect)
    );
    const detour = detourPoints(startAnchor, endAnchor, freeObstacles);
    const middle = detour || orthogonalPoints(startAnchor, endAnchor);
    const points = normalisePoints([...startPrefix, ...middle.slice(1), ...endTail], false);
    results.set(wire.id, { points, source: "orthogonal" });
  }
  return results;
}
export {
  NODE_ESCAPE,
  NODE_OBSTACLE_HALF,
  ROUTE_BEND_PENALTY,
  ROUTE_CLEARANCE,
  ROUTE_ESCAPE,
  ROUTE_LANE_PITCH,
  ROUTE_LEAD,
  axisSegmentBlocked,
  detourPoints,
  escapePoint,
  inflateRect,
  normalisePoints,
  orthogonalPoints,
  pointInsideRect,
  routeCoord,
  routeWires,
  segmentHitsRect,
  sideNormal
};
