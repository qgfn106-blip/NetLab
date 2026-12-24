import { GB_SYMBOLS } from "./gb_symbols_data.js";
function snapCoordToGrid(value, step) {
  const safeStep = Number.isFinite(step) && step > 0 ? step : 1;
  const snapped = Math.round(value / safeStep) * safeStep;
  const cleaned = Math.round(snapped * 1e6) / 1e6;
  return Object.is(cleaned, -0) ? 0 : cleaned;
}
function gbSymbolSpec(kind) {
  if (typeof kind !== "string" || !kind) return null;
  return Object.prototype.hasOwnProperty.call(GB_SYMBOLS, kind) ? GB_SYMBOLS[kind] : null;
}
function gbSymbolPins(kind) {
  return gbSymbolSpec(kind)?.pins || [];
}
function gbSymbolBBox(kind) {
  return gbSymbolSpec(kind)?.bbox || null;
}
function gbSymbolOffset(dx, dy, rotationDeg) {
  const rad = rotationDeg * Math.PI / 180;
  const cos = Math.cos(rad);
  const sin = Math.sin(rad);
  const x = dx * cos + dy * sin;
  const y = dx * sin - dy * cos;
  const clean = (value) => {
    const rounded = Math.round(value * 1e9) / 1e9;
    return Object.is(rounded, -0) ? 0 : rounded;
  };
  return { x: clean(x), y: clean(y) };
}
function gbSymbolPinOffset(kind, pinName, rotationDeg, mirror = "") {
  const name = String(pinName ?? "");
  const pin = gbSymbolPins(kind).find((item) => item.name === name);
  if (!pin) return null;
  const lx = mirror.includes("x") ? -pin.x : pin.x;
  const ly = mirror.includes("y") ? -pin.y : pin.y;
  const offset = gbSymbolOffset(lx, ly, rotationDeg);
  return { dx: offset.x, dy: offset.y };
}
function gbSymbolPinGridSnapOffset(kind, pinName, rotationDeg, mirror = "", step = 10) {
  const raw = gbSymbolPinOffset(kind, pinName, rotationDeg, mirror);
  if (!raw) return null;
  const dx = snapCoordToGrid(raw.dx, step);
  const dy = snapCoordToGrid(raw.dy, step);
  return {
    dx,
    dy,
    residualX: Math.round((dx - raw.dx) * 1e6) / 1e6,
    residualY: Math.round((dy - raw.dy) * 1e6) / 1e6
  };
}
function gbSymbolWorldBBox(kind, rotationDeg) {
  const bbox = gbSymbolBBox(kind);
  if (!bbox) return null;
  const [x0, y0, x1, y1] = bbox;
  const corners = [
    gbSymbolOffset(x0, y0, rotationDeg),
    gbSymbolOffset(x1, y0, rotationDeg),
    gbSymbolOffset(x1, y1, rotationDeg),
    gbSymbolOffset(x0, y1, rotationDeg)
  ];
  let minX = Infinity;
  let minY = Infinity;
  let maxX = -Infinity;
  let maxY = -Infinity;
  for (const corner of corners) {
    minX = Math.min(minX, corner.x);
    minY = Math.min(minY, corner.y);
    maxX = Math.max(maxX, corner.x);
    maxY = Math.max(maxY, corner.y);
  }
  return { x: minX, y: minY, w: maxX - minX, h: maxY - minY };
}
function gbSymbolLabelOffset(kind, rotationDeg, role) {
  const spec = gbSymbolSpec(kind);
  if (!spec) return null;
  const slots = spec.label_slots || [];
  const slot = slots.find((item) => item.role === role);
  if (!slot) return null;
  const offset = gbSymbolOffset(slot.x, slot.y, rotationDeg);
  return { x: offset.x, y: offset.y, anchor: slot.anchor || "center" };
}
function gbSymbolTextAlign(anchor) {
  if (anchor === "start") return "left";
  if (anchor === "end") return "right";
  return "center";
}
function drawGbSymbol(ctx, kind, style, cx, cy, k, rotationDeg, draw) {
  const spec = gbSymbolSpec(kind);
  if (!spec) return false;
  const variant = spec.variants[style] || spec.variants.gb;
  const primitives = variant?.primitives || [];
  const fontFamily = draw.fontFamily || '"Microsoft YaHei", "Cascadia Code", Consolas, sans-serif';
  const textColor = draw.textColor || draw.color;
  ctx.save();
  ctx.translate(cx, cy);
  ctx.rotate(rotationDeg * Math.PI / 180);
  const mirror = draw.mirror || "";
  ctx.scale(k * (mirror.includes("x") ? -1 : 1), -k * (mirror.includes("y") ? -1 : 1));
  ctx.strokeStyle = draw.color;
  ctx.fillStyle = draw.color;
  ctx.lineWidth = draw.lineWidth / Math.max(k, 1e-4);
  ctx.lineJoin = "round";
  ctx.lineCap = "round";
  for (const primitive of primitives) {
    if (primitive.type === "line" || primitive.type === "polyline") {
      const points = primitive.points || [];
      if (points.length < 2) continue;
      ctx.beginPath();
      ctx.moveTo(points[0][0], points[0][1]);
      for (let index = 1; index < points.length; index += 1) {
        ctx.lineTo(points[index][0], points[index][1]);
      }
      ctx.stroke();
    } else if (primitive.type === "polygon") {
      const points = primitive.points || [];
      if (points.length < 3) continue;
      ctx.beginPath();
      ctx.moveTo(points[0][0], points[0][1]);
      for (let index = 1; index < points.length; index += 1) {
        ctx.lineTo(points[index][0], points[index][1]);
      }
      ctx.closePath();
      if (primitive.fill) ctx.fill();
      ctx.stroke();
    } else if (primitive.type === "circle") {
      const center = primitive.center || [0, 0];
      ctx.beginPath();
      ctx.arc(center[0], center[1], primitive.radius || 0, 0, Math.PI * 2);
      ctx.stroke();
    } else if (primitive.type === "arc") {
      const center = primitive.center || [0, 0];
      const width = primitive.width || 0;
      const height = primitive.height || 0;
      if (width <= 0 || height <= 0) continue;
      const theta1 = (primitive.theta1 ?? 0) * Math.PI / 180;
      const theta2 = (primitive.theta2 ?? 180) * Math.PI / 180;
      ctx.beginPath();
      ctx.ellipse(center[0], center[1], width / 2, height / 2, 0, theta1, theta2, false);
      ctx.stroke();
    } else if (primitive.type === "text") {
      const text = primitive.text || "";
      if (!text) continue;
      const pos = primitive.pos || [0, 0];
      ctx.save();
      ctx.translate(pos[0], pos[1]);
      ctx.scale(1, -1);
      ctx.fillStyle = textColor;
      ctx.font = `600 ${primitive.size || 9}px ${fontFamily}`;
      ctx.textAlign = "center";
      ctx.textBaseline = "middle";
      ctx.fillText(text, 0, 0);
      ctx.restore();
    }
  }
  ctx.restore();
  return true;
}
export {
  drawGbSymbol,
  gbSymbolBBox,
  gbSymbolLabelOffset,
  gbSymbolOffset,
  gbSymbolPinGridSnapOffset,
  gbSymbolPinOffset,
  gbSymbolPins,
  gbSymbolSpec,
  gbSymbolTextAlign,
  gbSymbolWorldBBox,
  snapCoordToGrid
};
