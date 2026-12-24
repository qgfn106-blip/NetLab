import { FALLBACK_SYMBOLS, uid } from './schematic_studio_core.js';
import type { Pt, StudioDoc } from './schematic_studio_core.js';

export interface StudioContextMenuContext {
  svg: SVGSVGElement;
  doc: StudioDoc;
  toWorld: (evt: { clientX: number; clientY: number }) => Pt;
  clearSelection: () => void;
  selectedDevId: string | null;
  selectedWireId: string | null;
  selectedJunctionId: string | null;
  selectedTextId: string | null;
  render: () => void;
  refreshInspector: () => void;
  rotateSelected: () => void;
  mirrorSelected: (axis: 'x' | 'y') => void;
  addDeviceAtWorld: (kind: string, wx: number, wy: number) => void;
  deleteSelected: () => void;
  showContextMenu: (clientX: number, clientY: number, items: Array<{ label: string; danger?: boolean; sep?: boolean; title?: boolean; action?: () => void }>) => void;
  insertJunctionOnWire: (wireId: string, wx: number, wy: number) => void;
  pushHistory: () => void;
  addJunctionAtWorld: (wx: number, wy: number, kind?: 'junction' | 'ground') => unknown;
  fitView: () => void;
  step: () => number;
  snap: (value: number, step: number) => number;
}

export function installStudioContextMenu(ctx: StudioContextMenuContext): void {
  const { svg, doc } = ctx;
  svg.addEventListener('contextmenu', (evt) => {
    evt.preventDefault();
    const target = evt.target as Element | null;
    const w = ctx.toWorld(evt);
    const devEl = target?.closest?.('[data-dev-id]');
    if (devEl) {
      const devId = devEl.getAttribute('data-dev-id')!;
      const dev = doc.devices.find((d) => d.id === devId);
      if (dev) {
        ctx.clearSelection(); ctx.selectedDevId = devId; ctx.render(); ctx.refreshInspector();
        ctx.showContextMenu(evt.clientX, evt.clientY, [
          { title: true, label: `元件 ${dev.name} (${dev.kind})` },
          { label: '旋转 90° (R)', action: ctx.rotateSelected },
          { label: '水平镜像 X (H)', action: () => ctx.mirrorSelected('x') },
          { label: '垂直镜像 Y', action: () => ctx.mirrorSelected('y') },
          { label: '复制元件', action: () => ctx.addDeviceAtWorld(dev.kind, dev.x + doc.grid * 2, dev.y + doc.grid * 2) },
          { sep: true, label: '' },
          { label: '删除元件', danger: true, action: ctx.deleteSelected },
        ]);
        return;
      }
    }
    const wireEl = target?.closest?.('[data-wire-id],[data-wire-hit-id]');
    if (wireEl) {
      const wireId = (wireEl.getAttribute('data-wire-id') || wireEl.getAttribute('data-wire-hit-id'))!;
      ctx.clearSelection(); ctx.selectedWireId = wireId; ctx.render(); ctx.refreshInspector();
      ctx.showContextMenu(evt.clientX, evt.clientY, [
        { title: true, label: '导线操作' },
        { label: '在此建立中心节点（打断并连接）', action: () => ctx.insertJunctionOnWire(wireId, w.x, w.y) },
        { sep: true, label: '' },
        { label: '删除导线', danger: true, action: ctx.deleteSelected },
      ]);
      return;
    }
    const jnEl = target?.closest?.('[data-junction-id]');
    if (jnEl) {
      const jnId = jnEl.getAttribute('data-junction-id')!;
      ctx.clearSelection(); ctx.selectedJunctionId = jnId; ctx.render(); ctx.refreshInspector();
      ctx.showContextMenu(evt.clientX, evt.clientY, [
        { title: true, label: '中心节点操作' },
        { label: '删除节点及关联导线', danger: true, action: ctx.deleteSelected },
      ]);
      return;
    }
    const txtEl = target?.closest?.('[data-text-id]');
    if (txtEl) {
      const txtId = txtEl.getAttribute('data-text-id')!;
      const t = doc.texts.find((item) => item.id === txtId);
      if (t) {
        ctx.clearSelection(); ctx.selectedTextId = txtId; ctx.render(); ctx.refreshInspector();
        ctx.showContextMenu(evt.clientX, evt.clientY, [
          { title: true, label: '文字标注' },
          {
            label: '编辑文字内容',
            action: () => {
              const next = window.prompt('修改文字内容：', t.content);
              if (next !== null) { ctx.pushHistory(); t.content = next; ctx.render(); ctx.refreshInspector(); }
            },
          },
          { sep: true, label: '' },
          { label: '删除文字', danger: true, action: ctx.deleteSelected },
        ]);
        return;
      }
    }
    // 空白处右键：添加元件 / 中心节点 / 文字
    ctx.showContextMenu(evt.clientX, evt.clientY, [
      { title: true, label: '在此添加元件' },
      ...(['resistor', 'capacitor', 'inductor', 'diode', 'opamp', 'vsource', 'npn'] as const).map((kind) => ({
        label: `+ ${FALLBACK_SYMBOLS[kind]?.label || kind}`,
        action: () => ctx.addDeviceAtWorld(kind, w.x, w.y),
      })),
      { sep: true, label: '' },
      { label: '● 建立中心节点', action: () => ctx.addJunctionAtWorld(w.x, w.y, 'junction') },
      { label: '⏚ 添加接地节点', action: () => ctx.addJunctionAtWorld(w.x, w.y, 'ground') },
      {
        label: 'T 添加文字标注',
        action: () => {
          const content = window.prompt('请输入标注文字：', '');
          if (content && content.trim()) {
            ctx.pushHistory();
            doc.texts.push({ id: uid('txt'), content: content.trim(), x: ctx.snap(w.x, ctx.step()), y: ctx.snap(w.y, ctx.step()), fontSize: 14, color: '#a8541f' });
            ctx.render();
          }
        },
      },
      { sep: true, label: '' },
      { label: '适应画布', action: ctx.fitView },
    ]);
  });
}
