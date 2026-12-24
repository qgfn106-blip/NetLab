function createStudioWindowHandlers(ctx) {
  const c = ctx;
  const onWindowPointerMove = (evt) => {
    const w = c.toWorld(evt);
    const s = c.step();
    c.cursorWorld = c.doc.snapEnabled ? { x: c.snap(w.x, s), y: c.snap(w.y, s) } : w;
    if (!c.dragState) {
      c.updateStatus();
      return;
    }
    const active = c.dragState;
    if (active.kind === "pan") {
      c.pan = {
        x: active.startPanX + (evt.clientX - active.startClientX),
        y: active.startPanY + (evt.clientY - active.startClientY)
      };
      c.render();
    } else if (active.kind === "device") {
      const dev = c.doc.devices.find((d) => d.id === active.devId);
      if (!dev) return;
      const snapped = c.snapDeviceByBestPin(dev, w.x - active.offsetX, w.y - active.offsetY, s, c.doc.snapEnabled, c.doc.grid);
      dev.x = snapped.x;
      dev.y = snapped.y;
      dev.pins = c.computeDevicePins(dev, c.doc.grid);
      c.updateWiresForNode(dev.id);
      c.render();
    } else if (active.kind === "junction") {
      const jn = c.doc.junctions.find((j) => j.id === active.junctionId);
      if (!jn) return;
      jn.x = c.doc.snapEnabled ? c.snap(w.x - active.offsetX, s) : w.x - active.offsetX;
      jn.y = c.doc.snapEnabled ? c.snap(w.y - active.offsetY, s) : w.y - active.offsetY;
      c.updateWiresForNode(jn.id);
      c.render();
    } else if (active.kind === "text") {
      const t = c.doc.texts.find((item) => item.id === active.textId);
      if (!t) return;
      t.x = c.doc.snapEnabled ? c.snap(w.x - active.offsetX, s) : w.x - active.offsetX;
      t.y = c.doc.snapEnabled ? c.snap(w.y - active.offsetY, s) : w.y - active.offsetY;
      c.render();
    } else if (active.kind === "segment") {
      const wire = c.doc.wires.find((item) => item.id === active.wireId);
      if (!wire) return;
      const idx = active.segIndex;
      const a = wire.points[idx];
      const b = wire.points[idx + 1];
      if (!a || !b) return;
      if (active.horiz) {
        const ny = c.doc.snapEnabled ? c.snap(w.y, s) : w.y;
        wire.points[idx] = { x: a.x, y: ny };
        wire.points[idx + 1] = { x: b.x, y: ny };
      } else {
        const nx = c.doc.snapEnabled ? c.snap(w.x, s) : w.x;
        wire.points[idx] = { x: nx, y: a.y };
        wire.points[idx + 1] = { x: nx, y: b.y };
      }
      wire.manual = true;
      c.render();
    } else if (active.kind === "marquee") {
      active.currentPt = w;
      c.render();
    } else if (active.kind === "wire-draw") {
      const hover = c.findNearestWireEndpoint(w, active.fromNodeId, active.fromPin);
      active.hoverTarget = hover;
      active.currentPt = hover ? hover.pt : c.doc.snapEnabled ? { x: c.snap(w.x, s), y: c.snap(w.y, s) } : w;
      c.render();
    }
    c.updateStatus();
  };
  const onWindowPointerUp = () => {
    const active = c.dragState;
    c.dragState = null;
    if (active && active.kind === "marquee") {
      const minX = Math.min(active.startPt.x, active.currentPt.x);
      const maxX = Math.max(active.startPt.x, active.currentPt.x);
      const minY = Math.min(active.startPt.y, active.currentPt.y);
      const maxY = Math.max(active.startPt.y, active.currentPt.y);
      c.multiSel.devices.clear();
      c.multiSel.junctions.clear();
      c.multiSel.texts.clear();
      for (const d of c.doc.devices) {
        if (d.x >= minX && d.x <= maxX && d.y >= minY && d.y <= maxY) {
          c.multiSel.devices.add(d.id);
          if (!c.selectedDevId) c.selectedDevId = d.id;
        }
      }
      for (const j of c.doc.junctions) {
        if (j.x >= minX && j.x <= maxX && j.y >= minY && j.y <= maxY) c.multiSel.junctions.add(j.id);
      }
      for (const x of c.doc.texts) {
        if (x.x >= minX && x.x <= maxX && x.y >= minY && x.y <= maxY) c.multiSel.texts.add(x.id);
      }
      const total = c.multiSel.devices.size + c.multiSel.junctions.size + c.multiSel.texts.size;
      if (total > 0) c.options.notify?.(`\u5DF2\u6846\u9009 ${total} \u9879\uFF08\u53EF Ctrl+C \u590D\u5236 / Ctrl+X \u526A\u5207\uFF09`, "ok");
      c.render();
      c.refreshInspector();
      return;
    }
    if (active && active.kind === "wire-draw") {
      if (active.hoverTarget) {
        c.pushHistory();
        const s = c.step();
        let targetNodeId = active.hoverTarget.nodeId;
        let targetPin = active.hoverTarget.pin;
        if (active.hoverTarget.wireId) {
          c.insertJunctionOnWire(active.hoverTarget.wireId, active.hoverTarget.pt.x, active.hoverTarget.pt.y);
          targetNodeId = c.selectedJunctionId || "";
          targetPin = "";
        }
        if (targetNodeId) {
          const a = c.findEndpoint(active.fromNodeId, active.fromPin) || { pt: active.startPt, n: { x: 0, y: 0 } };
          const b = c.findEndpoint(targetNodeId, targetPin) || { pt: active.hoverTarget.pt, n: { x: 0, y: 0 } };
          c.doc.wires.push({
            id: c.uid("wire"),
            fromNodeId: active.fromNodeId,
            fromPin: active.fromPin,
            toNodeId: targetNodeId,
            toPin: targetPin,
            points: c.routeWithStubs(a.pt, a.n, b.pt, b.n, s),
            manual: false
          });
          c.options.notify?.(active.hoverTarget.wireId ? "\u5DF2\u81EA\u52A8\u521B\u5EFA T \u578B\u5206\u652F\u8282\u70B9\u5E76\u8FDE\u63A5" : "\u5DF2\u8FDE\u63A5\u65B0\u5BFC\u7EBF", "ok");
          c.persistWorkspace();
        }
      }
      c.render();
      c.refreshInspector();
    }
  };
  const onWindowKeyDown = (evt) => {
    if (!document.body.contains(c.root)) {
      c.cleanup();
      return;
    }
    const target = evt.target;
    if (target && (target.tagName === "INPUT" || target.tagName === "TEXTAREA" || target.tagName === "SELECT")) return;
    if (evt.code === "Space") {
      c.spaceDown = true;
      c.svg.style.cursor = "grab";
      return;
    }
    if ((evt.ctrlKey || evt.metaKey) && evt.key.toLowerCase() === "z") {
      evt.preventDefault();
      if (evt.shiftKey) c.btnRedo.click();
      else c.btnUndo.click();
      return;
    }
    if ((evt.ctrlKey || evt.metaKey) && evt.key.toLowerCase() === "c") {
      const selDevs = c.doc.devices.filter((d) => d.id === c.selectedDevId || c.multiSel.devices.has(d.id));
      const selJns = c.doc.junctions.filter((j) => j.id === c.selectedJunctionId || c.multiSel.junctions.has(j.id));
      const selTxts = c.doc.texts.filter((x) => x.id === c.selectedTextId || c.multiSel.texts.has(x.id));
      const nodeSet = /* @__PURE__ */ new Set([...selDevs.map((d) => d.id), ...selJns.map((j) => j.id)]);
      const selWires = c.doc.wires.filter((w) => nodeSet.has(w.fromNodeId) && nodeSet.has(w.toNodeId));
      c.studioClipboard.devices = JSON.parse(JSON.stringify(selDevs));
      c.studioClipboard.junctions = JSON.parse(JSON.stringify(selJns));
      c.studioClipboard.wires = JSON.parse(JSON.stringify(selWires));
      c.studioClipboard.texts = JSON.parse(JSON.stringify(selTxts));
      c.options.notify?.(`\u5DF2\u590D\u5236 ${selDevs.length + selJns.length + selTxts.length} \u9879`, "ok");
      return;
    }
    if ((evt.ctrlKey || evt.metaKey) && evt.key.toLowerCase() === "x") {
      const selDevs = c.doc.devices.filter((d) => d.id === c.selectedDevId || c.multiSel.devices.has(d.id));
      const selJns = c.doc.junctions.filter((j) => j.id === c.selectedJunctionId || c.multiSel.junctions.has(j.id));
      const selTxts = c.doc.texts.filter((x) => x.id === c.selectedTextId || c.multiSel.texts.has(x.id));
      if (!selDevs.length && !selJns.length && !selTxts.length) return;
      c.pushHistory();
      const nodeSet = /* @__PURE__ */ new Set([...selDevs.map((d) => d.id), ...selJns.map((j) => j.id)]);
      const selWires = c.doc.wires.filter((w) => nodeSet.has(w.fromNodeId) && nodeSet.has(w.toNodeId));
      c.studioClipboard.devices = JSON.parse(JSON.stringify(selDevs));
      c.studioClipboard.junctions = JSON.parse(JSON.stringify(selJns));
      c.studioClipboard.wires = JSON.parse(JSON.stringify(selWires));
      c.studioClipboard.texts = JSON.parse(JSON.stringify(selTxts));
      c.doc.devices = c.doc.devices.filter((d) => !nodeSet.has(d.id));
      c.doc.junctions = c.doc.junctions.filter((j) => !nodeSet.has(j.id));
      c.doc.wires = c.doc.wires.filter((w) => !nodeSet.has(w.fromNodeId) && !nodeSet.has(w.toNodeId));
      const txtSet = new Set(selTxts.map((x) => x.id));
      c.doc.texts = c.doc.texts.filter((x) => !txtSet.has(x.id));
      c.clearSelection();
      c.multiSel.devices.clear();
      c.multiSel.junctions.clear();
      c.multiSel.texts.clear();
      c.render();
      c.refreshInspector();
      c.persistWorkspace();
      c.options.notify?.(`\u5DF2\u526A\u5207 ${selDevs.length + selJns.length + selTxts.length} \u9879`, "ok");
      return;
    }
    if ((evt.ctrlKey || evt.metaKey) && evt.key.toLowerCase() === "v") {
      if (!c.studioClipboard.devices.length && !c.studioClipboard.junctions.length && !c.studioClipboard.texts.length) return;
      c.pushHistory();
      const s = c.step();
      const off = s * 2;
      const idMap = /* @__PURE__ */ new Map();
      c.multiSel.devices.clear();
      c.multiSel.junctions.clear();
      c.multiSel.texts.clear();
      for (const orig of c.studioClipboard.devices) {
        const nid = c.uid("dev");
        idMap.set(orig.id, nid);
        const cloneDev = JSON.parse(JSON.stringify(orig));
        cloneDev.id = nid;
        cloneDev.name = `${orig.name}_copy`;
        cloneDev.x = c.snap(orig.x + off, s);
        cloneDev.y = c.snap(orig.y + off, s);
        cloneDev.pins = c.computeDevicePins(cloneDev, c.doc.grid);
        c.doc.devices.push(cloneDev);
        c.multiSel.devices.add(nid);
        c.selectedDevId = nid;
      }
      for (const orig of c.studioClipboard.junctions) {
        const nid = c.uid("junc");
        idMap.set(orig.id, nid);
        const cloneJn = JSON.parse(JSON.stringify(orig));
        cloneJn.id = nid;
        cloneJn.x = c.snap(orig.x + off, s);
        cloneJn.y = c.snap(orig.y + off, s);
        c.doc.junctions.push(cloneJn);
        c.multiSel.junctions.add(nid);
      }
      for (const orig of c.studioClipboard.wires) {
        const fn2 = idMap.get(orig.fromNodeId);
        const tn2 = idMap.get(orig.toNodeId);
        if (!fn2 || !tn2) continue;
        c.doc.wires.push({ id: c.uid("wire"), fromNodeId: fn2, fromPin: orig.fromPin, toNodeId: tn2, toPin: orig.toPin, points: orig.points.map((p) => ({ x: p.x + off, y: p.y + off })), manual: orig.manual });
      }
      for (const orig of c.studioClipboard.texts) {
        const nid = c.uid("txt");
        c.doc.texts.push({ id: nid, content: orig.content, x: c.snap(orig.x + off, s), y: c.snap(orig.y + off, s), fontSize: orig.fontSize, color: orig.color });
        c.multiSel.texts.add(nid);
      }
      c.render();
      c.refreshInspector();
      c.persistWorkspace();
      c.options.notify?.("\u5DF2\u7C98\u8D34\u9009\u4E2D\u5143\u7D20", "ok");
      return;
    }
    if ((evt.ctrlKey || evt.metaKey) && evt.key.toLowerCase() === "y") {
      evt.preventDefault();
      c.btnRedo.click();
      return;
    }
    const k = evt.key.toLowerCase();
    if (k === "escape") {
      c.closeContextMenu();
      c.dragState = null;
      c.setTool("select");
      c.render();
    } else if (k === "v") c.setTool("select");
    else if (k === "w") c.setTool("wire");
    else if (k === "j") c.setTool("junction");
    else if (k === "t") c.setTool("text");
    else if (k === "r") c.rotateSelected();
    else if (k === "h") c.mirrorSelected("x");
    else if (k === "g") c.btnSnapToggle.click();
    else if (k === "delete" || k === "backspace") {
      evt.preventDefault();
      c.deleteSelected();
    }
  };
  return { onWindowPointerMove, onWindowPointerUp, onWindowKeyDown };
}
function createStudioRefreshInspector(ctx) {
  const c = ctx;
  const refreshInspector = () => {
    c.inspectorBox.replaceChildren(c.el("h4", null, "\u5C5E\u6027\u68C0\u67E5"));
    const dev = c.doc.devices.find((d) => d.id === c.selectedDevId);
    if (dev) {
      const nameInput = c.el("input", "studio-input");
      nameInput.value = dev.name;
      nameInput.addEventListener("change", () => {
        c.pushHistory();
        dev.name = nameInput.value.trim() || dev.name;
        c.render();
      });
      const valInput = c.el("input", "studio-input");
      valInput.placeholder = "\u53C2\u6570\u503C\uFF08\u5982 10k\u03A9\uFF09";
      valInput.value = dev.value;
      valInput.addEventListener("change", () => {
        c.pushHistory();
        dev.value = valInput.value.trim();
        c.render();
      });
      c.inspectorBox.append(
        c.el("div", null, `\u5143\u4EF6\uFF1A${dev.kind} (${dev.x}, ${dev.y})`),
        nameInput,
        valInput,
        c.el("div", null, `\u65CB\u8F6C ${dev.rotation}\xB0 \xB7 \u955C\u50CF ${dev.mirror || "\u65E0"}`),
        c.button("\u5220\u9664\u6B64\u5143\u4EF6", "btn danger", c.deleteSelected)
      );
      return;
    }
    const jn = c.doc.junctions.find((j) => j.id === c.selectedJunctionId);
    if (jn) {
      c.inspectorBox.append(
        c.el("div", null, `\u8282\u70B9\uFF1A${jn.name} (${jn.x}, ${jn.y})`),
        c.button("\u5220\u9664\u6B64\u8282\u70B9", "btn danger", c.deleteSelected)
      );
      return;
    }
    const wire = c.doc.wires.find((w) => w.id === c.selectedWireId);
    if (wire) {
      c.inspectorBox.append(
        c.el("div", null, `\u5BFC\u7EBF\uFF1A${wire.manual ? "\u624B\u52A8\u8D70\u7EBF" : "\u81EA\u52A8\u6B63\u4EA4"}`),
        c.button("\u5728\u5BFC\u7EBF\u4E2D\u70B9\u5EFA\u7ACB\u4E2D\u5FC3\u8282\u70B9", "btn", () => {
          const mid = wire.points[Math.floor(wire.points.length / 2)] || wire.points[0];
          if (mid) c.insertJunctionOnWire(wire.id, mid.x, mid.y);
        }),
        c.button("\u5220\u9664\u6B64\u5BFC\u7EBF", "btn danger", c.deleteSelected)
      );
      return;
    }
    const txt = c.doc.texts.find((t) => t.id === c.selectedTextId);
    if (txt) {
      const contentIn = c.el("input", "studio-input");
      contentIn.value = txt.content;
      contentIn.addEventListener("change", () => {
        c.pushHistory();
        txt.content = contentIn.value;
        c.render();
      });
      c.inspectorBox.append(c.el("div", null, `\u6587\u5B57 (${txt.x}, ${txt.y})`), contentIn, c.button("\u5220\u9664\u6587\u5B57", "btn danger", c.deleteSelected));
      return;
    }
    c.inspectorBox.append(c.el("div", "studio-status", "\u672A\u9009\u4E2D\u5BF9\u8C61"));
  };
  return refreshInspector;
}
export {
  createStudioRefreshInspector,
  createStudioWindowHandlers
};
