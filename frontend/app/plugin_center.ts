// 应用内插件中心：扫描、识别、加载、卸载、启停、配置、依赖、权限、诊断与日志。
// 所有数据都来自真实的 /api/plugins/center 后端；本模块不伪造任何插件状态。
import { ENDPOINTS } from './endpoints.js';
import { jsonRequest } from './net.js';
import { toast } from './desktop.js';
import { ui } from './state.js';
import { button, div, el } from './ui.js';

type AnyRecord = Record<string, any>;
type TabDef = { id: string; label: string };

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

const TABS: TabDef[] = [
  { id: 'overview', label: '概览' },
  { id: 'manifest', label: 'Manifest' },
  { id: 'dependencies', label: '依赖' },
  { id: 'permissions', label: '权限' },
  { id: 'security', label: '安全' },
  { id: 'configuration', label: '配置' },
  { id: 'runtime', label: '运行状态' },
  { id: 'logs', label: '日志' },
  { id: 'diagnostics', label: '诊断' },
  { id: 'files', label: '文件' },
];

let scanData: AnyRecord | null = null;
let overviewData: AnyRecord | null = null;
let detailData: AnyRecord | null = null;
let selectedId = '';
let activeTab = 'overview';
let searchText = '';
let statusFilter = 'all';
let globalView = false;
let statsEl: HTMLElement | null = null;
let bannerEl: HTMLElement | null = null;
let listEl: HTMLElement | null = null;
let mainEl: HTMLElement | null = null;
let detailSeq = 0;

function statusLabel(status: unknown): string {
  const key = String(status || 'unknown');
  return STATUS_LABELS[key] || key || '未知';
}

function statusTone(status: unknown): string {
  const key = String(status || '');
  if (key === 'loaded' || key === 'ok' || key === 'ready' || key === 'current') return 'ok';
  if (key === 'disabled' || key === 'discovered' || key === 'warning' || key === 'deprecated') return 'warn';
  if (key === 'error' || key === 'invalid' || key === 'incompatible' || key === 'duplicate' || key === 'missing_manifest' || key === 'missing') return 'bad';
  return 'muted';
}

function statusBadge(status: unknown): HTMLElement {
  return el('span', 'pc-badge tone-' + statusTone(status), statusLabel(status));
}

function errorText(error: unknown): string {
  if (error instanceof Error && error.message) return error.message;
  return String(error);
}

function plugins(): AnyRecord[] {
  const items = scanData && Array.isArray(scanData.plugins) ? scanData.plugins : [];
  return items as AnyRecord[];
}

function pluginIdOf(item: AnyRecord): string {
  return String(item.plugin_id || (item.manifest && item.manifest.id) || '');
}

function pickDefaultPlugin(items: AnyRecord[]): string {
  const prefer = ['loaded', 'ready', 'discovered', 'disabled', 'error'];
  for (const status of prefer) {
    const found = items.find((item) => String(item.status || '') === status && pluginIdOf(item));
    if (found) return pluginIdOf(found);
  }
  const first = items.find((item) => pluginIdOf(item));
  return first ? pluginIdOf(first) : '';
}

function closePluginCenter(): void {
  detailSeq += 1;
  ui.modal.classList.add('hidden');
  ui.modal.classList.remove('plugin-center-modal');
  ui.modalCard.classList.remove('plugin-center-card');
  ui.modalCard.replaceChildren();
  ui.modal.onclick = null;
  statsEl = null;
  bannerEl = null;
  listEl = null;
  mainEl = null;
}

export async function openPluginCenter(): Promise<void> {
  selectedId = '';
  activeTab = 'overview';
  searchText = '';
  statusFilter = 'all';
  globalView = false;
  scanData = null;
  overviewData = null;
  detailData = null;
  ui.modal.classList.remove('hidden');
  ui.modal.classList.add('plugin-center-modal');
  ui.modalCard.classList.add('plugin-center-card');
  ui.modalCard.replaceChildren();
  ui.modal.onclick = (event: MouseEvent) => {
    if (event.target === ui.modal) closePluginCenter();
  };
  buildShell();
  try {
    await refreshAll(true);
  } catch (error) {
    showLoadError(error);
  }
}

