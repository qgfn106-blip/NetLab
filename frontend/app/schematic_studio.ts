// 独立原理图绘制编辑界面：可实时改器件文字/参数/旋转/引脚镜像，并添加文字标注。
// 由导出对话框的「打开绘制编辑器」入口进入；复用 /api/export/schematic 的 SVG 预览。
import { el, div, button } from './ui.js';
import { state, ui } from './state.js';
import { closeModal } from './dialogs_build.js';
import { jsonRequest } from './net.js';

export interface SchematicStudioOptions {
  preview: () => Promise<string>;
  notify?: (message: string, kind?: string) => void;
}

export interface StudioAnnotation {
  id: string;
  text: string;
  x: number;
  y: number;
  size?: number;
}

let studioNoteList: StudioAnnotation[] | null = null;

export function sceneAnnotations(): StudioAnnotation[] {
  if (!studioNoteList) studioNoteList = [];
  const scene = state.scene as unknown as { annotations?: StudioAnnotation[] } | null;
  if (scene) scene.annotations = studioNoteList;
  return studioNoteList;
}

function escapeXml(text: string): string {
  return text.replace(/[<>&\"]/g, (ch) => ({ '<': '&lt;', '>': '&gt;', '&': '&amp;', '\"': '&quot;' }[ch] || ch));
}

/** 把场景里的文字标注叠到后端返回的 SVG 上（编辑器实时预览用）。 */
export function annotateSvg(svg: string, list: StudioAnnotation[]): string {
  if (!list.length) return svg;
  const marks = list.map((a) => `<text x="${a.x}" y="${a.y}" font-size="${a.size || 18}" fill="#a8541f" font-family="Microsoft YaHei, sans-serif">${escapeXml(a.text)}</text>`).join('');
  return svg.replace('</svg>', marks + '</svg>');
}

export function openSchematicStudio(options: SchematicStudioOptions): void {
  closeModal();
  const root = div('schematic-studio');
  const title = el('h3', null, '原理图绘制编辑器');
  const help = el('p', 'help', '左侧为实时预览：选中器件可改文字/参数/旋转/引脚镜像；添加文字后立即叠到图上。所有修改即时写回当前场景。');

  const toolbar = div('studio-toolbar');
  const zoomOut = button('−', 'btn', () => { scale = Math.max(0.5, scale - 0.1); applyScale(); });
  const zoomIn = button('+', 'btn', () => { scale = Math.min(2.5, scale + 0.1); applyScale(); });
  const scaleLabel = el('span', 'studio-scale-label', '100%');
  const refreshBtn = button('刷新预览', 'btn', () => { void reload(); });
  toolbar.append(zoomOut, zoomIn, scaleLabel, refreshBtn);

  const stage = div('schematic-studio-canvas');
  let scale = 1;
  const applyScale = () => {
    const svg = stage.querySelector('svg') as SVGSVGElement | null;
    if (svg) { svg.style.width = `${Math.round(scale * 100)}%`; svg.style.height = 'auto'; }
    scaleLabel.textContent = `${Math.round(scale * 100)}%`;
  };

  const panel = div('schematic-studio-panel');
  const nodeSelect = el('select', 'studio-input') as HTMLSelectElement;
  const nameInput = el('input', 'studio-input') as HTMLInputElement;
  const paramsInput = el('textarea', 'studio-input studio-textarea') as HTMLTextAreaElement;
  const rotationInput = el('input', 'studio-input') as HTMLInputElement;
  rotationInput.type = 'number';
  const mirrorSelect = el('select', 'studio-input') as HTMLSelectElement;
  for (const [value, text] of [['', '不镜像'], ['x', '左右镜像（X）'], ['y', '上下镜像（Y）'], ['xy', '双轴镜像（XY）']]) {
    const opt = document.createElement('option');
    opt.value = value;
    opt.textContent = text;
    mirrorSelect.appendChild(opt);
  }
  const applyNode = button('应用修改', 'btn primary');
  const status = el('p', 'studio-status', '');

  const fillNodes = () => {
    nodeSelect.replaceChildren();
    for (const node of state.scene?.nodes || []) {
      const opt = document.createElement('option');
      opt.value = node.id || '';
      opt.textContent = `${node.name || node.id || ''} · ${node.params?.element || node.kind || ''}`;
      nodeSelect.appendChild(opt);
    }
  };
  const fillFromNode = () => {
    const node = (state.scene?.nodes || []).find((item) => item.id === nodeSelect.value);
    if (!node) return;
    nameInput.value = node.name || '';
    paramsInput.value = JSON.stringify(node.params || {});
    rotationInput.value = String(Number(node.data?.rotation) || 0);
    mirrorSelect.value = String(node.data?.mirror || '');
  };
  nodeSelect.addEventListener('change', fillFromNode);
  applyNode.addEventListener('click', () => {
    const node = (state.scene?.nodes || []).find((item) => item.id === nodeSelect.value);
    if (!node) return;
    try {
      const parsed = JSON.parse(paramsInput.value || '{}') as Record<string, unknown>;
      const nextData = Object.assign({}, node.data || {}, {
        rotation: Number(rotationInput.value) || 0,
        mirror: mirrorSelect.value || '',
      });
      void (async () => {
        status.textContent = '正在应用…';
        try {
          const resp = (await jsonRequest(`/api/nodes/${encodeURIComponent(node.id || '')}`, 'PATCH', {
            name: nameInput.value,
            params: parsed,
            data: nextData,
          })) as { node?: typeof node; revision?: number } | null;
          if (!resp?.node) throw new Error('后端未返回修改后的节点');
          const index = state.scene?.nodes?.findIndex((item) => item.id === node.id) ?? -1;
          if (state.scene?.nodes && index >= 0) state.scene.nodes[index] = resp.node;
          if (state.scene) state.scene.revision = resp.revision ?? (state.scene.revision || 0) + 1;
          status.textContent = '已应用，预览已刷新';
          state.needsDraw = true;
          void reload();
        } catch (error) {
          status.textContent = `应用失败：${error instanceof Error ? error.message : String(error)}`;
        }
      })();
    } catch (error) {
      status.textContent = `参数 JSON 无效：${error instanceof Error ? error.message : String(error)}`;
    }
  });

  const textInput = el('input', 'studio-input') as HTMLInputElement;
  textInput.placeholder = '输入要添加的文字';
  const addText = button('添加文字', 'btn');
  addText.addEventListener('click', () => {
    const text = textInput.value.trim();
    if (!text || !state.scene) return;
    const list = sceneAnnotations();
    list.push({ id: `note-${Date.now()}`, text, x: 40, y: 40 + list.length * 26, size: 18 });
    state.scene.revision = (state.scene.revision || 0) + 1;
    textInput.value = '';
    status.textContent = '已添加文字标注';
    void reload();
  });

  panel.append(
    el('h4', null, '器件编辑'), nodeSelect, el('label', 'studio-label', '名称'), nameInput,
    el('label', 'studio-label', '参数 JSON'), paramsInput, el('label', 'studio-label', '旋转（度）'), rotationInput,
    el('label', 'studio-label', '引脚镜像'), mirrorSelect, applyNode,
    el('h4', null, '添加文字'), textInput, addText, status,
  );

  root.append(title, help, toolbar, div('schematic-studio-body'), panel);
  (root.children[3] as HTMLElement).append(stage);
  ui.modalCard.className = 'modal-card schematic-studio-modal';
  ui.modalCard.replaceChildren(root);
  ui.modal.classList.remove('hidden');

  async function reload(): Promise<void> {
    try {
      const svg = await options.preview();
      stage.innerHTML = svg;
      applyScale();
    } catch (error) {
      stage.textContent = `预览失败：${error instanceof Error ? error.message : String(error)}`;
    }
  }

  fillNodes();
  fillFromNode();
  void reload();
}
