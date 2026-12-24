// 统一导出窗口：左侧实时 SVG 预览、右侧参数。
// 只负责表单状态与呈现；预览与最终导出由 orchestrator 注入，两者共用同一份 choice 与 URL 构造。
import { el, div, button } from './ui.js';
import { state, ui } from './state.js';
import { closeModal } from './dialogs_build.js';
import { jsonRequest } from './net.js';
import {
  EXPORT_MARGIN,
  EXPORT_SCALE,
  clampMargin,
  clampScale,
  defaultExportChoice,
  resolvedExportStyle,
  type ExportChoice,
  type ExportContext,
  type ExportDestination,
  type ExportFormat,
  type ExportMode,
  type ExportRoute,
  type ExportStyle,
} from './export_request.js';

export type {
  ExportChoice,
  ExportContext,
  ExportDestination,
  ExportFormat,
  ExportMode,
  ExportRoute,
  ExportStyle,
} from './export_request.js';

export interface ExportDialogOptions {
  /** 工程当前符号风格，用于「跟随工程」解析与预览说明。 */
  projectStyle: 'gb' | 'classic';
  /** 工程名（标题输入框默认值）。 */
  projectName?: string;
  /** 当前网络名（副标题输入框默认值）。 */
  networkName?: string;
  /** 入口预设的渲染模式；不传按原理图。 */
  initialMode?: ExportMode;
  /** 桌面壳是否提供原生保存对话框。 */
  desktopAvailable: boolean;
  /** 实时预览：按当前选择返回 SVG 文本；失败只在预览区提示，不阻塞导出。 */
  preview?: (choice: ExportChoice) => Promise<string>;
  /** 打开独立的原理图绘制编辑器（实时修改 + 添加文字）。 */
  openEditor?: () => void;
  /** 统一导出执行器；抛错即表示失败，窗口会保留并显示原因。 */
  run: (choice: ExportChoice) => Promise<void>;
}

interface SelectField {
  select: HTMLSelectElement;
  row: HTMLElement;
}

interface InputField<T extends HTMLElement> {
  input: T;
  row: HTMLElement;
}

const PREVIEW_DEBOUNCE_MS = 180;
const EXPORT_MODAL_CLASS = 'export-modal';

/** 场景数据指纹：改过节点/连线或撤销重做后，即使 choice 没变预览也要重算。 */
function scenePreviewKey(): string {
  const scene = state.scene;
  if (!scene) return '';
  // 大多数场景有递增 revision：直接当缓存键，避免每次轮询全量 JSON.stringify。
  if (scene.revision !== undefined && scene.revision !== null) return String(scene.revision);
  // 无 revision 的旧快照才回退到轻量指纹（不序列化整棵场景）。
  let hash = 2166136261;
  const mix = (value: unknown): void => {
    const text = String(value ?? '');
    for (let i = 0; i < text.length; i++) {
      hash ^= text.charCodeAt(i);
      hash = Math.imul(hash, 16777619);
    }
  };
  for (const node of scene.nodes ?? []) { mix(node.id); mix(node.x); mix(node.y); }
  for (const edge of scene.edges ?? []) { mix(edge.id); mix(edge.source); mix(edge.target); }
  return `${scene.nodes?.length ?? 0}:${scene.edges?.length ?? 0}:${(hash >>> 0).toString(36)}`;
}

function selectField(label: string, values: Array<[string, string]>, current: string): SelectField {
  const select = el('select', 'export-select') as HTMLSelectElement;
  for (const [value, text] of values) {
    const option = el('option', null, text) as HTMLOptionElement;
    option.value = value;
    select.appendChild(option);
  }
  select.value = current;
  const row = div('export-row');
  row.append(el('span', 'export-row-label', label), select);
  return { select, row };
}

function numberField(label: string, value: number, range: { min: number; max: number; step: number }): InputField<HTMLInputElement> {
  const input = el('input', 'export-number') as HTMLInputElement;
  input.type = 'number';
  input.min = String(range.min);
  input.max = String(range.max);
  input.step = String(range.step);
  input.value = String(value);
  const row = div('export-row');
  row.append(el('span', 'export-row-label', label), input);
  return { input, row };
}