function buildShell(): void {
  const shell = div('plugin-center');
  const header = div('pc-header');
  const titleBox = div('pc-title');
  titleBox.append(el('h2', null, '插件中心'));
  titleBox.append(div('pc-subtitle', '扫描、识别、加载、配置与诊断受信任的进程内 Python 插件'));
  const actions = div('pc-header-actions');
  actions.append(
    button('刷新', 'btn', () => { void refreshAll(); }),
    button('扫描', 'btn', () => { void globalAction(ENDPOINTS.pluginCenterScan, 'POST', { load: false }, '扫描完成'); }),
    button('扫描并加载', 'btn primary', () => { void globalAction(ENDPOINTS.pluginCenterScan, 'POST', { load: true }, '扫描并加载完成'); }),
    button('诊断', 'btn', () => { void showGlobalDiagnostics(); }),
    button('关闭', 'btn ghost', closePluginCenter),
  );
  header.append(titleBox, actions);
  statsEl = div('pc-stats');
  bannerEl = div('pc-banner-host');
  const body = div('pc-body');
  const sidebar = div('pc-sidebar');
  const search = el('input', 'pc-search');
  search.type = 'search';
  search.placeholder = '搜索插件名称或 id';
  search.addEventListener('input', () => {
    searchText = search.value.trim().toLowerCase();
    renderList();
  });
  const filter = el('select', 'pc-filter');
  const options: Array<[string, string]> = [
    ['all', '全部状态'],
    ['loaded', '已加载'],
    ['available', '可加载 / 已禁用'],
    ['issues', '异常'],
  ];
  for (const [value, label] of options) {
    const option = el('option', null, label);
    option.value = value;
    filter.append(option);
  }
  filter.addEventListener('change', () => {
    statusFilter = filter.value;
    renderList();
  });
  listEl = div('pc-list');
  sidebar.append(div('pc-sidebar-title', '插件'), search, filter, listEl);
  mainEl = div('pc-main');
  body.append(sidebar, mainEl);
  const footer = div('pc-footer', '插件是受信任的进程内 Python 代码，不是沙箱；权限与依赖信息用于展示和加载前校验。');
  shell.append(header, statsEl, bannerEl, body, footer);
  ui.modalCard.append(shell);
}

async function refreshAll(resetSelection = false): Promise<void> {
  if (resetSelection) selectedId = '';
  const [overview, scan] = await Promise.all([
    jsonRequest(ENDPOINTS.pluginCenter, 'GET'),
    jsonRequest(ENDPOINTS.pluginCenterScan, 'POST', { load: false }),
  ]);
  overviewData = overview || {};
  scanData = scan || {};
  const items = plugins();
  if (selectedId && !items.some((item) => pluginIdOf(item) === selectedId)) selectedId = '';
  if (!selectedId && !globalView) selectedId = pickDefaultPlugin(items);
  renderStats();
  renderBanner();
  renderList();
  if (globalView) return;
  if (selectedId) await loadDetail();
  else renderEmpty();
}

async function globalAction(path: string, method: string, body: unknown, okMessage: string): Promise<void> {
  try {
    const result = await jsonRequest(path, method, body);
    const failures = result && Array.isArray(result.failures) ? result.failures : [];
    if (failures.length) {
      toast(okMessage + '，但有 ' + failures.length + ' 个插件加载失败', 'warn', 7000);
    } else {
      toast(okMessage, 'success');
    }
    globalView = false;
    await refreshAll();
  } catch (error) {
    toast(errorText(error), 'error', 7000);
  }
}

function renderStats(): void {
  if (!statsEl) return;
  const items = plugins();
  const count = (predicate: (item: AnyRecord) => boolean): number => items.filter(predicate).length;
  const loaded = count((item) => String(item.status) === 'loaded');
  const available = count((item) => ['ready', 'discovered', 'disabled'].includes(String(item.status)));
  const issues = count((item) => ['error', 'invalid', 'incompatible', 'duplicate', 'missing_manifest'].includes(String(item.status)));
  const cards: Array<[string, string, string, string]> = [
    ['插件总数', String(items.length), '扫描根目录内的插件包', 'neutral'],
    ['已加载', String(loaded), '已注册到运行注册表', 'ok'],
    ['可加载 / 已禁用', String(available), '就绪或已关闭的插件', 'warn'],
    ['异常', String(issues), 'Manifest、兼容性或加载错误', issues ? 'bad' : 'neutral'],
  ];
  statsEl.replaceChildren(...cards.map(([label, value, hint, tone]) => {
    const card = div('pc-stat tone-' + tone);
    card.append(el('span', 'pc-stat-label', label), el('strong', 'pc-stat-value', value), el('span', 'pc-stat-hint', hint));
    return card;
  }));
}

