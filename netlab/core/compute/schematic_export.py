"""R18/R19 + S4：把电路场景通过 SchematicExportIR 导出为静态 SVG。

设计边界：
- IR 负责兼容旧场景、器件/网络/导线/标签语义，渲染器只消费 IR；
- 符号图形来自 schematic_symbols.GBElement（SchemDraw 公开 Element/Segment API）；
- SchemDraw 缺失时抛 ComputeError，由 API 返回可读安装提示；
- 本模块不写用户文件，destination 由桌面壳/浏览器负责。
"""

from __future__ import annotations

import html
import json
import re
from typing import Any

from .nodal import ComputeError
from .schematic_export_ir import (
    SCHEMA,
    ExportOptions,
    SchematicExportIR,
    build_schematic_export_ir,
)
from .schematic_symbols import GBElement, SymbolSpecError, UnsupportedSymbolError


def _load_schemdraw() -> tuple[Any, Any]:
    try:
        import matplotlib
        import schemdraw
        from schemdraw import elements as el
    except ImportError as exc:  # pragma: no cover - 环境差异
        raise ComputeError(
            "导出原理图需要 SchemDraw：请运行 python -m pip install schemdraw"
        ) from exc
    # 保留可搜索/可访问的 <text>，而不是把文字转成 path 轮廓。
    matplotlib.rcParams["svg.fonttype"] = "none"
    # 0.127 mm/world × 20 world/grid = 2.54 mm；1 world = 0.127 mm = 0.005 in。
    # 不设置时 SchemDraw 默认 0.5 in/world，导出图为物理尺寸的 100 倍且线宽过细。
    schemdraw.config(inches_per_unit=0.005)
    return schemdraw, el


def _strip_svg_noise(text: str) -> str:
    """去掉 matplotlib 注入的时间戳/注释，保证同一 IR 可复现。"""
    text = re.sub(r"<metadata>.*?</metadata>", "", text, flags=re.DOTALL)
    text = re.sub(r"<!--.*?-->", "", text, flags=re.DOTALL)
    return text


def _decorate_svg(
    svg: str, title: str, meta: str, *, margin: float = 18.0, scale: float = 1.0
) -> str:
    """给 SchemDraw 的 SVG 套一层打印图框：留白 + 边框 + 标题栏。

    margin 是内容与图框之间的留白（世界单位，0–120），标题栏固定占 28 单位；
    留白小于 10 时按 10 处理，保证边框与标题不压住内容。
    scale 是整图输出倍率（0.25–4）：同时缩放 viewBox、物理尺寸、线宽与文字。
    """
    match = re.search(r'viewBox="0 0 ([0-9.]+) ([0-9.]+)"', svg)
    if not match:
        return svg
    width, height = float(match.group(1)), float(match.group(2))
    edge = max(float(margin), 10.0)
    pad_x = edge
    pad_top = edge + 16.0
    pad_bottom = edge + 12.0
    outer_w = width + pad_x * 2
    outer_h = height + pad_top + pad_bottom
    out_w = outer_w * float(scale)
    out_h = outer_h * float(scale)
    svg = svg.replace(match.group(0), f'viewBox="0 0 {out_w:g} {out_h:g}"')
    svg = re.sub(r'width="[0-9.]+(?:pt|px)?"', f'width="{out_w:g}pt"', svg, count=1)
    svg = re.sub(r'height="[0-9.]+(?:pt|px)?"', f'height="{out_h:g}pt"', svg, count=1)
    title_y = edge + 1.0
    meta_y = edge + 11.0
    head = f"""<g transform="scale({float(scale):g})"><rect x="0.5" y="0.5" width="{outer_w - 1:g}" height="{outer_h - 1:g}" fill="#ffffff" stroke="#333333" stroke-width="1.2"/>
<rect x="5" y="5" width="{outer_w - 10:g}" height="{outer_h - 10:g}" fill="none" stroke="#333333" stroke-width="0.6"/>
<text x="10" y="{title_y:g}" font-family="Microsoft YaHei, sans-serif" font-size="10" font-weight="600" fill="#222222">{html.escape(title)}</text>
<text x="10" y="{meta_y:g}" font-family="Microsoft YaHei, sans-serif" font-size="7" fill="#666666">{html.escape(meta)}</text>
<g transform="translate({pad_x:g},{pad_top:g})">"""
    svg = re.sub(r"(<svg\b[^>]*>)", lambda m: m.group(1) + head, svg, count=1)
    footer = (
        f'</g><text x="{outer_w - 12:g}" y="{outer_h - 10:g}" text-anchor="end" '
        'font-family="Microsoft YaHei, sans-serif" font-size="6" fill="#777777">'
        "NetLab</text></g></svg>"
    )
    return svg.replace("</svg>", footer, 1)