function textField(label: string, value: string, placeholder: string): InputField<HTMLInputElement> {
  const input = el('input', 'export-text') as HTMLInputElement;
  input.type = 'text';
  input.value = value;
  input.placeholder = placeholder;
  input.maxLength = 80;
  const row = div('export-row');
  row.append(el('span', 'export-row-label', label), input);
  return { input, row };
}

function checkField(label: string, checked: boolean, text: string): InputField<HTMLInputElement> {
  const input = el('input', 'export-check') as HTMLInputElement;
  input.type = 'checkbox';
  input.checked = checked;
  const wrap = el('label', 'export-check-label');
  wrap.append(input, el('span', null, text));
  const row = div('export-row');
  row.append(el('span', 'export-row-label', label), wrap);
  return { input, row };
}

function styleText(style: ExportStyle, projectStyle: 'gb' | 'classic'): string {
  if (style === 'follow-project') return `跟随工程（当前 ${projectStyle === 'classic' ? '经典' : 'GB'}）`;
  return style === 'classic' ? '经典' : 'GB';
}

function modeText(mode: ExportMode): string {
  return mode === 'schematic' ? '原理图' : '场景数据';
}

function destinationText(destination: ExportDestination): string {
  return destination === 'desktop-save-dialog' ? '桌面保存对话框' : '浏览器下载';
}

function routeText(route: ExportRoute): string {
  return route === 'free' ? '直连' : '正交绕障';
}

function summaryText(choice: ExportChoice, context: ExportContext): string {
  const resolved = resolvedExportStyle(choice.style, context);
  const styleLabel = resolved === 'classic' ? '经典' : 'GB';
  const parts = [
    'SchemDraw',
    choice.style === 'follow-project' ? `跟随工程→${styleLabel}` : styleLabel,
    modeText(choice.mode),
    choice.format.toUpperCase(),
    destinationText(choice.destination),
  ];
  if (choice.mode === 'schematic') {
    parts.push(routeText(choice.route));
    parts.push(choice.includeValues ? '显示参数值' : '隐藏参数值');
    parts.push(`留白 ${clampMargin(choice.margin)}`);
    parts.push(`${clampScale(choice.scale)}×`);
  }
  return parts.join(' · ');
}