function renderBanner(): void {
  if (!bannerEl) return;
  bannerEl.replaceChildren();
  const scanIssues = Array.isArray(scanData?.issues) ? scanData.issues : [];
  const dependencyIssues = Array.isArray(scanData?.dependency_issues) ? scanData.dependency_issues : [];
  const combined = [...scanIssues, ...dependencyIssues];
  const seen = new Set<string>();
  const unique = combined.filter((issue: AnyRecord) => {
    const key = String(issue.code || '') + '|' + String(issue.plugin_id || '') + '|' + String(issue.message || '');
    if (seen.has(key)) return false;
    seen.add(key);
    return true;
  });
  if (!unique.length) return;
  const alert = div('pc-alert bad');
  alert.append(el('strong', null, '扫描发现 ' + unique.length + ' 个问题'));
  const list = el('ul', 'pc-alert-list');
  for (const issue of unique.slice(0, 6)) {
    const prefix = issue.plugin_id ? String(issue.plugin_id) + ': ' : '';
    list.append(el('li', null, prefix + String(issue.message || issue.code || '未知问题')));
  }
  alert.append(list);
  if (unique.length > 6) alert.append(el('span', 'pc-hint', '另有 ' + (unique.length - 6) + ' 个问题，请查看诊断。'));
  alert.append(button('查看诊断', 'btn tiny', () => { void showGlobalDiagnostics(); }));
  bannerEl.append(alert);
}

function matchesFilter(item: AnyRecord): boolean {
  if (statusFilter === 'loaded' && String(item.status) !== 'loaded') return false;
  if (statusFilter === 'available' && !['ready', 'discovered', 'disabled'].includes(String(item.status))) return false;
  if (statusFilter === 'issues' && !['error', 'invalid', 'incompatible', 'duplicate', 'missing_manifest'].includes(String(item.status))) return false;
  if (!searchText) return true;
  const manifest = (item.manifest || {}) as AnyRecord;
  const haystack = [item.plugin_id, manifest.id, manifest.name, item.directory].map((value) => String(value || '').toLowerCase()).join(' ');
  return haystack.includes(searchText);
}

function renderList(): void {
  if (!listEl) return;
  listEl.replaceChildren();
  const filtered = plugins().filter(matchesFilter);
  if (!filtered.length) {
    listEl.append(div('pc-empty small', plugins().length ? '没有符合筛选条件的插件。' : '尚未发现插件。把插件包放到插件目录后点击「扫描」。'));
    return;
  }
  for (const item of filtered) {
    const id = pluginIdOf(item);
    const manifest = (item.manifest || {}) as AnyRecord;
    const row = el('button', 'pc-plugin-item');
    row.type = 'button';
    if (!globalView && id === selectedId) row.classList.add('active');
    const dot = el('span', 'pc-dot tone-' + statusTone(item.status));
    const copy = div('pc-plugin-copy');
    copy.append(el('strong', 'pc-plugin-name', String(manifest.name || id || item.directory || '未命名插件')));
    copy.append(el('span', 'pc-plugin-id', id || String(item.directory || '')));
    const meta = div('pc-plugin-meta');
    meta.append(statusBadge(item.status));
    if (manifest.version) meta.append(el('span', 'pc-plugin-version', 'v' + String(manifest.version)));
    row.append(dot, copy, meta);
    row.addEventListener('click', () => { void selectPlugin(id); });
    listEl.append(row);
  }
}

async function selectPlugin(pluginId: string): Promise<void> {
  if (!pluginId) return;
  globalView = false;
  selectedId = pluginId;
  activeTab = 'overview';
  renderList();
  await loadDetail();
}

async function loadDetail(): Promise<void> {
  if (!selectedId) return;
  const seq = ++detailSeq;
  try {
    const data = await jsonRequest(ENDPOINTS.pluginCenterPlugin(selectedId), 'GET');
    if (seq !== detailSeq) return;
    detailData = data || {};
    renderDetail();
  } catch (error) {
    if (seq !== detailSeq) return;
    detailData = null;
    renderDetailError(error);
  }
}