def _label_halign(placement: str) -> str:
    if placement == "left":
        return "right"
    if placement == "right":
        return "left"
    return "center"


def _label_valign(placement: str) -> str:
    if placement == "above":
        return "bottom"
    if placement == "below":
        return "top"
    return "center"


def _draw_unknown(drawing: Any, el: Any, device: Any) -> None:
    cx = float(device.center["x"])
    cy = -float(device.center["y"])
    half_w, half_h = 40.0, 30.0
    points = [
        (cx - half_w, cy - half_h),
        (cx + half_w, cy - half_h),
        (cx + half_w, cy + half_h),
        (cx - half_w, cy + half_h),
        (cx - half_w, cy - half_h),
    ]
    for start, end in zip(points, points[1:]):
        drawing.add(el.Line().at(start).to(end))
    drawing.add(el.Label().at((cx, cy)).label(f"不支持: {device.kind}", fontsize=8))


def _attr(value: Any) -> str:
    return html.escape(str(value), quote=True)


def _structure_layer(ir: SchematicExportIR) -> str:
    """附加机器可读结构层（display:none），不改变视觉渲染。

    结构 oracle 需要稳定的 owner id、pin anchor、junction/crossing 坐标，
    但 Matplotlib 的 line2d 分组不稳定；这里以独立结构层承载，不改动
    SchemDraw 的真实图形。
    """
    root = '<g id="netlab-structure" display="none" data-schema="netlab-schematic-structure/1">'
    parts = [root]
    for device in ir.devices:
        bbox = device.bbox or {}
        parts.append(
            '<g class="netlab-symbol" data-owner-id="%s" data-kind="%s" data-name="%s" '
            'data-center-x="%s" data-center-y="%s" data-rotation="%s" data-mirror="%s" '
            'data-bbox-left="%s" data-bbox-top="%s" data-bbox-right="%s" data-bbox-bottom="%s">'
            % (
                _attr(device.id), _attr(device.kind), _attr(device.name),
                _attr(device.center["x"]), _attr(device.center["y"]), _attr(device.rotation_deg),
                _attr(device.mirror),
                _attr(bbox.get("left", "")), _attr(bbox.get("top", "")),
                _attr(bbox.get("right", "")), _attr(bbox.get("bottom", "")),
            )
        )
        for pin in device.pins:
            parts.append(
                '<circle class="netlab-pin-anchor" data-owner-id="%s" data-pin-name="%s" '
                'data-pin-role="%s" data-x="%s" data-y="%s" cx="%s" cy="%s" r="0"/>'
                % (
                    _attr(device.id), _attr(pin.name), _attr(pin.role),
                    _attr(pin.x), _attr(pin.y), _attr(pin.x), _attr(-pin.y),
                )
            )
        parts.append("</g>")
    for wire in ir.wires:
        points = [[float(point["x"]), float(point["y"])] for point in wire.points]
        parts.append(
            '<g class="netlab-wire" data-owner-id="%s" data-net-id="%s" data-points="%s">'
            '<polyline points="%s"/></g>'
            % (
                _attr(wire.id), _attr(wire.net_id),
                _attr(json.dumps(points, ensure_ascii=False, separators=(",", ":"))),
                _attr(" ".join(f"{x:g},{y:g}" for x, y in points)),
            )
        )
    for junction in ir.junctions:
        parts.append(
            '<circle class="netlab-junction" data-reason="%s" data-x="%s" data-y="%s" cx="%s" cy="%s" r="1.6"/>'
            % (_attr(junction.reason), _attr(junction.x), _attr(junction.y), _attr(junction.x), _attr(-junction.y))
        )
    for crossing in ir.crossings:
        parts.append(
            '<circle class="netlab-crossing" data-x="%s" data-y="%s" data-over-wire="%s" data-under-wire="%s" cx="%s" cy="%s" r="1.6"/>'
            % (
                _attr(crossing.x), _attr(crossing.y), _attr(crossing.over_wire_id),
                _attr(crossing.under_wire_id), _attr(crossing.x), _attr(-crossing.y),
            )
        )
    parts.append("</g>")
    payload = json.dumps(ir.to_dict(), ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    parts.append(
        '<metadata id="netlab-ir" data-schema="%s">%s</metadata>'
        % (_attr(SCHEMA), html.escape(payload, quote=False))
    )
    return "".join(parts)


def render_schematic_svg(ir: SchematicExportIR) -> str:
    """把 IR 渲染为 SVG 文本；不读写用户文件。"""
    schemdraw, el = _load_schemdraw()
    drawing = schemdraw.Drawing(show=False)
    drawing.config(fontsize=5.5, font="Microsoft YaHei", lw=0.8)

    # 先画导线：颜色/线宽统一，且不产生任何文字。
    for wire in ir.wires:
        points = [(float(point["x"]), -float(point["y"])) for point in wire.points]
        for start, end in zip(points, points[1:]):
            drawing.add(el.Line().at(start).to(end))

    for junction in ir.junctions:
        drawing.add(el.Dot(radius=1.6).at((float(junction.x), -float(junction.y))))
    for crossing in ir.crossings:
        drawing.add(
            el.Dot(radius=1.6, open=True).at((float(crossing.x), -float(crossing.y)))
        )

    unsupported_ids = {item.id for item in ir.unsupported}
    for device in ir.devices:
        if device.id in unsupported_ids:
            _draw_unknown(drawing, el, device)
            continue
        try:
            element = GBElement(device.kind, style=ir.style)
        except (UnsupportedSymbolError, SymbolSpecError):
            _draw_unknown(drawing, el, device)
            continue
        # 与前端 drawGbSymbol 同序：先局部镜像，再旋转（SchemDraw 在 theta 前应用 flip/reverse）。
        if "x" in device.mirror:
            element.reverse()
        if "y" in device.mirror:
            element.flip()
        drawing.add(
            element.at((float(device.center["x"]), -float(device.center["y"]))).theta(
                -float(device.rotation_deg)
            )
        )

    for ground in ir.grounds:
        try:
            element = GBElement("ground", style=ir.style)
        except (UnsupportedSymbolError, SymbolSpecError):
            continue
        drawing.add(element.at((float(ground.x), -float(ground.y))))

    for label in ir.labels:
        drawing.add(
            el.Label()
            .at((float(label.anchor["x"]), -float(label.anchor["y"])))
            .label(
                label.text,
                halign=_label_halign(label.placement),
                valign=_label_valign(label.placement),
                fontsize=5.5,
            )
        )

    svg = drawing.get_imagedata("svg")
    text = svg.decode("utf-8", errors="replace") if isinstance(svg, bytes) else str(svg)
    clean = _normalise_svg_ids(_strip_svg_noise(text))
    return clean.replace("</svg>", _structure_layer(ir) + "</svg>", 1)


def _normalise_svg_ids(svg: str) -> str:
    """把 Matplotlib 的随机 clipPath id 归一成稳定序号，保证导出可复现。"""
    mapping: dict[str, str] = {}

    def replace_id(match: "re.Match[str]") -> str:
        old = match.group(1)
        if old not in mapping:
            mapping[old] = f"clip{len(mapping) + 1}"
        return 'id="' + mapping[old] + '"'

    svg = re.sub(r'id="(p[0-9a-f]+)"', replace_id, svg)

    def replace_ref(match: "re.Match[str]") -> str:
        old = match.group(1)
        return "url(#" + mapping.get(old, old) + ")"

    return re.sub(r"url\(#(p[0-9a-f]+)\)", replace_ref, svg)


def export_schematic_document(
    scene: Any,
    *,
    project_name: str = "",
    network_name: str = "",
    style: str = "gb",
    route: str = "orthogonal",
    include_values: bool = True,
    margin: float = 18.0,
    scale: float = 1.0,
) -> dict[str, Any]:
    """返回可被 API 直接序列化的完整导出文档（SVG + 诊断）。"""
    if style not in ("gb", "classic"):
        raise ComputeError("原理图样式仅支持 gb 或 classic")
    if route not in ("orthogonal", "free", "straight"):
        raise ComputeError("导线走线模式仅支持 orthogonal、free 或 straight")
    if not (0.0 <= float(margin) <= 120.0):
        raise ComputeError("图纸留白 margin 必须在 0–120 之间")
    if not (0.25 <= float(scale) <= 4.0):
        raise ComputeError("缩放 scale 必须在 0.25–4 之间")
    options = ExportOptions(style=style, route_mode=route, include_values=include_values)
    ir = build_schematic_export_ir(scene, options=options)
    svg = render_schematic_svg(ir)
    title = " — ".join(
        part for part in (project_name.strip(), network_name.strip()) if part
    )
    meta = (
        f"{ir.stats.nodes} 节点 · {ir.stats.devices} 元件 · "
        f"{ir.stats.wires} 导线 · {style} · {route}"
    )
    decorated = _decorate_svg(
        svg, title or "NetLab 原理图", meta, margin=float(margin), scale=float(scale)
    )
    return {
        "ok": True,
        "svg": decorated,
        "filename": svg_filename(project_name),
        "style": style,
        "route": route,
        "margin": float(margin),
        "scale": float(scale),
        "warnings": [item.to_dict() for item in ir.warnings],
        "unsupported": [item.to_dict() for item in ir.unsupported],
        "stats": ir.stats.to_dict(),
    }


def _studio_layer_visible(layers: Any, layer_id: str) -> bool:
    """按 StudioDoc.layers 的 visible 标志决定某层是否导出。"""
    if isinstance(layers, list):
        for layer in layers:
            if isinstance(layer, dict) and str(layer.get("id")) == layer_id:
                return bool(layer.get("visible", True))
    return True


def _studio_num(value: Any) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return 0.0


def _studio_primitive_markup(dev: dict[str, Any]) -> str:
    """生成一个 StudioDevice 的 gb 符号图元（与前端 renderPrimitives 同形）。"""
    from .schematic_symbols import SymbolSpecError, UnsupportedSymbolError, symbol_spec

    try:
        spec = symbol_spec(str(dev.get("kind", "")), "gb")
    except (UnsupportedSymbolError, SymbolSpecError):
        return ""
    prims = (spec.get("variants", {}).get("gb", {}) or {}).get("primitives") or []
    parts: list[str] = []
    for primitive in prims:
        if not isinstance(primitive, dict):
            continue
        ptype = primitive.get("type")
        if ptype in ("line", "polyline"):
            pts = " ".join(
                "%g,%g" % (_studio_num(pt[0]), _studio_num(pt[1]))
                for pt in (primitive.get("points") or [])
                if isinstance(pt, (list, tuple)) and len(pt) >= 2
            )
            parts.append(
                '<polyline points="%s" fill="none" stroke="currentColor" '
                'stroke-width="1.6" stroke-linecap="round"/>' % _attr(pts)
            )
        elif ptype == "polygon":
            pts = " ".join(
                "%g,%g" % (_studio_num(pt[0]), _studio_num(pt[1]))
                for pt in (primitive.get("points") or [])
                if isinstance(pt, (list, tuple)) and len(pt) >= 2
            )
            fill = "currentColor" if primitive.get("fill") else "none"
            parts.append(
                '<polygon points="%s" fill="%s" stroke="currentColor" stroke-width="1.5"/>'
                % (_attr(pts), fill)
            )
        elif ptype == "circle":
            center = primitive.get("center") or [0, 0]
            parts.append(
                '<circle cx="%g" cy="%g" r="%g" fill="none" stroke="currentColor" stroke-width="1.5"/>'
                % (_studio_num(center[0]), _studio_num(center[1]), _studio_num(primitive.get("radius")))
            )
    return "".join(parts)


def render_studio_document_svg(payload: dict[str, Any]) -> dict[str, Any]:
    """把独立原理图编辑器提交的 StudioDoc 确定性渲染为干净分层 SVG（零回写）。

    直接消费前端传来的 devices / wires / texts / layers（顺序与 visible），
    不读取也不修改 ``service.scene``；同一 payload 始终生成同一份 SVG。
    """
    if not isinstance(payload, dict):
        raise ComputeError("StudioDoc 必须是 JSON 对象")
    doc: dict[str, Any] = payload
    if isinstance(payload.get("doc"), dict):
        doc = payload["doc"]

    devices = doc.get("devices") if isinstance(doc.get("devices"), list) else []
    wires = doc.get("wires") if isinstance(doc.get("wires"), list) else []
    texts = doc.get("texts") if isinstance(doc.get("texts"), list) else []
    layers = doc.get("layers")

    # 按 layers 声明顺序分层输出；未知 id 视作默认可见。frame 在干净导出中无网格内容。
    order: list[str] = []
    if isinstance(layers, list):
        order = [str(item.get("id")) for item in layers if isinstance(item, dict) and item.get("id")]
    if not order:
        order = ["wires", "symbols", "labels", "annotations"]
    for required in ("wires", "symbols", "labels", "annotations"):
        if required not in order:
            order.append(required)

    layer_parts: dict[str, list[str]] = {key: [] for key in order}

    if _studio_layer_visible(layers, "wires"):
        for wire in wires:
            if not isinstance(wire, dict):
                continue
            points = wire.get("points") or []
            for index in range(0, max(0, len(points) - 1)):
                a, b = points[index], points[index + 1]
                layer_parts.setdefault("wires", []).append(
                    '<line data-wire-id="%s" data-seg="%d" x1="%g" y1="%g" x2="%g" y2="%g" '
                    'stroke="#111827" stroke-width="1.6" stroke-linecap="round"/>'
                    % (
                        _attr(wire.get("id", "")), index,
                        _studio_num(a.get("x")), _studio_num(a.get("y")),
                        _studio_num(b.get("x")), _studio_num(b.get("y")),
                    )
                )

    if _studio_layer_visible(layers, "symbols"):
        for dev in devices:
            if not isinstance(dev, dict):
                continue
            fx = -1 if "x" in str(dev.get("mirror") or "") else 1
            fy = -1 if "y" in str(dev.get("mirror") or "") else 1
            inner = _studio_primitive_markup(dev)
            layer_parts.setdefault("symbols", []).append(
                '<g data-dev-id="%s" data-kind="%s" data-rotation="%g" data-mirror="%s" '
                'transform="translate(%g,%g) rotate(%g) scale(%d,%d)">%s</g>'
                % (
                    _attr(dev.get("id", "")), _attr(dev.get("kind", "")),
                    _studio_num(dev.get("rotation")),
                    _attr(dev.get("mirror") or ""),
                    _studio_num(dev.get("x")), _studio_num(dev.get("y")),
                    _studio_num(dev.get("rotation")), fx, -fy,
                    inner,
                )
            )

    if _studio_layer_visible(layers, "labels"):
        for dev in devices:
            if not isinstance(dev, dict):
                continue
            lo = dev.get("labelOffset") or {}
            vo = dev.get("valueOffset") or {}
            layer_parts.setdefault("labels", []).append(
                '<text x="%g" y="%g" font-size="11" fill="#111827" text-anchor="middle">%s</text>'
                % (
                    _studio_num(dev.get("x")) + _studio_num(lo.get("x")),
                    _studio_num(dev.get("y")) + _studio_num(lo.get("y")),
                    _attr(dev.get("name", "")),
                )
            )
            if dev.get("value"):
                layer_parts.setdefault("labels", []).append(
                    '<text x="%g" y="%g" font-size="10" fill="#4b5563" text-anchor="middle">%s</text>'
                    % (
                        _studio_num(dev.get("x")) + _studio_num(vo.get("x")),
                        _studio_num(dev.get("y")) + _studio_num(vo.get("y")),
                        _attr(dev.get("value", "")),
                    )
                )

    if _studio_layer_visible(layers, "annotations"):
        for text in texts:
            if not isinstance(text, dict):
                continue
            layer_parts.setdefault("annotations", []).append(
                '<text data-text-id="%s" x="%g" y="%g" font-size="%g" fill="%s">%s</text>'
                % (
                    _attr(text.get("id", "")), _studio_num(text.get("x")),
                    _studio_num(text.get("y")), _studio_num(text.get("fontSize")),
                    _attr(text.get("color", "#111827")), _attr(text.get("content", "")),
                )
            )

    xs = [ _studio_num(p.get("x")) for d in devices if isinstance(d, dict) for p in (d.get("pins") or []) if isinstance(p, dict)]
    ys = [ _studio_num(p.get("y")) for d in devices if isinstance(d, dict) for p in (d.get("pins") or []) if isinstance(p, dict)]
    xs += [_studio_num(t.get("x")) for t in texts if isinstance(t, dict)]
    ys += [_studio_num(t.get("y")) for t in texts if isinstance(t, dict)]
    min_x = (min(xs) if xs else 0.0) - 60.0
    min_y = (min(ys) if ys else 0.0) - 60.0
    max_x = (max(xs) if xs else 400.0) + 60.0
    max_y = (max(ys) if ys else 300.0) + 60.0

    chunks: list[str] = []
    for layer_id in order:
        if layer_id == "frame":
            continue
        if not _studio_layer_visible(layers, layer_id):
            continue
        chunks.append(
            '<g class="studio-layer" data-layer="%s" id="studio-layer-%s">%s</g>'
            % (_attr(layer_id), _attr(layer_id), "".join(layer_parts.get(layer_id, [])))
        )

    svg = (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="%g %g %g %g" width="%g" height="%g">%s</svg>'
        % (min_x, min_y, max_x - min_x, max_y - min_y, max_x - min_x, max_y - min_y, "".join(chunks))
    )
    title = str(payload.get("title") or doc.get("title") or "netlab-schematic")
    return {
        "ok": True,
        "svg": svg,
        "filename": svg_filename(title),
        "warnings": [],
        "stats": {"devices": len(devices), "wires": len(wires), "texts": len(texts)},
    }


def scene_to_svg(
    scene: Any,
    *,
    project_name: str = "",
    network_name: str = "",
    style: str = "gb",
    route: str = "orthogonal",
    include_values: bool = True,
) -> str:
    """返回 SVG 文本；调用方负责 Content-Type 与文件名。"""
    if getattr(scene, "mode", "") != "circuit":
        raise ComputeError("原理图导出仅支持电路模式（circuit）")
    document = export_schematic_document(
        scene,
        project_name=project_name,
        network_name=network_name,
        style=style,
        route=route,
        include_values=include_values,
    )
    return str(document["svg"])


def svg_filename(project_name: str) -> str:
    stem = re.sub(r"[^\w\u4e00-\u9fff.-]+", "_", project_name.strip() or "schematic")
    return f"{stem[:60]}.svg"
