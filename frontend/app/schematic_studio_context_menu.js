import { FALLBACK_SYMBOLS, uid } from "./schematic_studio_core.js";
function installStudioContextMenu(ctx) {
  const { svg, doc } = ctx;
  svg.addEventListener("contextmenu", (evt) => {
    evt.preventDefault();
    const target = evt.target;
    const w = ctx.toWorld(evt);
    const devEl = target?.closest?.("[data-dev-id]");
    if (devEl) {
      const devId = devEl.getAttribute("data-dev-id");
      const dev = doc.devices.find((d) => d.id === devId);
      if (dev) {
        ctx.clearSelection();
        ctx.selectedDevId = devId;
        ctx.render();
        ctx.refreshInspector();
        ctx.showContextMenu(evt.clientX, evt.clientY, [
          { title: true, label: `\u5143\u4EF6 ${dev.name} (${dev.kind})` },
          { label: "\u65CB\u8F6C 90\xB0 (R)", action: ctx.rotateSelected },
          { label: "\u6C34\u5E73\u955C\u50CF X (H)", action: () => ctx.mirrorSelected("x") },
          { label: "\u5782\u76F4\u955C\u50CF Y", action: () => ctx.mirrorSelected("y") },
          { label: "\u590D\u5236\u5143\u4EF6", action: () => ctx.addDeviceAtWorld(dev.kind, dev.x + doc.grid * 2, dev.y + doc.grid * 2) },
          { sep: true, label: "" },
          { label: "\u5220\u9664\u5143\u4EF6", danger: true, action: ctx.deleteSelected }
        ]);
        return;
      }
    }
    const wireEl = target?.closest?.("[data-wire-id],[data-wire-hit-id]");
    if (wireEl) {
      const wireId = wireEl.getAttribute("data-wire-id") || wireEl.getAttribute("data-wire-hit-id");
      ctx.clearSelection();
      ctx.selectedWireId = wireId;
      ctx.render();
      ctx.refreshInspector();
      ctx.showContextMenu(evt.clientX, evt.clientY, [
        { title: true, label: "\u5BFC\u7EBF\u64CD\u4F5C" },
        { label: "\u5728\u6B64\u5EFA\u7ACB\u4E2D\u5FC3\u8282\u70B9\uFF08\u6253\u65AD\u5E76\u8FDE\u63A5\uFF09", action: () => ctx.insertJunctionOnWire(wireId, w.x, w.y) },
        { sep: true, label: "" },
        { label: "\u5220\u9664\u5BFC\u7EBF", danger: true, action: ctx.deleteSelected }
      ]);
      return;
    }
    const jnEl = target?.closest?.("[data-junction-id]");
    if (jnEl) {
      const jnId = jnEl.getAttribute("data-junction-id");
      ctx.clearSelection();
      ctx.selectedJunctionId = jnId;
      ctx.render();
      ctx.refreshInspector();
      ctx.showContextMenu(evt.clientX, evt.clientY, [
        { title: true, label: "\u4E2D\u5FC3\u8282\u70B9\u64CD\u4F5C" },
        { label: "\u5220\u9664\u8282\u70B9\u53CA\u5173\u8054\u5BFC\u7EBF", danger: true, action: ctx.deleteSelected }
      ]);
      return;
    }
    const txtEl = target?.closest?.("[data-text-id]");
    if (txtEl) {
      const txtId = txtEl.getAttribute("data-text-id");
      const t = doc.texts.find((item) => item.id === txtId);
      if (t) {
        ctx.clearSelection();
        ctx.selectedTextId = txtId;
        ctx.render();
        ctx.refreshInspector();
        ctx.showContextMenu(evt.clientX, evt.clientY, [
          { title: true, label: "\u6587\u5B57\u6807\u6CE8" },
          {
            label: "\u7F16\u8F91\u6587\u5B57\u5185\u5BB9",
            action: () => {
              const next = window.prompt("\u4FEE\u6539\u6587\u5B57\u5185\u5BB9\uFF1A", t.content);
              if (next !== null) {
                ctx.pushHistory();
                t.content = next;
                ctx.render();
                ctx.refreshInspector();
              }
            }
          },
          { sep: true, label: "" },
          { label: "\u5220\u9664\u6587\u5B57", danger: true, action: ctx.deleteSelected }
        ]);
        return;
      }
    }
    ctx.showContextMenu(evt.clientX, evt.clientY, [
      { title: true, label: "\u5728\u6B64\u6DFB\u52A0\u5143\u4EF6" },
      ...["resistor", "capacitor", "inductor", "diode", "opamp", "vsource", "npn"].map((kind) => ({
        label: `+ ${FALLBACK_SYMBOLS[kind]?.label || kind}`,
        action: () => ctx.addDeviceAtWorld(kind, w.x, w.y)
      })),
      { sep: true, label: "" },
      { label: "\u25CF \u5EFA\u7ACB\u4E2D\u5FC3\u8282\u70B9", action: () => ctx.addJunctionAtWorld(w.x, w.y, "junction") },
      { label: "\u23DA \u6DFB\u52A0\u63A5\u5730\u8282\u70B9", action: () => ctx.addJunctionAtWorld(w.x, w.y, "ground") },
      {
        label: "T \u6DFB\u52A0\u6587\u5B57\u6807\u6CE8",
        action: () => {
          const content = window.prompt("\u8BF7\u8F93\u5165\u6807\u6CE8\u6587\u5B57\uFF1A", "");
          if (content && content.trim()) {
            ctx.pushHistory();
            doc.texts.push({ id: uid("txt"), content: content.trim(), x: ctx.snap(w.x, ctx.step()), y: ctx.snap(w.y, ctx.step()), fontSize: 14, color: "#a8541f" });
            ctx.render();
          }
        }
      },
      { sep: true, label: "" },
      { label: "\u9002\u5E94\u753B\u5E03", action: ctx.fitView }
    ]);
  });
}
export {
  installStudioContextMenu
};