function renderEmpty(): void {
  if (!mainEl) return;
  mainEl.replaceChildren(div('pc-empty', '从左侧选择一个插件查看详情。'));
}

function renderDetailError(error: unknown): void {
  if (!mainEl) return;
  mainEl.replaceChildren(div('pc-empty bad', '读取插件详情失败：' + errorText(error)));
}

function renderDetail(): void {
  if (!mainEl || !detailData) return;
  const plugin = (detailData.plugin || {}) as AnyRecord;
  mainEl.replaceChildren();
  const head = div('pc-detail-head');
  const titleBox = div('pc-detail-title');
  const titleLine = div('pc-detail-title-line');
  titleLine.append(el('h3', null, String(plugin.name || plugin.id || selectedId)));
  titleLine.append(statusBadge(plugin.status));
  if (plugin.required) titleLine.append(el('span', 'pc-badge tone-warn', '必需插件'));
  titleBox.append(titleLine);
  const subtitle = String(plugin.id || selectedId) + (plugin.version ? ' · v' + String(plugin.version) : '');
  titleBox.append(el('div', 'pc-plugin-id', subtitle));
  const actionBar = div('pc-actions');
  const id = String(plugin.id || selectedId);
  const status = String(plugin.status || '');
  if (status === 'loaded') {
    actionBar.append(
      button('重载', 'btn tiny', () => { void perform(ENDPOINTS.pluginCenterReload(id), 'POST', undefined, '插件已重载'); }),
      button('禁用', 'btn tiny', () => { void perform(ENDPOINTS.pluginCenterEnable(id), 'POST', { enabled: false }, '插件已禁用'); }),
      button('卸载', 'btn tiny', () => { void perform(ENDPOINTS.pluginCenterUnload(id), 'POST', undefined, '插件已卸载'); }),
    );
  } else if (status === 'disabled') {
    actionBar.append(button('启用', 'btn tiny primary', () => { void perform(ENDPOINTS.pluginCenterEnable(id), 'POST', { enabled: true }, '插件已启用'); }));
  } else if (status === 'ready' || status === 'discovered') {
    actionBar.append(button('加载', 'btn tiny primary', () => { void perform(ENDPOINTS.pluginCenterLoad(id), 'POST', undefined, '插件已加载'); }));
  } else if (status === 'error') {
    actionBar.append(button('重载', 'btn tiny', () => { void perform(ENDPOINTS.pluginCenterReload(id), 'POST', undefined, '插件已重载'); }));
  }
  actionBar.append(button('刷新详情', 'btn tiny', () => { void loadDetail(); }));
  if (!plugin.required) actionBar.append(button('卸载删除', 'btn tiny danger', () => { void uninstallPlugin(); }));
  head.append(titleBox, actionBar);
  mainEl.append(head);

  const tabs = div('pc-tabs');
  for (const tab of TABS) {
    tabs.append(button(tab.label, 'pc-tab' + (activeTab === tab.id ? ' active' : ''), () => {
      activeTab = tab.id;
      renderDetail();
    }));
  }
  mainEl.append(tabs);
  mainEl.append(renderTab(activeTab));
}

async function perform(path: string, method: string, body: unknown, okMessage: string): Promise<void> {
  try {
    const result = await jsonRequest(path, method, body);
    if (result && Array.isArray(result.errors) && result.errors.length) {
      toast(String(result.errors[0]), 'error', 7000);
      return;
    }
    toast(okMessage, 'success');
    await refreshAll();
  } catch (error) {
    toast(errorText(error), 'error', 7000);
  }
}

async function uninstallPlugin(): Promise<void> {
  if (!detailData) return;
  const plugin = (detailData.plugin || {}) as AnyRecord;
  const dependencies = (detailData.dependencies || {}) as AnyRecord;
  const dependents = Array.isArray(dependencies.dependents) ? dependencies.dependents : [];
  const id = String(plugin.id || selectedId);
  if (plugin.required) {
    toast('必需插件不能卸载删除', 'error');
    return;
  }
  let cascade = false;
  if (dependents.length) {
    if (!window.confirm('插件 ' + id + ' 正被以下插件依赖：\n' + dependents.join(', ') + '\n\n确定级联卸载并删除该插件及其依赖者吗？')) return;
    cascade = true;
  } else if (!window.confirm('确定卸载并删除插件 ' + id + ' 吗？目录将被移动到插件根的 .trash 中。')) {
    return;
  }
  try {
    await jsonRequest(ENDPOINTS.pluginCenterUninstall(id, cascade), 'DELETE');
    toast('插件已卸载删除', 'success');
    selectedId = '';
    detailData = null;
    await refreshAll(true);
  } catch (error) {
    toast(errorText(error), 'error', 7000);
  }
}