export function openExportDialog(options: ExportDialogOptions): Promise<void> {
  return new Promise((resolve) => {
    closeModal();
    let settled = false;
    let busy = false;
    let previewTimer: ReturnType<typeof setTimeout> | null = null;
    let sceneWatch: ReturnType<typeof setInterval> | null = null;
    let sceneWatchKey = '';
    let previewSeq = 0;
    let lastPreviewKey = '';

    const context: ExportContext = {
      projectStyle: options.projectStyle === 'gb' ? 'gb' : 'classic',
      projectName: options.projectName || '',
      networkName: options.networkName || '',
    };
    const initial = defaultExportChoice(
      context,
      options.initialMode === 'scene-data' ? 'scene-data' : 'schematic',
      options.desktopAvailable,
    );

    const finish = () => {
      if (settled) return;
      settled = true;
      if (previewTimer !== null) {
        clearTimeout(previewTimer);
        previewTimer = null;
      }
      if (sceneWatch !== null) {
        clearInterval(sceneWatch);
        sceneWatch = null;
      }
      previewSeq += 1;
      document.removeEventListener('keydown', onKey, true);
      ui.modalCard.classList.remove(EXPORT_MODAL_CLASS);
      ui.modal.classList.add('hidden');
      ui.modalCard.replaceChildren();
      resolve();
    };
    const cancel = () => finish();
    const onKey = (event: KeyboardEvent) => {
      if (event.key === 'Escape') {
        event.preventDefault();
        cancel();
      }
    };

    const heading = el('h3', null, '导出');
    const help = el('p', 'help', '左侧是实时预览，右侧参数改动后会自动重算；预览与最终导出使用同一接口、同一组参数。渲染器、样式、渲染模式、格式与目标彼此独立。');

    const previewPane = div('export-preview-pane');
    const preview = div('export-preview');
    preview.dataset.role = 'preview';
    const previewCanvas = div('export-preview-canvas');
    previewCanvas.dataset.role = 'preview-canvas';
    const previewSummary = div('export-preview-summary');
    previewSummary.dataset.role = 'preview-summary';
    preview.append(previewCanvas, previewSummary);
    previewPane.append(preview);

    // 预览内快速编辑：选器件 → 改名称/参数 → 应用，预览由场景指纹自动重算。
    const quickEdit = document.createElement('details');
    quickEdit.className = 'export-quick-edit';
    quickEdit.dataset.role = 'quick-edit';
    quickEdit.append(el('summary', null, '快速修改电路数据（应用后预览自动刷新）'));
    const quickBody = div('export-quick-body');
    const quickSelect = document.createElement('select');
    quickSelect.className = 'export-select';
    quickSelect.dataset.role = 'quick-node';
    const quickName = document.createElement('input');
    quickName.className = 'export-text';
    quickName.dataset.role = 'quick-name';
    const quickParams = document.createElement('textarea');
    quickParams.className = 'export-quick-params';
    quickParams.dataset.role = 'quick-params';
    quickParams.rows = 3;
    quickParams.spellcheck = false;
    const quickApply = button('应用修改', 'btn');
    quickApply.dataset.role = 'quick-apply';
    const quickStatus = el('span', 'export-quick-status', '');
    quickStatus.dataset.role = 'quick-status';
    const quickRow = (label: string, control: HTMLElement): HTMLDivElement => {
      const row = div('export-row');
      row.append(el('span', 'export-row-label', label), control);
      return row;
    };
    quickBody.append(
      quickRow('器件', quickSelect),
      quickRow('名称', quickName),
      quickRow('参数 JSON', quickParams),
      quickRow('', quickApply),
      quickStatus,
    );
    quickEdit.append(quickBody);
    previewPane.append(quickEdit);

    const form = div('export-form');
    form.dataset.role = 'form';

    const renderer = selectField('渲染器', [['schemdraw', 'SchemDraw']], 'schemdraw');
    renderer.select.dataset.role = 'renderer';
    renderer.select.disabled = true;
    const style = selectField('样式', [
      ['follow-project', '跟随工程'],
      ['gb', 'GB'],
      ['classic', '经典'],
    ], initial.style);
    style.select.dataset.role = 'style';
    const mode = selectField('渲染模式', [
      ['schematic', '原理图'],
      ['scene-data', '场景数据'],
    ], initial.mode);
    mode.select.dataset.role = 'mode';
    const format = selectField('格式', [['svg', 'SVG']], initial.format);
    format.select.dataset.role = 'format';
    const destination = selectField('目标', options.desktopAvailable
      ? [['desktop-save-dialog', '桌面保存对话框'], ['browser-download', '浏览器下载']]
      : [['browser-download', '浏览器下载']], initial.destination);
    destination.select.dataset.role = 'destination';
    destination.select.disabled = !options.desktopAvailable;
    const route = selectField('导线走线', [
      ['orthogonal', '正交绕障'],
      ['free', '直连'],
    ], initial.route);
    route.select.dataset.role = 'route';
    const values = checkField('参数值', initial.includeValues, '显示元件参数值');
    values.input.dataset.role = 'values';
    const margin = numberField('图纸留白', initial.margin, EXPORT_MARGIN);
    margin.input.dataset.role = 'margin';
    const scale = numberField('缩放', initial.scale, EXPORT_SCALE);
    scale.input.dataset.role = 'scale';
    const title = textField('标题', initial.title, '工程名');
    title.input.dataset.role = 'title';
    const subtitle = textField('副标题', initial.subtitle, '网络名');
    subtitle.input.dataset.role = 'subtitle';

    form.append(
      renderer.row, style.row, mode.row, format.row, destination.row,
      route.row, values.row, margin.row, scale.row, title.row, subtitle.row,
    );

    const layout = div('export-layout');
    layout.append(previewPane, form);
    const errorBox = div('export-error hidden');
    const actions = div('modal-actions');
    const cancelBtn = button('取消', 'btn', cancel);
    const exportBtn = button('导出', 'btn primary');
    actions.append(cancelBtn, exportBtn);
    const openEditor = options.openEditor;
    if (openEditor) actions.prepend(button('打开绘制编辑器', 'btn', openEditor));

    const readNumber = (input: HTMLInputElement, fallback: number): number => {
      const raw = input.value.trim();
      if (!raw) return fallback;
      return Number(raw);
    };

    const readChoice = (): ExportChoice => ({
      renderer: 'schemdraw',
      style: style.select.value as ExportStyle,
      mode: mode.select.value as ExportMode,
      format: format.select.value as ExportFormat,
      destination: destination.select.value as ExportDestination,
      route: route.select.value as ExportRoute,
      includeValues: values.input.checked,
      margin: clampMargin(readNumber(margin.input, EXPORT_MARGIN.initial)),
      scale: clampScale(readNumber(scale.input, EXPORT_SCALE.initial)),
      title: title.input.value,
      subtitle: subtitle.input.value,
    });

    const quickNodes = () => (state.scene?.nodes || []).filter((node) => node.kind === 'device');
    const quickFill = () => {
      const nodes = quickNodes();
      const current = nodes.find((node) => node.id === quickSelect.value) || nodes[0];
      if (!current) return;
      quickSelect.value = current.id;
      quickName.value = current.name || '';
      quickParams.value = JSON.stringify(current.params || {});
      quickStatus.textContent = '';
    };
    for (const node of quickNodes()) {
      const option = document.createElement('option');
      option.value = node.id;
      option.textContent = `${node.name || node.id} · ${node.params?.element || node.kind}`;
      quickSelect.append(option);
    }
    quickSelect.addEventListener('change', quickFill);
    quickApply.addEventListener('click', () => {
      void (async () => {
        const node = (state.scene?.nodes || []).find((item) => item.id === quickSelect.value);
        if (!node) return;
        let params: unknown;
        try {
          params = JSON.parse(quickParams.value);
        } catch {
          quickStatus.textContent = '参数 JSON 格式错误';
          return;
        }
        if (!params || typeof params !== 'object' || Array.isArray(params)) {
          quickStatus.textContent = '参数必须是 JSON 对象';
          return;
        }
        quickStatus.textContent = '正在应用…';
        try {
          const resp = (await jsonRequest(`/api/nodes/${encodeURIComponent(node.id)}`, 'PATCH', {
            name: quickName.value,
            params,
          })) as { node?: typeof node; revision?: number } | null;
          if (!resp?.node) throw new Error('后端未返回修改后的节点');
          const index = state.scene?.nodes?.findIndex((item) => item.id === node.id) ?? -1;
          if (state.scene?.nodes && index >= 0) state.scene.nodes[index] = resp.node;
          if (state.scene) state.scene.revision = resp.revision ?? (state.scene.revision ?? 0) + 1;
          quickStatus.textContent = '已应用，预览已刷新';
          state.needsDraw = true;
        } catch (error) {
          quickStatus.textContent = `应用失败：${error instanceof Error ? error.message : String(error)}`;
        }
      })();
    });
    quickFill();
    quickEdit.hidden = quickNodes().length === 0;

    const syncFormat = () => {
      const wanted: Array<[string, string]> = mode.select.value === 'schematic'
        ? [['svg', 'SVG']]
        : [['json', 'JSON']];
      format.select.replaceChildren();
      for (const [value, text] of wanted) {
        const option = el('option', null, text) as HTMLOptionElement;
        option.value = value;
        format.select.appendChild(option);
      }
      format.select.value = wanted[0][0];
    };

    const schematicOnlyControls: Array<HTMLInputElement | HTMLSelectElement> = [
      style.select, route.select, values.input, margin.input, scale.input, title.input, subtitle.input,
    ];

    const renderPlaceholder = (text: string, state: string) => {
      previewCanvas.dataset.state = state;
      previewCanvas.replaceChildren(el('div', 'export-preview-placeholder', text));
    };

    const runPreview = async (choiceForPreview: ExportChoice) => {
      if (!options.preview) return;
      const seq = ++previewSeq;
      const key = JSON.stringify(choiceForPreview) + '|' + scenePreviewKey();
      if (key === lastPreviewKey && previewCanvas.dataset.state === 'ready') return;
      previewCanvas.dataset.state = 'loading';
      if (!previewCanvas.querySelector('svg')) renderPlaceholder('正在生成预览…', 'loading');
      try {
        const svg = await options.preview(choiceForPreview);
        if (seq !== previewSeq || settled) return;
        if (typeof svg !== 'string' || !/<svg[\s>]/i.test(svg)) throw new Error('后端未返回 SVG 预览');
        previewCanvas.innerHTML = svg;
        previewCanvas.dataset.state = 'ready';
        lastPreviewKey = key;
      } catch (error) {
        if (seq !== previewSeq || settled) return;
        const message = error instanceof Error ? error.message : String(error);
        lastPreviewKey = '';
        renderPlaceholder(`预览生成失败：${message}`, 'error');
      }
    };

    const schedulePreview = (immediate = false) => {
      const current = readChoice();
      if (current.mode !== 'schematic' || !options.preview) {
        previewSeq += 1;
        if (previewTimer !== null) {
          clearTimeout(previewTimer);
          previewTimer = null;
        }
        lastPreviewKey = '';
        renderPlaceholder(
          current.mode === 'schematic'
            ? '当前入口未提供实时预览。'
            : '场景数据：导出当前场景的 JSON 快照，不生成原理图预览。',
          'placeholder',
        );
        return;
      }
      if (previewTimer !== null) clearTimeout(previewTimer);
      // 参数一变就作废旧的在途响应（不等 debounce 结束），否则旧图会盖在新摘要下面。
      previewSeq += 1;
      previewTimer = setTimeout(() => {
        previewTimer = null;
        void runPreview(readChoice());
      }, immediate ? 0 : PREVIEW_DEBOUNCE_MS);
    };

    const refresh = (immediate = false) => {
      const current = readChoice();
      previewSummary.textContent = summaryText(current, context);
      const schematic = current.mode === 'schematic';
      for (const control of schematicOnlyControls) control.disabled = !schematic;
      schedulePreview(immediate);
    };

    style.select.addEventListener('change', () => refresh());
    mode.select.addEventListener('change', () => {
      syncFormat();
      refresh(true);
    });
    format.select.addEventListener('change', () => refresh());
    destination.select.addEventListener('change', () => refresh());
    route.select.addEventListener('change', () => refresh());
    values.input.addEventListener('change', () => refresh());
    for (const input of [margin.input, scale.input, title.input, subtitle.input]) {
      input.addEventListener('input', () => refresh());
    }
    margin.input.addEventListener('change', () => {
      margin.input.value = String(clampMargin(readNumber(margin.input, EXPORT_MARGIN.initial)));
      refresh();
    });
    scale.input.addEventListener('change', () => {
      scale.input.value = String(clampScale(readNumber(scale.input, EXPORT_SCALE.initial)));
      refresh();
    });

    const submit = async () => {
      if (busy) return;
      busy = true;
      exportBtn.disabled = true;
      exportBtn.textContent = '导出中…';
      errorBox.classList.add('hidden');
      errorBox.textContent = '';
      try {
        await options.run(readChoice());
        if (!settled) finish();
      } catch (error) {
        if (settled) return;
        const message = error instanceof Error ? error.message : String(error);
        errorBox.textContent = `导出失败：${message}`;
        errorBox.classList.remove('hidden');
        exportBtn.disabled = false;
        exportBtn.textContent = '导出';
        busy = false;
      }
    };
    exportBtn.addEventListener('click', () => {
      void submit();
    });

    syncFormat();
    ui.modalCard.classList.add(EXPORT_MODAL_CLASS);
    ui.modalCard.append(heading, help, layout, errorBox, actions);
    ui.modal.classList.remove('hidden');
    refresh(true);
    sceneWatchKey = scenePreviewKey();
    sceneWatch = setInterval(() => {
      if (settled) return;
      const key = scenePreviewKey();
      if (key === sceneWatchKey) return;
      sceneWatchKey = key;
      schedulePreview();
    }, 300);
    document.addEventListener('keydown', onKey, true);
  });
}
