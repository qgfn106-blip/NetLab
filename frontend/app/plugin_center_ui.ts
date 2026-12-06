// 插件中心通用 UI 片段：状态徽章、小节标题、键值表与代码块。
import { div, el } from './ui.js';

const STATUS_LABELS: Record<string, string> = {
  loaded: '已加载',
  disabled: '已禁用',
  discovered: '已发现',
  ready: '可加载',
  error: '错误',
  invalid: 'Manifest 无效',
  incompatible: '不兼容',
  duplicate: '重复 id',
  missing_manifest: '缺少 Manifest',
  missing: '缺失',
  warning: '警告',
  ok: '正常',
  current: '正式',
  deprecated: '已弃用',
  unsupported: '不支持',
};

export function statusLabel(status: unknown): string {
  const key = String(status || 'unknown');
  return STATUS_LABELS[key] || key || '未知';
}

export function statusTone(status: unknown): string {
  const key = String(status || '');
  if (key === 'loaded' || key === 'ok' || key === 'ready' || key === 'current') return 'ok';
  if (key === 'disabled' || key === 'discovered' || key === 'warning' || key === 'deprecated') return 'warn';
  if (key === 'error' || key === 'invalid' || key === 'incompatible' || key === 'duplicate' || key === 'missing_manifest' || key === 'missing') return 'bad';
  return 'muted';
}

export function statusBadge(status: unknown): HTMLElement {
  return el('span', 'pc-badge tone-' + statusTone(status), statusLabel(status));
}

export function section(title: string, hint?: string): HTMLElement {
  const box = div('pc-section');
  const head = div('pc-section-head');
  head.append(el('h4', null, title));
  if (hint) head.append(el('span', 'pc-hint', hint));
  box.append(head);
  return box;
}

export function keyValueGrid(rows: Array<[string, unknown]>): HTMLElement {
  const grid = div('pc-kv');
  for (const [key, value] of rows) {
    grid.append(el('span', 'pc-kv-key', key));
    const cell = el('span', 'pc-kv-value');
    if (value instanceof HTMLElement) cell.append(value);
    else cell.textContent = value === undefined || value === null || value === '' ? '—' : String(value);
    grid.append(cell);
  }
  return grid;
}

export function table(headers: string[], rows: Array<Array<string | HTMLElement>>): HTMLElement {
  const tableEl = el('table', 'pc-table');
  const thead = el('thead');
  const headRow = el('tr');
  for (const header of headers) headRow.append(el('th', null, header));
  thead.append(headRow);
  const tbody = el('tbody');
  if (!rows.length) {
    const row = el('tr');
    const cell = el('td', 'pc-table-empty', '暂无数据');
    cell.colSpan = headers.length;
    row.append(cell);
    tbody.append(row);
  }
  for (const rowItems of rows) {
    const row = el('tr');
    for (const item of rowItems) {
      const cell = el('td');
      if (item instanceof HTMLElement) cell.append(item);
      else cell.textContent = String(item ?? '');
      row.append(cell);
    }
    tbody.append(row);
  }
  tableEl.append(thead, tbody);
  return tableEl;
}

export function preBlock(value: unknown): HTMLElement {
  const pre = el('pre', 'pc-pre');
  pre.textContent = typeof value === 'string' ? value : JSON.stringify(value ?? {}, null, 2);
  return pre;
}

export function chip(text: string): HTMLElement {
  return el('span', 'pc-chip', text);
}