function section(title: string, hint?: string): HTMLElement {
  const box = div('pc-section');
  const head = div('pc-section-head');
  head.append(el('h4', null, title));
  if (hint) head.append(el('span', 'pc-hint', hint));
  box.append(head);
  return box;
}

function keyValueGrid(rows: Array<[string, unknown]>): HTMLElement {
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

function table(headers: string[], rows: Array<Array<string | HTMLElement>>): HTMLElement {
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

function preBlock(value: unknown): HTMLElement {
  const pre = el('pre', 'pc-pre');
  pre.textContent = typeof value === 'string' ? value : JSON.stringify(value ?? {}, null, 2);
  return pre;
}

function chip(text: string): HTMLElement {
  return el('span', 'pc-chip', text);
}

function renderTab(tab: string): HTMLElement {
  if (!detailData) return div('pc-empty', '暂无详情');
  const pane = div('pc-pane');
  const plugin = (detailData.plugin || {}) as AnyRecord;
  if (tab === 'overview') {
    if (plugin.description) pane.append(div('pc-description', String(plugin.description)));
    pane.append(keyValueGrid([
      ['插件 ID', plugin.id || selectedId],
      ['名称', plugin.name],
      ['版本', plugin.version],
      ['插件 API', plugin.plugin_api],
      ['API 兼容', statusBadge(((plugin.api_compatibility || {}) as AnyRecord).status)],
      ['NetLab 范围', plugin.netlab],
      ['作者', plugin.author],
      ['状态', statusLabel(plugin.status)],
      ['必需插件', plugin.required ? '是' : '否'],
      ['路径', plugin.path],
      ['加载时间', plugin.loaded_at],
    ]));
    if (plugin.error) {
      const error = div('pc-alert bad');
      error.append(el('strong', null, '加载错误'), el('p', null, String(plugin.error)));
      pane.append(error);
    }
    const capabilities = Array.isArray(plugin.capabilities) ? plugin.capabilities : [];
    const capSection = section('能力声明');
    const chips = div('pc-chips');
    if (capabilities.length) capabilities.forEach((item: unknown) => chips.append(chip(String(item))));
    else chips.append(el('span', 'pc-hint', '未声明能力'));
    capSection.append(chips);
    pane.append(capSection);
    return pane;
  }
  if (tab === 'manifest') {
    const box = section('Manifest 原文', '来自插件目录的 plugin.json');
    box.append(preBlock(detailData.manifest || {}));
    pane.append(box);
    return pane;
  }
  if (tab === 'dependencies') {
    const deps = (detailData.dependencies || {}) as AnyRecord;
    const declared = Object.entries(deps.declared || {});
    const items = Array.isArray(deps.items) ? deps.items : [];
    const dependents = Array.isArray(deps.dependents) ? deps.dependents : [];
    const graph = div('pc-graph');
    const left = div('pc-graph-col');
    left.append(el('div', 'pc-graph-title', '依赖 → 当前插件'));
    if (declared.length) {
      for (const [depId, range] of declared) {
        const node = div('pc-graph-node');
        node.append(el('strong', null, depId), el('small', null, String(range || '任意版本')));
        left.append(node);
      }
    } else left.append(div('pc-graph-empty', '无声明依赖'));
    const center = div('pc-graph-node center');
    center.append(el('strong', null, String(plugin.id || selectedId)), el('small', null, '当前插件'));
    const right = div('pc-graph-col');
    right.append(el('div', 'pc-graph-title', '被依赖 ← 当前插件'));
    if (dependents.length) {
      for (const dependent of dependents) {
        const node = div('pc-graph-node');
        const depId = typeof dependent === 'string' ? dependent : String((dependent as AnyRecord).plugin_id || (dependent as AnyRecord).id || dependent);
        node.append(el('strong', null, depId));
        right.append(node);
      }
    } else right.append(div('pc-graph-empty', '无插件依赖它'));
    graph.append(left, center, right);
    pane.append(graph);
    const issues = Array.isArray(deps.issues) ? deps.issues : [];
    if (issues.length) {
      const alert = div('pc-alert bad');
      alert.append(el('strong', null, '依赖问题'));
      const list = el('ul', 'pc-alert-list');
      for (const issue of issues) list.append(el('li', null, String(issue.message || issue.code || '依赖问题')));
      alert.append(list);
      pane.append(alert);
    }
    const tableBox = section('依赖明细');
    tableBox.append(table(['依赖', '版本范围', '状态', '说明'], items.map((item: AnyRecord) => [
      String(item.plugin_id || item.id || ''),
      String(item.range || item.version_range || ''),
      statusLabel(item.status),
      String(item.message || ''),
    ])));
    pane.append(tableBox);
    return pane;
  }
  if (tab === 'permissions') {
    const permissions = (detailData.permissions || {}) as AnyRecord;
    const items = Array.isArray(permissions.items) ? permissions.items : [];
    const warnings = Array.isArray(permissions.warnings) ? permissions.warnings : [];
    const note = div('pc-alert warn');
    note.append(el('strong', null, '权限边界（manifest 闸门 + 运行时审计）'), el('p', null, String(permissions.note || '加载前拒绝未授权/未登记权限；运行时审计守卫拦截未授权的文件/网络/子进程/ctypes 调用。')));
    pane.append(note);
    const box = section('权限清单', permissions.summary ? '共 ' + String(permissions.summary.total) + ' 项，已授予 ' + String(permissions.summary.granted) + ' 项' : '');
    box.append(table(['权限', '风险', '是否授予', '说明'], items.map((item: AnyRecord) => [
      String(item.name || ''), String(item.risk || ''), item.granted ? '是' : '否', String(item.description || ''),
    ])));
    pane.append(box);
    if (warnings.length) {
      const warningBox = section('警告');
      const list = el('ul', 'pc-list-plain');
      warnings.forEach((warning: unknown) => list.append(el('li', null, String(warning))));
      warningBox.append(list);
      pane.append(warningBox);
    }
    return pane;
  }
  if (tab === 'security') {
    const security = (detailData.security || {}) as AnyRecord;
    const platform = (detailData.platform_security || {}) as AnyRecord;
    const caps = ((security.capabilities || platform.capabilities || {}) as AnyRecord);
    const reasons = Array.isArray(security.reasons) ? security.reasons : [];
    const verdict = div(security.allowed ? 'pc-alert warn' : 'pc-alert bad');
    verdict.append(
      el('strong', null, security.allowed ? '安全策略允许加载' : '安全策略拒绝加载'),
      el('p', null, security.mode ? '当前安全模式：' + String(security.mode) : '尚未评估安全模式（插件可能未加载）'),
    );
    pane.append(verdict);
    const box = section('信任与隔离能力', '安全模式与平台能力来自后端真实评估');
    box.append(keyValueGrid([
      ['信任级别', security.trust || '未声明'],
      ['安全模式', security.mode || '未评估'],
      ['文件系统隔离', caps.filesystem_isolation ? '是' : '否（运行时审计守卫）'],
      ['网络隔离', caps.network_isolation ? '是' : '否（运行时审计守卫）'],
      ['子进程隔离', caps.process_isolation ? '是' : '否（运行时审计守卫）'],
      ['资源限制', caps.resource_limits ? '是' : '否'],
      ['平台', platform.platform || '—'],
    ]));
    pane.append(box);
    if (reasons.length) {
      const reasonBox = section('策略说明');
      const list = el('ul', 'pc-list-plain');
      reasons.forEach((reason: unknown) => list.append(el('li', null, String(reason))));
      reasonBox.append(list);
      pane.append(reasonBox);
    }
    return pane;
  }
  if (tab === 'configuration') {
    pane.append(renderConfiguration());
    return pane;
  }
  if (tab === 'runtime') {
    const runtime = (detailData.runtime || {}) as AnyRecord;
    pane.append(keyValueGrid([
      ['状态', statusLabel(runtime.status)],
      ['加载时间', runtime.loaded_at],
      ['必需插件', runtime.required ? '是' : '否'],
      ['扫描后已过期', runtime.stale ? '是' : '否'],
    ]));
    const registered = (runtime.registered || {}) as AnyRecord;
    const rows = Object.entries(registered).map(([kind, value]) => [kind, typeof value === 'string' ? value : JSON.stringify(value)]);
    const box = section('注册表', '插件加载时写入的全局注册项');
    box.append(table(['类型', '注册内容'], rows));
    pane.append(box);
    return pane;
  }
  if (tab === 'logs') {
    const logs = Array.isArray(detailData.logs) ? detailData.logs : [];
    const box = section('插件日志', '捕获 netlab.plugin.* 命名空间，最多保留 500 条');
    box.append(table(['时间', '级别', 'Logger', '消息'], logs.map((item: AnyRecord) => [
      String(item.time || ''), String(item.level || ''), String(item.logger || ''), String(item.message || ''),
    ])));
    box.append(button('刷新日志', 'btn tiny', () => { void loadDetail(); }));
    pane.append(box);
    return pane;
  }
  if (tab === 'diagnostics') {
    pane.append(renderDiagnosticReport((detailData.diagnostics || {}) as AnyRecord));
    return pane;
  }
  if (tab === 'files') {
    const files = Array.isArray(detailData.files) ? detailData.files : [];
    const box = section('插件文件', String(files.length) + ' 个文件（最多显示 500 个）');
    box.append(table(['相对路径', '大小'], files.map((item: AnyRecord) => [String(item.path || ''), formatBytes(Number(item.bytes || 0))])));
    pane.append(box);
    return pane;
  }
  return pane;
}

function renderConfiguration(): HTMLElement {
  const config = (detailData?.configuration || {}) as AnyRecord;
  const schema = (config.schema || {}) as AnyRecord;
  const properties = (schema.properties || {}) as AnyRecord;
  const values = { ...(config.defaults || {}), ...(config.values || {}) } as AnyRecord;
  const box = section('插件配置', config.path ? String(config.path) : 'data_root/<plugin_id>/config.json');
  const errors = Array.isArray(config.errors) ? config.errors : [];
  if (errors.length) {
    const alert = div('pc-alert bad');
    alert.append(el('strong', null, '现有配置文件有问题'));
    const list = el('ul', 'pc-alert-list');
    errors.forEach((error: unknown) => list.append(el('li', null, String(error))));
    alert.append(list);
    box.append(alert);
  }
  const keys = Object.keys(properties);
  if (!keys.length) {
    box.append(div('pc-empty small', '该插件未声明配置 Schema。插件可以在 manifest 中通过 configuration 或 config_schema 声明。'));
    return box;
  }
  const form = el('form', 'pc-form');
  const getters: Array<() => unknown> = [];
  const required = Array.isArray(schema.required) ? schema.required.map(String) : [];
  for (const key of keys) {
    const spec = (properties[key] || {}) as AnyRecord;
    const type = String(spec.type || 'string');
    const field = div('pc-field');
    field.append(el('label', 'pc-field-label', key + (required.includes(key) ? ' *' : '')));
    if (spec.description) field.append(el('span', 'pc-field-hint', String(spec.description)));
    if (Array.isArray(spec.enum)) {
      const select = el('select', 'pc-input');
      for (const optionValue of spec.enum) {
        const option = el('option', null, String(optionValue));
        option.value = String(optionValue);
        select.append(option);
      }
      select.value = String(values[key] ?? spec.default ?? spec.enum[0] ?? '');
      field.append(select);
      getters.push(() => select.value);
    } else if (type === 'boolean') {
      const input = el('input', 'pc-checkbox');
      input.type = 'checkbox';
      input.checked = Boolean(values[key] ?? spec.default ?? false);
      field.append(input);
      getters.push(() => input.checked);
    } else if (type === 'number' || type === 'integer') {
      const input = el('input', 'pc-input');
      input.type = 'number';
      if (type === 'integer') input.step = '1';
      const current = values[key] ?? spec.default;
      input.value = current === undefined || current === null ? '' : String(current);
      field.append(input);
      getters.push(() => {
        const raw = input.value.trim();
        if (!raw) return undefined;
        const number = Number(raw);
        return type === 'integer' ? Math.trunc(number) : number;
      });
    } else if (type === 'object' || type === 'array') {
      const textarea = el('textarea', 'pc-input pc-textarea');
      textarea.rows = 5;
      const current = values[key] ?? spec.default ?? (type === 'array' ? [] : {});
      textarea.value = JSON.stringify(current, null, 2);
      field.append(textarea);
      getters.push(() => {
        try { return JSON.parse(textarea.value); } catch { throw new Error('配置项 ' + key + ' 不是合法 JSON'); }
      });
    } else {
      const input = el('input', 'pc-input');
      input.type = 'text';
      input.value = String(values[key] ?? spec.default ?? '');
      field.append(input);
      getters.push(() => input.value);
    }
    form.append(field);
  }
  const save = button('保存配置', 'btn primary', () => {
    void (async () => {
      const payload: AnyRecord = {};
      try {
        for (let index = 0; index < keys.length; index += 1) payload[keys[index]] = getters[index]();
      } catch (error) {
        toast(errorText(error), 'error', 7000);
        return;
      }
      try {
        const pluginId = String(detailData?.plugin?.id || selectedId);
        const result = await jsonRequest(ENDPOINTS.pluginCenterConfig(pluginId), 'PUT', { values: payload });
        if (result && Array.isArray(result.errors) && result.errors.length) {
          toast(String(result.errors[0]), 'error', 7000);
          return;
        }
        toast('配置已保存', 'success');
        await loadDetail();
      } catch (error) {
        toast(errorText(error), 'error', 7000);
      }
    })();
  });
  const actions = div('pc-form-actions');
  actions.append(save);
  form.append(actions);
  box.append(form);
  return box;
}

function renderDiagnosticReport(report: AnyRecord): HTMLElement {
  const wrap = div('pc-diagnostic');
  const env = (report.environment || {}) as AnyRecord;
  const checks = Array.isArray(report.checks) ? report.checks : [];
  const summary = (report.summary || {}) as AnyRecord;
  wrap.append(keyValueGrid([
    ['生成时间', report.generated_at],
    ['NetLab', env.netlab],
    ['Python', env.python],
    ['平台', env.platform],
    ['插件目录', env.plugin_root],
    ['数据目录', env.data_root],
    ['日志命名空间', env.log_name],
  ]));
  if (Object.keys(summary).length) wrap.append(el('div', 'pc-hint', '检查汇总：' + JSON.stringify(summary)));
  const box = section('检查项');
  box.append(table(['检查', '状态', '消息'], checks.map((check: AnyRecord) => [
    String(check.id || check.code || ''), statusBadge(check.status), String(check.message || ''),
  ])));
  wrap.append(box);
  return wrap;
}

function formatBytes(bytes: number): string {
  if (!Number.isFinite(bytes) || bytes < 0) return '—';
  if (bytes < 1024) return bytes + ' B';
  if (bytes < 1024 * 1024) return (bytes / 1024).toFixed(1) + ' KB';
  return (bytes / (1024 * 1024)).toFixed(1) + ' MB';
}

async function showGlobalDiagnostics(): Promise<void> {
  if (!mainEl) return;
  globalView = true;
  selectedId = '';
  renderList();
  mainEl.replaceChildren(div('pc-empty small', '正在生成诊断报告…'));
  try {
    const report = await jsonRequest(ENDPOINTS.pluginCenterDiagnostics, 'GET');
    const head = div('pc-detail-head');
    const title = div('pc-detail-title');
    title.append(el('h3', null, '插件中心诊断'));
    title.append(el('div', 'pc-plugin-id', '检查运行环境、插件目录、Manifest、入口文件、错误记录与锁文件'));
    const actions = div('pc-actions');
    actions.append(
      button('刷新', 'btn tiny', () => { void showGlobalDiagnostics(); }),
      button('返回插件', 'btn tiny primary', () => {
        globalView = false;
        const first = pickDefaultPlugin(plugins());
        if (first) { void selectPlugin(first); }
        else { renderEmpty(); }
      }),
    );
    head.append(title, actions);
    mainEl.replaceChildren(head, renderDiagnosticReport(report || {}));
  } catch (error) {
    mainEl.replaceChildren(div('pc-empty bad', '诊断失败：' + errorText(error)));
  }
}

function showLoadError(error: unknown): void {
  if (!mainEl) return;
  mainEl.replaceChildren(div('pc-empty bad', '无法连接插件中心：' + errorText(error)));
}
