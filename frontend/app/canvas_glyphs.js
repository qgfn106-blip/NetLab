import { C, tokens } from "./colors.js";
import { state } from "./state.js";
import { clamp } from "../app.utils.js";
import { deviceImplicitGroundPin, deviceInactive, deviceMirror, devicePinLocal, deviceRotation, deviceSupplyLabel, edgePathPoints, nodeRect } from "./geometry.js";
import { deviceElementSpec, devicePins } from "./device_pins.js";
import { nodeKindLabel } from "./canvas_base.js";
import { drawGbSymbol, gbSymbolLabelOffset } from "./gb_symbols.js";
function drawGbCircuitNode(ctx2, node, cx, cy, radius, accent, isSelected, isHovered, k, appearance = {}) {
  const gbStyle = state.ui?.symbol === "classic" ? "classic" : "gb";
  const accentColor = C("#a8541f");
  const wireColor = appearance.strokeColor || tokens().edgeDefault;
  const lineWidth = isSelected ? 1.8 : isHovered ? 1.5 : clamp(1.15 * k, 0.9, 1.8);
  ctx2.save();
  ctx2.lineJoin = "round";
  ctx2.lineCap = "round";
  if (node.kind === "ground") {
    const color = appearance.strokeColor || (isSelected ? accentColor : isHovered ? tokens().edgeHover : tokens().labelText);
    drawGbSymbol(ctx2, "ground", gbStyle, cx, cy, k, 0, { color, textColor: color, lineWidth });
    if (isSelected || isHovered) drawGbTerminalHalo(ctx2, cx, cy, 14 * k, 22 * k, -2 * k, isSelected);
    ctx2.restore();
    return;
  }
  const edges = state.scene?.edges || [];
  let degree = 0;
  for (const edge of edges) {
    if (edge.kind !== "wire" || edge.enabled === false) continue;
    if (edge.source === node.id || edge.target === node.id) degree += 1;
  }
  const hasName = typeof node.name === "string" && node.name.trim() !== "";
  const highlight = isSelected ? accentColor : isHovered ? tokens().edgeHover : wireColor;
  if (degree >= 3) {
    const r = Math.max(2.6, 3.2 * k);
    ctx2.beginPath();
    ctx2.arc(cx, cy, r, 0, Math.PI * 2);
    ctx2.fillStyle = highlight;
    ctx2.fill();
  } else if (hasName) {
    const r = Math.max(3, 3.8 * k);
    ctx2.save();
    ctx2.globalCompositeOperation = "destination-out";
    ctx2.beginPath();
    ctx2.arc(cx, cy, r, 0, Math.PI * 2);
    ctx2.fillStyle = "#000";
    ctx2.fill();
    ctx2.restore();
    ctx2.beginPath();
    ctx2.arc(cx, cy, r, 0, Math.PI * 2);
    ctx2.strokeStyle = highlight;
    ctx2.lineWidth = isSelected ? 1.8 : clamp(1.3 * k, 1, 1.6);
    ctx2.stroke();
  } else if (degree === 1) {
    const r = Math.max(2, 2.4 * k);
    ctx2.beginPath();
    ctx2.arc(cx, cy, r, 0, Math.PI * 2);
    ctx2.fillStyle = highlight;
    ctx2.fill();
  }
  if (isSelected || isHovered) {
    const r = Math.max(7.5, 9 * k);
    ctx2.save();
    ctx2.strokeStyle = isSelected ? C("rgba(168, 84, 31, 0.55)") : C("rgba(147, 166, 179, 0.45)");
    ctx2.lineWidth = 1;
    if (isSelected) ctx2.setLineDash([4, 3]);
    ctx2.beginPath();
    ctx2.arc(cx, cy, r, 0, Math.PI * 2);
    ctx2.stroke();
    ctx2.restore();
  }
  ctx2.restore();
}
function drawGbTerminalHalo(ctx2, cx, cy, halfW, height, topOffset, isSelected) {
  ctx2.save();
  ctx2.strokeStyle = isSelected ? C("rgba(168, 84, 31, 0.55)") : C("rgba(147, 166, 179, 0.45)");
  ctx2.lineWidth = 1;
  if (isSelected) ctx2.setLineDash([4, 3]);
  const pad = 5;
  ctx2.beginPath();
  ctx2.rect(cx - halfW - pad, cy + topOffset - pad, halfW * 2 + pad * 2, height + pad * 2);
  ctx2.stroke();
  ctx2.restore();
}
function drawGbFunctionGlyph(ctx2, node, cx, cy, radius, accent, isSelected, isHovered, k, appearance = {}) {
  const color = appearance.strokeColor || (isSelected ? C("#a8541f") : isHovered ? tokens().edgeHover : accent);
  const R = radius * 0.92;
  const fontPx = Math.max(10, Math.round(R * 0.8));
  ctx2.save();
  ctx2.strokeStyle = color;
  ctx2.fillStyle = appearance.textColor || color;
  ctx2.lineWidth = isSelected ? 1.8 : clamp(1.15 * k, 0.9, 1.8);
  ctx2.lineJoin = "round";
  ctx2.textAlign = "center";
  ctx2.textBaseline = "middle";
  ctx2.font = `600 ${fontPx}px "Cascadia Code", Consolas, monospace`;
  const kind = node.kind;
  if (kind === "sum") {
    ctx2.beginPath();
    ctx2.arc(cx, cy, R, 0, Math.PI * 2);
    ctx2.stroke();
    ctx2.fillText("\u03A3", cx, cy + 1);
  } else if (kind === "gain") {
    ctx2.beginPath();
    ctx2.moveTo(cx - R * 0.72, cy - R * 0.75);
    ctx2.lineTo(cx - R * 0.72, cy + R * 0.75);
    ctx2.lineTo(cx + R * 0.9, cy);
    ctx2.closePath();
    ctx2.stroke();
    ctx2.font = `600 ${Math.round(fontPx * 0.72)}px "Cascadia Code", Consolas, monospace`;
    ctx2.fillText("K", cx - R * 0.18, cy + 1);
  } else if (kind === "integrate") {
    ctx2.strokeRect(cx - R * 0.62, cy - R * 0.58, R * 1.24, R * 1.16);
    ctx2.fillText("\u222B", cx, cy + 1);
  } else if (kind === "lag") {
    ctx2.strokeRect(cx - R * 0.66, cy - R * 0.58, R * 1.32, R * 1.16);
    ctx2.font = `600 ${Math.round(fontPx * 0.62)}px "Cascadia Code", Consolas, monospace`;
    ctx2.fillText("1/(1+\u03C4s)", cx, cy + 1);
  } else if (kind === "expression") {
    ctx2.strokeRect(cx - R * 0.62, cy - R * 0.55, R * 1.24, R * 1.1);
    ctx2.fillText("f(x)", cx, cy + 1);
  } else if (kind === "oscillator") {
    ctx2.beginPath();
    ctx2.arc(cx, cy, R * 0.82, 0, Math.PI * 2);
    ctx2.stroke();
    ctx2.fillText("~", cx, cy + 1);
  } else if (kind === "signal") {
    ctx2.beginPath();
    ctx2.arc(cx, cy, R * 0.82, 0, Math.PI * 2);
    ctx2.stroke();
    ctx2.fillText("s", cx, cy + 1);
  } else if (kind === "manual") {
    ctx2.beginPath();
    ctx2.arc(cx, cy, R * 0.82, 0, Math.PI * 2);
    ctx2.stroke();
    ctx2.fillText("M", cx, cy + 1);
  } else if (kind === "module_input" || kind === "module_output") {
    ctx2.beginPath();
    ctx2.arc(cx, cy, R * 0.7, 0, Math.PI * 2);
    ctx2.stroke();
    ctx2.fillText(kind === "module_input" ? "I" : "O", cx, cy + 1);
  } else if (kind === "block") {
    const hw = R * 0.72;
    const hh = R * 0.5;
    ctx2.strokeRect(cx - hw, cy - hh, hw * 2, hh * 2);
    ctx2.font = `600 ${Math.round(fontPx * 0.7)}px "Cascadia Code", Consolas, monospace`;
    ctx2.fillText("B", cx, cy + 1);
  } else {
    ctx2.beginPath();
    ctx2.arc(cx, cy, R * 0.72, 0, Math.PI * 2);
    ctx2.stroke();
    ctx2.font = `600 ${Math.round(fontPx * 0.55)}px "Cascadia Code", Consolas, monospace`;
    ctx2.fillText(String(nodeKindLabel(node) || kind).slice(0, 2), cx, cy + 1);
  }
  ctx2.restore();
}
function drawGbDeviceNode(ctx2, node, rect, accent, isSelected, isHovered, k, appearance = {}) {
  const element = String(node?.params?.element || "");
  const spec = deviceElementSpec(node);
  const color = appearance.strokeColor || (isSelected ? C("#a8541f") : isHovered ? tokens().edgeHover : accent);
  const inactive = Boolean(state.sim?.running) && deviceInactive(node);
  const baseFill = appearance.fillColor || C("#faf8f2");
  const textColor = appearance.textColor || color;
  const rotation = deviceRotation(node);
  const style = state.ui?.symbol === "classic" ? "classic" : "gb";
  const cx = Number(rect.cx);
  const cy = Number(rect.cy);
  const strokeWidth = isSelected ? 1.8 : 1.2;
  ctx2.save();
  ctx2.strokeStyle = color;
  ctx2.fillStyle = baseFill;
  ctx2.lineWidth = strokeWidth;
  if (inactive) {
    ctx2.save();
    ctx2.shadowColor = tokens().dangerShadow;
    ctx2.shadowBlur = 16 * k;
    ctx2.strokeStyle = C("#dc2626");
    ctx2.lineWidth = 2;
    ctx2.beginPath();
    ctx2.rect(rect.x, rect.y, rect.w, rect.h);
    ctx2.stroke();
    ctx2.restore();
  }
  if (isSelected) {
    ctx2.save();
    ctx2.setLineDash([4, 3]);
    ctx2.strokeStyle = C("rgba(168, 84, 31, 0.55)");
    ctx2.lineWidth = 1;
    ctx2.strokeRect(rect.x - 3, rect.y - 3, rect.w + 6, rect.h + 6);
    ctx2.restore();
  }
  const drew = drawGbSymbol(ctx2, element, style, cx, cy, k, rotation, {
    color,
    textColor,
    lineWidth: strokeWidth,
    mirror: deviceMirror(node)
  });
  if (!drew) {
    ctx2.beginPath();
    ctx2.rect(rect.x, rect.y, rect.w, rect.h);
    ctx2.fill();
    ctx2.stroke();
    ctx2.fillStyle = textColor;
    ctx2.textAlign = "center";
    ctx2.textBaseline = "middle";
    ctx2.font = `600 ${clamp(9 * k, 7, 12)}px "Cascadia Code", Consolas, monospace`;
    ctx2.fillText(
      String(spec?.label || node?.params?.block_name || element || "\u5668\u4EF6"),
      cx,
      cy
    );
  } else {
    drawGbDeviceLabels(ctx2, node, element, rotation, cx, cy, k, textColor, rect);
  }
  const showNames = k > 0.55 && state.ui.showPins !== false;
  for (const pin of devicePins(node)) {
    const local = devicePinLocal(node, pin);
    const px = cx + local.x * k;
    const py = cy + local.y * k;
    if (!drew) {
      const stub = 8 * k;
      ctx2.save();
      ctx2.strokeStyle = color;
      ctx2.lineWidth = Math.max(1, 1.1 * k);
      ctx2.beginPath();
      if (local.side === "left") {
        ctx2.moveTo(px, py);
        ctx2.lineTo(px + stub, py);
      } else if (local.side === "right") {
        ctx2.moveTo(px, py);
        ctx2.lineTo(px - stub, py);
      } else if (local.side === "top") {
        ctx2.moveTo(px, py);
        ctx2.lineTo(px, py + stub);
      } else {
        ctx2.moveTo(px, py);
        ctx2.lineTo(px, py - stub);
      }
      ctx2.stroke();
      ctx2.restore();
    }
    ctx2.beginPath();
    ctx2.arc(px, py, (drew ? 2.2 : 2.8) * k, 0, Math.PI * 2);
    ctx2.fillStyle = pin.required ? color : tokens().pinFill;
    ctx2.fill();
    if (showNames) {
      const supply = deviceSupplyLabel(node, pin);
      const text = supply || String(pin.name || "");
      ctx2.save();
      ctx2.fillStyle = C("#6f695f");
      ctx2.font = `${clamp(6.5 * k, 4.5, 9)}px "Cascadia Code", Consolas, monospace`;
      ctx2.textBaseline = "middle";
      if (local.side === "left") {
        ctx2.textAlign = "center";
        ctx2.fillText(text, px, py - 8 * k);
      } else if (local.side === "right") {
        ctx2.textAlign = "center";
        ctx2.fillText(text, px, py - 8 * k);
      } else if (local.side === "top") {
        ctx2.textAlign = "left";
        ctx2.fillText(text, px + 5 * k, py);
      } else {
        ctx2.textAlign = "left";
        ctx2.fillText(text, px + 5 * k, py);
      }
      ctx2.restore();
    }
  }
  const implicitPin = deviceImplicitGroundPin(node);
  const implicitSpec = implicitPin ? devicePins(node).find((pin) => pin.name === implicitPin) : null;
  if (implicitPin && implicitSpec) {
    const local = devicePinLocal(node, implicitSpec);
    const px = cx + local.x * k;
    const py = cy + local.y * k;
    ctx2.beginPath();
    ctx2.arc(px, py, 2.2 * k, 0, Math.PI * 2);
    ctx2.fillStyle = color;
    ctx2.fill();
  }
  ctx2.restore();
}
const DEVICE_VALUE_UNITS = [
  ["R", "\u03A9"],
  ["C", "F"],
  ["L", "H"],
  ["V", "V"],
  ["I", "A"]
];
function formatDeviceValue(value) {
  if (!Number.isFinite(value)) return "";
  if (value === 0) return "0";
  const abs = Math.abs(value);
  if (abs >= 1e-4 && abs < 1e6) return String(Number(value.toPrecision(6)));
  return value.toExponential(5).replace(/(\.\d*?)0+e/, "$1e").replace(/\.e/, "e").replace("e+", "e");
}
function deviceValueText(node) {
  const params = node?.params || {};
  const parts = [];
  for (const [key, unit] of DEVICE_VALUE_UNITS) {
    if (!Object.prototype.hasOwnProperty.call(params, key)) continue;
    const raw = params[key];
    if (raw === null || raw === void 0 || typeof raw === "boolean") continue;
    const value = Number(raw);
    if (!Number.isFinite(value)) continue;
    parts.push(`${formatDeviceValue(value)}${unit}`);
  }
  return parts.join(" / ");
}
function drawGbDeviceLabels(ctx2, node, element, rotation, cx, cy, k, textColor, rect) {
  const obstacles = gbLabelObstacles();
  const designator = String(node?.name || "");
  if (designator) {
    const fontPx = clamp(10.5 * k, 7, 13);
    ctx2.save();
    ctx2.fillStyle = textColor;
    ctx2.font = `600 ${fontPx}px "Cascadia Code", Consolas, monospace`;
    const box = pickGbLabelBox(ctx2, designator, element, rotation, "designator", cx, cy, k, rect, fontPx, obstacles);
    if (box) {
      ctx2.textAlign = "center";
      ctx2.textBaseline = "middle";
      ctx2.fillText(designator, (box.left + box.right) / 2, (box.top + box.bottom) / 2);
      placedGbLabels.push(box);
    }
    ctx2.restore();
  }
  const value = deviceValueText(node);
  if (value && k > 0.5 && state.ui.cardValue !== false) {
    const fontPx = clamp(8.5 * k, 5.5, 11);
    ctx2.save();
    ctx2.fillStyle = C("#6f695f");
    ctx2.font = `500 ${fontPx}px "Cascadia Code", Consolas, monospace`;
    const box = pickGbLabelBox(ctx2, value, element, rotation, "value", cx, cy, k, rect, fontPx, obstacles);
    if (box) {
      ctx2.textAlign = "center";
      ctx2.textBaseline = "middle";
      ctx2.fillText(value, (box.left + box.right) / 2, (box.top + box.bottom) / 2);
      placedGbLabels.push(box);
    }
    ctx2.restore();
  }
}
let placedGbLabels = [];
let gbLabelObstacleCache = null;
function resetGbLabelPlacement() {
  placedGbLabels = [];
  gbLabelObstacleCache = null;
}
function overlapArea(a, b) {
  const w = Math.min(a.right, b.right) - Math.max(a.left, b.left);
  const h = Math.min(a.bottom, b.bottom) - Math.max(a.top, b.top);
  return w > 0 && h > 0 ? w * h : 0;
}
function segmentHitsBox(x1, y1, x2, y2, box) {
  let t0 = 0;
  let t1 = 1;
  const dx = x2 - x1;
  const dy = y2 - y1;
  const p = [-dx, dx, -dy, dy];
  const q = [x1 - box.left, box.right - x1, y1 - box.top, box.bottom - y1];
  for (let i = 0; i < 4; i += 1) {
    if (Math.abs(p[i]) < 1e-12) {
      if (q[i] < 0) return false;
      continue;
    }
    const r = q[i] / p[i];
    if (p[i] < 0) {
      if (r > t1) return false;
      if (r > t0) t0 = r;
    } else {
      if (r < t0) return false;
      if (r < t1) t1 = r;
    }
  }
  return t0 <= t1;
}
function placementFor(dx, dy) {
  if (Math.abs(dx) >= Math.abs(dy)) return dx >= 0 ? "right" : "left";
  return dy >= 0 ? "below" : "above";
}
function labelBoxAt(x, y, width, height, placement) {
  if (placement === "right") return { left: x, top: y - height / 2, right: x + width, bottom: y + height / 2 };
  if (placement === "left") return { left: x - width, top: y - height / 2, right: x, bottom: y + height / 2 };
  if (placement === "above") return { left: x - width / 2, top: y - height, right: x + width / 2, bottom: y };
  if (placement === "below") return { left: x - width / 2, top: y, right: x + width / 2, bottom: y + height };
  return { left: x - width / 2, top: y - height / 2, right: x + width / 2, bottom: y + height / 2 };
}
function gbLabelCandidates(element, rotation, role, cx, cy, k, rect) {
  const out = [];
  const slot = gbSymbolLabelOffset(element, rotation, role);
  if (slot) {
    const length = Math.hypot(slot.x, slot.y);
    if (length > 1e-6) {
      const ux = slot.x / length;
      const uy = slot.y / length;
      for (const sign of [1, -1]) {
        for (const factor of [1, 1.25, 1.5, 1.8, 2.2, 2.8, 3.4, 4.2]) {
          const distance = length * k * factor * sign;
          const dx = ux * distance;
          const dy = uy * distance;
          out.push({ x: cx + dx, y: cy + dy, placement: placementFor(dx, dy) });
        }
      }
    }
  }
  const left = rect.x;
  const top = rect.y;
  const right = rect.x + rect.w;
  const bottom = rect.y + rect.h;
  const midX = (left + right) / 2;
  const midY = (top + bottom) / 2;
  for (const gap of [8, 12, 16, 22, 30, 40, 52, 68]) {
    const g = gap * k;
    out.push(
      { x: left - g, y: midY, placement: "left" },
      { x: right + g, y: midY, placement: "right" },
      { x: midX, y: top - g, placement: "above" },
      { x: midX, y: bottom + g, placement: "below" },
      { x: left - g, y: top - g, placement: "left" },
      { x: right + g, y: top - g, placement: "right" },
      { x: left - g, y: bottom + g, placement: "left" },
      { x: right + g, y: bottom + g, placement: "right" }
    );
  }
  return out;
}
function gbLabelObstacles() {
  if (gbLabelObstacleCache) return gbLabelObstacleCache;
  const deviceBoxes = [];
  for (const item of state.scene?.nodes || []) {
    if (item.kind !== "device") continue;
    const r = nodeRect(item);
    deviceBoxes.push({ left: r.x, top: r.y, right: r.x + r.w, bottom: r.y + r.h });
  }
  const wireSegments = [];
  for (const edge of state.scene?.edges || []) {
    if (edge.kind !== "wire") continue;
    const points = edgePathPoints(edge);
    if (!points) continue;
    for (let i = 0; i + 1 < points.length; i += 1) {
      wireSegments.push([points[i].x, points[i].y, points[i + 1].x, points[i + 1].y]);
    }
  }
  gbLabelObstacleCache = { deviceBoxes, wireSegments };
  return gbLabelObstacleCache;
}
function pickGbLabelBox(ctx2, text, element, rotation, role, cx, cy, k, rect, fontPx, obstacles) {
  const width = ctx2.measureText(text).width;
  const candidates = gbLabelCandidates(element, rotation, role, cx, cy, k, rect);
  let best = null;
  let bestScore = Infinity;
  for (const candidate of candidates) {
    const box = labelBoxAt(candidate.x, candidate.y, width, fontPx, candidate.placement);
    let score = 0;
    for (const other of obstacles.deviceBoxes) score += overlapArea(box, other) * 100;
    for (const seg of obstacles.wireSegments) {
      if (segmentHitsBox(seg[0], seg[1], seg[2], seg[3], box)) score += 1e4;
    }
    for (const placed of placedGbLabels) score += overlapArea(box, placed) * 10;
    if (score < bestScore) {
      bestScore = score;
      best = box;
    }
    if (score === 0) break;
  }
  return best;
}
function drawClassicDeviceNode(ctx2, node, rect, accent, isSelected, isHovered, k, appearance = {}) {
  const color = appearance.strokeColor || (isSelected ? C("#a8541f") : isHovered ? tokens().edgeHover : accent);
  const inactive = Boolean(state.sim?.running) && deviceInactive(node);
  ctx2.save();
  ctx2.strokeStyle = color;
  ctx2.lineWidth = isSelected ? 1.8 : 1.2;
  ctx2.fillStyle = appearance.fillColor || C("#faf8f2");
  if (inactive) {
    ctx2.save();
    ctx2.shadowColor = tokens().dangerShadow;
    ctx2.shadowBlur = 16 * k;
    ctx2.strokeStyle = C("#dc2626");
    ctx2.lineWidth = 2;
    ctx2.strokeRect(rect.x, rect.y, rect.w, rect.h);
    ctx2.restore();
    ctx2.strokeStyle = color;
    ctx2.lineWidth = isSelected ? 1.8 : 1.2;
  }
  ctx2.beginPath();
  ctx2.rect(rect.x, rect.y, rect.w, rect.h);
  ctx2.fill();
  ctx2.stroke();
  const spec = deviceElementSpec(node);
  const cx = rect.cx;
  const cy = rect.cy;
  ctx2.fillStyle = appearance.textColor || color;
  ctx2.textAlign = "center";
  ctx2.textBaseline = "middle";
  ctx2.font = `600 ${clamp(9 * k, 7, 12)}px "Cascadia Code", Consolas, monospace`;
  ctx2.fillText(spec?.label || node.params?.block_name || node.params?.element || "\u5668\u4EF6", cx, cy);
  const showNames = k > 0.55 && state.ui.showPins !== false;
  for (const pin of devicePins(node)) {
    const local = devicePinLocal(node, pin);
    const px = cx + local.x * k;
    const py = cy + local.y * k;
    const inwardX = local.side === "left" ? 1 : local.side === "right" ? -1 : 0;
    const inwardY = local.side === "bottom" ? -1 : local.side === "top" ? 1 : 0;
    if (inwardX || inwardY) {
      ctx2.beginPath();
      ctx2.moveTo(px, py);
      ctx2.lineTo(px + inwardX * 8 * k, py + inwardY * 8 * k);
      ctx2.stroke();
    }
    ctx2.beginPath();
    ctx2.arc(px, py, 2.8 * k, 0, Math.PI * 2);
    ctx2.fillStyle = pin.required ? color : tokens().pinFill;
    ctx2.fill();
    if (showNames) {
      const label = deviceSupplyLabel(node, pin);
      ctx2.fillStyle = C("#6f695f");
      ctx2.font = `${clamp(6.5 * k, 4.5, 9)}px "Cascadia Code", Consolas, monospace`;
      if (local.side === "left") {
        ctx2.textAlign = "right";
        ctx2.fillText(label, px - 7 * k, py);
      } else if (local.side === "right") {
        ctx2.textAlign = "left";
        ctx2.fillText(label, px + 7 * k, py);
      } else if (local.side === "top") {
        ctx2.textAlign = "center";
        ctx2.fillText(label, px, py - 10 * k);
      } else {
        ctx2.textAlign = "center";
        ctx2.fillText(label, px, py + 10 * k);
      }
    }
  }
  const implicitPin = deviceImplicitGroundPin(node);
  if (implicitPin) {
    const local = devicePinLocal(node, devicePins(node).find((pin) => pin.name === implicitPin));
    const gx = cx + local.x * k;
    const gy = cy + local.y * k;
    const dir = local.side === "top" ? -1 : 1;
    ctx2.strokeStyle = C("#6f695f");
    ctx2.lineWidth = 1.2;
    ctx2.beginPath();
    ctx2.moveTo(gx, gy);
    ctx2.lineTo(gx, gy + dir * 6 * k);
    ctx2.stroke();
    for (let row = 0; row < 3; row += 1) {
      const half = (5 - row * 1.4) * k;
      const y = gy + dir * (6 + row * 4) * k;
      ctx2.beginPath();
      ctx2.moveTo(gx - half, y);
      ctx2.lineTo(gx + half, y);
      ctx2.stroke();
    }
    if (showNames) {
      ctx2.fillStyle = C("#6f695f");
      ctx2.font = `${clamp(6 * k, 4.2, 8.5)}px "Cascadia Code", Consolas, monospace`;
      ctx2.textAlign = "center";
      ctx2.fillText("\u81EA\u52A8\u63A5\u5730", gx, gy + dir * 22 * k);
    }
  }
  ctx2.restore();
}
export {
  deviceValueText,
  drawClassicDeviceNode,
  drawGbCircuitNode,
  drawGbDeviceNode,
  drawGbFunctionGlyph,
  resetGbLabelPlacement
};
