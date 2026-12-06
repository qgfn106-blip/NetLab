import { ENDPOINTS } from "./endpoints.js";
import { jsonRequest } from "./net.js";
import { toast } from "./desktop.js";
import { ui } from "./state.js";
import { button, div, el } from "./ui.js";
const STATUS_LABELS = {
  loaded: "\u5DF2\u52A0\u8F7D",
  disabled: "\u5DF2\u7981\u7528",
  discovered: "\u5DF2\u53D1\u73B0",
  ready: "\u53EF\u52A0\u8F7D",
  error: "\u9519\u8BEF",
  invalid: "Manifest \u65E0\u6548",
  incompatible: "\u4E0D\u517C\u5BB9",
  duplicate: "\u91CD\u590D id",
  missing_manifest: "\u7F3A\u5C11 Manifest",
  missing: "\u7F3A\u5931",
  warning: "\u8B66\u544A",
  ok: "\u6B63\u5E38",
  current: "\u6B63\u5F0F",
  deprecated: "\u5DF2\u5F03\u7528",
  unsupported: "\u4E0D\u652F\u6301"
};
const TABS = [
  { id: "overview", label: "\u6982\u89C8" },
  { id: "manifest", label: "Manifest" },
  { id: "dependencies", label: "\u4F9D\u8D56" },
  { id: "permissions", label: "\u6743\u9650" },
  { id: "security", label: "\u5B89\u5168" },
  { id: "configuration", label: "\u914D\u7F6E" },
  { id: "runtime", label: "\u8FD0\u884C\u72B6\u6001" },
  { id: "logs", label: "\u65E5\u5FD7" },
  { id: "diagnostics", label: "\u8BCA\u65AD" },
  { id: "files", label: "\u6587\u4EF6" }
];
let scanData = null;
let overviewData = null;
let detailData = null;
let selectedId = "";
let activeTab = "overview";
let searchText = "";
let statusFilter = "all";
let globalView = false;
let statsEl = null;
let bannerEl = null;
let listEl = null;
let mainEl = null;
let detailSeq = 0;
function statusLabel(status) {
  const key = String(status || "unknown");
  return STATUS_LABELS[key] || key || "\u672A\u77E5";
}
function statusTone(status) {
  const key = String(status || "");
  if (key === "loaded" || key === "ok" || key === "ready" || key === "current") return "ok";
  if (key === "disabled" || key === "discovered" || key === "warning" || key === "deprecated") return "warn";
  if (key === "error" || key === "invalid" || key === "incompatible" || key === "duplicate" || key === "missing_manifest" || key === "missing") return "bad";
  return "muted";
}
function statusBadge(status) {
  return el("span", "pc-badge tone-" + statusTone(status), statusLabel(status));
}
function errorText(error) {
  if (error instanceof Error && error.message) return error.message;
  return String(error);
}
function plugins() {
  const items = scanData && Array.isArray(scanData.plugins) ? scanData.plugins : [];
  return items;
}
function pluginIdOf(item) {
  return String(item.plugin_id || item.manifest && item.manifest.id || "");
}
function pickDefaultPlugin(items) {
  const prefer = ["loaded", "ready", "discovered", "disabled", "error"];
  for (const status of prefer) {
    const found = items.find((item) => String(item.status || "") === status && pluginIdOf(item));
    if (found) return pluginIdOf(found);
  }
  const first = items.find((item) => pluginIdOf(item));
  return first ? pluginIdOf(first) : "";
}
function closePluginCenter() {
  detailSeq += 1;
  ui.modal.classList.add("hidden");
  ui.modal.classList.remove("plugin-center-modal");
  ui.modalCard.classList.remove("plugin-center-card");
  ui.modalCard.replaceChildren();
  ui.modal.onclick = null;
  statsEl = null;
  bannerEl = null;
  listEl = null;
  mainEl = null;
}
async function openPluginCenter() {
  selectedId = "";
  activeTab = "overview";
  searchText = "";
  statusFilter = "all";
  globalView = false;
  scanData = null;
  overviewData = null;
  detailData = null;
  ui.modal.classList.remove("hidden");
  ui.modal.classList.add("plugin-center-modal");
  ui.modalCard.classList.add("plugin-center-card");
  ui.modalCard.replaceChildren();
  ui.modal.onclick = (event) => {
    if (event.target === ui.modal) closePluginCenter();
  };
  buildShell();
  try {
    await refreshAll(true);
  } catch (error) {
    showLoadError(error);
  }
}
function buildShell() {
  const shell = div("plugin-center");
  const header = div("pc-header");
  const titleBox = div("pc-title");
  titleBox.append(el("h2", null, "\u63D2\u4EF6\u4E2D\u5FC3"));
  titleBox.append(div("pc-subtitle", "\u626B\u63CF\u3001\u8BC6\u522B\u3001\u52A0\u8F7D\u3001\u914D\u7F6E\u4E0E\u8BCA\u65AD\u53D7\u4FE1\u4EFB\u7684\u8FDB\u7A0B\u5185 Python \u63D2\u4EF6"));
  const actions = div("pc-header-actions");
  actions.append(
    button("\u5237\u65B0", "btn", () => {
      void refreshAll();
    }),
    button("\u626B\u63CF", "btn", () => {
      void globalAction(ENDPOINTS.pluginCenterScan, "POST", { load: false }, "\u626B\u63CF\u5B8C\u6210");
    }),
    button("\u626B\u63CF\u5E76\u52A0\u8F7D", "btn primary", () => {
      void globalAction(ENDPOINTS.pluginCenterScan, "POST", { load: true }, "\u626B\u63CF\u5E76\u52A0\u8F7D\u5B8C\u6210");
    }),
    button("\u8BCA\u65AD", "btn", () => {
      void showGlobalDiagnostics();
    }),
    button("\u5173\u95ED", "btn ghost", closePluginCenter)
  );
  header.append(titleBox, actions);
  statsEl = div("pc-stats");
  bannerEl = div("pc-banner-host");
  const body = div("pc-body");
  const sidebar = div("pc-sidebar");
  const search = el("input", "pc-search");
  search.type = "search";
  search.placeholder = "\u641C\u7D22\u63D2\u4EF6\u540D\u79F0\u6216 id";
  search.addEventListener("input", () => {
    searchText = search.value.trim().toLowerCase();
    renderList();
  });
  const filter = el("select", "pc-filter");
  const options = [
    ["all", "\u5168\u90E8\u72B6\u6001"],
    ["loaded", "\u5DF2\u52A0\u8F7D"],
    ["available", "\u53EF\u52A0\u8F7D / \u5DF2\u7981\u7528"],
    ["issues", "\u5F02\u5E38"]
  ];
  for (const [value, label] of options) {
    const option = el("option", null, label);
    option.value = value;
    filter.append(option);
  }
  filter.addEventListener("change", () => {
    statusFilter = filter.value;
    renderList();
  });
  listEl = div("pc-list");
  sidebar.append(div("pc-sidebar-title", "\u63D2\u4EF6"), search, filter, listEl);
  mainEl = div("pc-main");
  body.append(sidebar, mainEl);
  const footer = div("pc-footer", "\u63D2\u4EF6\u662F\u53D7\u4FE1\u4EFB\u7684\u8FDB\u7A0B\u5185 Python \u4EE3\u7801\uFF0C\u4E0D\u662F\u6C99\u7BB1\uFF1B\u6743\u9650\u4E0E\u4F9D\u8D56\u4FE1\u606F\u7528\u4E8E\u5C55\u793A\u548C\u52A0\u8F7D\u524D\u6821\u9A8C\u3002");
  shell.append(header, statsEl, bannerEl, body, footer);
  ui.modalCard.append(shell);
}
async function refreshAll(resetSelection = false) {
  if (resetSelection) selectedId = "";
  const [overview, scan] = await Promise.all([
    jsonRequest(ENDPOINTS.pluginCenter, "GET"),
    jsonRequest(ENDPOINTS.pluginCenterScan, "POST", { load: false })
  ]);
  overviewData = overview || {};
  scanData = scan || {};
  const items = plugins();
  if (selectedId && !items.some((item) => pluginIdOf(item) === selectedId)) selectedId = "";
  if (!selectedId && !globalView) selectedId = pickDefaultPlugin(items);
  renderStats();
  renderBanner();
  renderList();
  if (globalView) return;
  if (selectedId) await loadDetail();
  else renderEmpty();
}
async function globalAction(path, method, body, okMessage) {
  try {
    const result = await jsonRequest(path, method, body);
    const failures = result && Array.isArray(result.failures) ? result.failures : [];
    if (failures.length) {
      toast(okMessage + "\uFF0C\u4F46\u6709 " + failures.length + " \u4E2A\u63D2\u4EF6\u52A0\u8F7D\u5931\u8D25", "warn", 7e3);
    } else {
      toast(okMessage, "success");
    }
    globalView = false;
    await refreshAll();
  } catch (error) {
    toast(errorText(error), "error", 7e3);
  }
}
function renderStats() {
  if (!statsEl) return;
  const items = plugins();
  const count = (predicate) => items.filter(predicate).length;
  const loaded = count((item) => String(item.status) === "loaded");
  const available = count((item) => ["ready", "discovered", "disabled"].includes(String(item.status)));
  const issues = count((item) => ["error", "invalid", "incompatible", "duplicate", "missing_manifest"].includes(String(item.status)));
  const cards = [
    ["\u63D2\u4EF6\u603B\u6570", String(items.length), "\u626B\u63CF\u6839\u76EE\u5F55\u5185\u7684\u63D2\u4EF6\u5305", "neutral"],
    ["\u5DF2\u52A0\u8F7D", String(loaded), "\u5DF2\u6CE8\u518C\u5230\u8FD0\u884C\u6CE8\u518C\u8868", "ok"],
    ["\u53EF\u52A0\u8F7D / \u5DF2\u7981\u7528", String(available), "\u5C31\u7EEA\u6216\u5DF2\u5173\u95ED\u7684\u63D2\u4EF6", "warn"],
    ["\u5F02\u5E38", String(issues), "Manifest\u3001\u517C\u5BB9\u6027\u6216\u52A0\u8F7D\u9519\u8BEF", issues ? "bad" : "neutral"]
  ];
  statsEl.replaceChildren(...cards.map(([label, value, hint, tone]) => {
    const card = div("pc-stat tone-" + tone);
    card.append(el("span", "pc-stat-label", label), el("strong", "pc-stat-value", value), el("span", "pc-stat-hint", hint));
    return card;
  }));
}
function renderBanner() {
  if (!bannerEl) return;
  bannerEl.replaceChildren();
  const scanIssues = Array.isArray(scanData?.issues) ? scanData.issues : [];
  const dependencyIssues = Array.isArray(scanData?.dependency_issues) ? scanData.dependency_issues : [];
  const combined = [...scanIssues, ...dependencyIssues];
  const seen = /* @__PURE__ */ new Set();
  const unique = combined.filter((issue) => {
    const key = String(issue.code || "") + "|" + String(issue.plugin_id || "") + "|" + String(issue.message || "");
    if (seen.has(key)) return false;
    seen.add(key);
    return true;
  });
  if (!unique.length) return;
  const alert = div("pc-alert bad");
  alert.append(el("strong", null, "\u626B\u63CF\u53D1\u73B0 " + unique.length + " \u4E2A\u95EE\u9898"));
  const list = el("ul", "pc-alert-list");
  for (const issue of unique.slice(0, 6)) {
    const prefix = issue.plugin_id ? String(issue.plugin_id) + ": " : "";
    list.append(el("li", null, prefix + String(issue.message || issue.code || "\u672A\u77E5\u95EE\u9898")));
  }
  alert.append(list);
  if (unique.length > 6) alert.append(el("span", "pc-hint", "\u53E6\u6709 " + (unique.length - 6) + " \u4E2A\u95EE\u9898\uFF0C\u8BF7\u67E5\u770B\u8BCA\u65AD\u3002"));
  alert.append(button("\u67E5\u770B\u8BCA\u65AD", "btn tiny", () => {
    void showGlobalDiagnostics();
  }));
  bannerEl.append(alert);
}
function matchesFilter(item) {
  if (statusFilter === "loaded" && String(item.status) !== "loaded") return false;
  if (statusFilter === "available" && !["ready", "discovered", "disabled"].includes(String(item.status))) return false;
  if (statusFilter === "issues" && !["error", "invalid", "incompatible", "duplicate", "missing_manifest"].includes(String(item.status))) return false;
  if (!searchText) return true;
  const manifest = item.manifest || {};
  const haystack = [item.plugin_id, manifest.id, manifest.name, item.directory].map((value) => String(value || "").toLowerCase()).join(" ");
  return haystack.includes(searchText);
}
function renderList() {
  if (!listEl) return;
  listEl.replaceChildren();
  const filtered = plugins().filter(matchesFilter);
  if (!filtered.length) {
    listEl.append(div("pc-empty small", plugins().length ? "\u6CA1\u6709\u7B26\u5408\u7B5B\u9009\u6761\u4EF6\u7684\u63D2\u4EF6\u3002" : "\u5C1A\u672A\u53D1\u73B0\u63D2\u4EF6\u3002\u628A\u63D2\u4EF6\u5305\u653E\u5230\u63D2\u4EF6\u76EE\u5F55\u540E\u70B9\u51FB\u300C\u626B\u63CF\u300D\u3002"));
    return;
  }
  for (const item of filtered) {
    const id = pluginIdOf(item);
    const manifest = item.manifest || {};
    const row = el("button", "pc-plugin-item");
    row.type = "button";
    if (!globalView && id === selectedId) row.classList.add("active");
    const dot = el("span", "pc-dot tone-" + statusTone(item.status));
    const copy = div("pc-plugin-copy");
    copy.append(el("strong", "pc-plugin-name", String(manifest.name || id || item.directory || "\u672A\u547D\u540D\u63D2\u4EF6")));
    copy.append(el("span", "pc-plugin-id", id || String(item.directory || "")));
    const meta = div("pc-plugin-meta");
    meta.append(statusBadge(item.status));
    if (manifest.version) meta.append(el("span", "pc-plugin-version", "v" + String(manifest.version)));
    row.append(dot, copy, meta);
    row.addEventListener("click", () => {
      void selectPlugin(id);
    });
    listEl.append(row);
  }
}
async function selectPlugin(pluginId) {
  if (!pluginId) return;
  globalView = false;
  selectedId = pluginId;
  activeTab = "overview";
  renderList();
  await loadDetail();
}
async function loadDetail() {
  if (!selectedId) return;
  const seq = ++detailSeq;
  try {
    const data = await jsonRequest(ENDPOINTS.pluginCenterPlugin(selectedId), "GET");
    if (seq !== detailSeq) return;
    detailData = data || {};
    renderDetail();
  } catch (error) {
    if (seq !== detailSeq) return;
    detailData = null;
    renderDetailError(error);
  }
}
function renderEmpty() {
  if (!mainEl) return;
  mainEl.replaceChildren(div("pc-empty", "\u4ECE\u5DE6\u4FA7\u9009\u62E9\u4E00\u4E2A\u63D2\u4EF6\u67E5\u770B\u8BE6\u60C5\u3002"));
}
function renderDetailError(error) {
  if (!mainEl) return;
  mainEl.replaceChildren(div("pc-empty bad", "\u8BFB\u53D6\u63D2\u4EF6\u8BE6\u60C5\u5931\u8D25\uFF1A" + errorText(error)));
}
function renderDetail() {
  if (!mainEl || !detailData) return;
  const plugin = detailData.plugin || {};
  mainEl.replaceChildren();
  const head = div("pc-detail-head");
  const titleBox = div("pc-detail-title");
  const titleLine = div("pc-detail-title-line");
  titleLine.append(el("h3", null, String(plugin.name || plugin.id || selectedId)));
  titleLine.append(statusBadge(plugin.status));
  if (plugin.required) titleLine.append(el("span", "pc-badge tone-warn", "\u5FC5\u9700\u63D2\u4EF6"));
  titleBox.append(titleLine);
  const subtitle = String(plugin.id || selectedId) + (plugin.version ? " \xB7 v" + String(plugin.version) : "");
  titleBox.append(el("div", "pc-plugin-id", subtitle));
  const actionBar = div("pc-actions");
  const id = String(plugin.id || selectedId);
  const status = String(plugin.status || "");
  if (status === "loaded") {
    actionBar.append(
      button("\u91CD\u8F7D", "btn tiny", () => {
        void perform(ENDPOINTS.pluginCenterReload(id), "POST", void 0, "\u63D2\u4EF6\u5DF2\u91CD\u8F7D");
      }),
      button("\u7981\u7528", "btn tiny", () => {
        void perform(ENDPOINTS.pluginCenterEnable(id), "POST", { enabled: false }, "\u63D2\u4EF6\u5DF2\u7981\u7528");
      }),
      button("\u5378\u8F7D", "btn tiny", () => {
        void perform(ENDPOINTS.pluginCenterUnload(id), "POST", void 0, "\u63D2\u4EF6\u5DF2\u5378\u8F7D");
      })
    );
  } else if (status === "disabled") {
    actionBar.append(button("\u542F\u7528", "btn tiny primary", () => {
      void perform(ENDPOINTS.pluginCenterEnable(id), "POST", { enabled: true }, "\u63D2\u4EF6\u5DF2\u542F\u7528");
    }));
  } else if (status === "ready" || status === "discovered") {
    actionBar.append(button("\u52A0\u8F7D", "btn tiny primary", () => {
      void perform(ENDPOINTS.pluginCenterLoad(id), "POST", void 0, "\u63D2\u4EF6\u5DF2\u52A0\u8F7D");
    }));
  } else if (status === "error") {
    actionBar.append(button("\u91CD\u8F7D", "btn tiny", () => {
      void perform(ENDPOINTS.pluginCenterReload(id), "POST", void 0, "\u63D2\u4EF6\u5DF2\u91CD\u8F7D");
    }));
  }
  actionBar.append(button("\u5237\u65B0\u8BE6\u60C5", "btn tiny", () => {
    void loadDetail();
  }));
  if (!plugin.required) actionBar.append(button("\u5378\u8F7D\u5220\u9664", "btn tiny danger", () => {
    void uninstallPlugin();
  }));
  head.append(titleBox, actionBar);
  mainEl.append(head);
  const tabs = div("pc-tabs");
  for (const tab of TABS) {
    tabs.append(button(tab.label, "pc-tab" + (activeTab === tab.id ? " active" : ""), () => {
      activeTab = tab.id;
      renderDetail();
    }));
  }
  mainEl.append(tabs);
  mainEl.append(renderTab(activeTab));
}
async function perform(path, method, body, okMessage) {
  try {
    const result = await jsonRequest(path, method, body);
    if (result && Array.isArray(result.errors) && result.errors.length) {
      toast(String(result.errors[0]), "error", 7e3);
      return;
    }
    toast(okMessage, "success");
    await refreshAll();
  } catch (error) {
    toast(errorText(error), "error", 7e3);
  }
}
async function uninstallPlugin() {
  if (!detailData) return;
  const plugin = detailData.plugin || {};
  const dependencies = detailData.dependencies || {};
  const dependents = Array.isArray(dependencies.dependents) ? dependencies.dependents : [];
  const id = String(plugin.id || selectedId);
  if (plugin.required) {
    toast("\u5FC5\u9700\u63D2\u4EF6\u4E0D\u80FD\u5378\u8F7D\u5220\u9664", "error");
    return;
  }
  let cascade = false;
  if (dependents.length) {
    if (!window.confirm("\u63D2\u4EF6 " + id + " \u6B63\u88AB\u4EE5\u4E0B\u63D2\u4EF6\u4F9D\u8D56\uFF1A\n" + dependents.join(", ") + "\n\n\u786E\u5B9A\u7EA7\u8054\u5378\u8F7D\u5E76\u5220\u9664\u8BE5\u63D2\u4EF6\u53CA\u5176\u4F9D\u8D56\u8005\u5417\uFF1F")) return;
    cascade = true;
  } else if (!window.confirm("\u786E\u5B9A\u5378\u8F7D\u5E76\u5220\u9664\u63D2\u4EF6 " + id + " \u5417\uFF1F\u76EE\u5F55\u5C06\u88AB\u79FB\u52A8\u5230\u63D2\u4EF6\u6839\u7684 .trash \u4E2D\u3002")) {
    return;
  }
  try {
    await jsonRequest(ENDPOINTS.pluginCenterUninstall(id, cascade), "DELETE");
    toast("\u63D2\u4EF6\u5DF2\u5378\u8F7D\u5220\u9664", "success");
    selectedId = "";
    detailData = null;
    await refreshAll(true);
  } catch (error) {
    toast(errorText(error), "error", 7e3);
  }
}
function section(title, hint) {
  const box = div("pc-section");
  const head = div("pc-section-head");
  head.append(el("h4", null, title));
  if (hint) head.append(el("span", "pc-hint", hint));
  box.append(head);
  return box;
}
function keyValueGrid(rows) {
  const grid = div("pc-kv");
  for (const [key, value] of rows) {
    grid.append(el("span", "pc-kv-key", key));
    const cell = el("span", "pc-kv-value");
    if (value instanceof HTMLElement) cell.append(value);
    else cell.textContent = value === void 0 || value === null || value === "" ? "\u2014" : String(value);
    grid.append(cell);
  }
  return grid;
}
function table(headers, rows) {
  const tableEl = el("table", "pc-table");
  const thead = el("thead");
  const headRow = el("tr");
  for (const header of headers) headRow.append(el("th", null, header));
  thead.append(headRow);
  const tbody = el("tbody");
  if (!rows.length) {
    const row = el("tr");
    const cell = el("td", "pc-table-empty", "\u6682\u65E0\u6570\u636E");
    cell.colSpan = headers.length;
    row.append(cell);
    tbody.append(row);
  }
  for (const rowItems of rows) {
    const row = el("tr");
    for (const item of rowItems) {
      const cell = el("td");
      if (item instanceof HTMLElement) cell.append(item);
      else cell.textContent = String(item ?? "");
      row.append(cell);
    }
    tbody.append(row);
  }
  tableEl.append(thead, tbody);
  return tableEl;
}
function preBlock(value) {
  const pre = el("pre", "pc-pre");
  pre.textContent = typeof value === "string" ? value : JSON.stringify(value ?? {}, null, 2);
  return pre;
}
function chip(text) {
  return el("span", "pc-chip", text);
}
function renderTab(tab) {
  if (!detailData) return div("pc-empty", "\u6682\u65E0\u8BE6\u60C5");
  const pane = div("pc-pane");
  const plugin = detailData.plugin || {};
  if (tab === "overview") {
    if (plugin.description) pane.append(div("pc-description", String(plugin.description)));
    pane.append(keyValueGrid([
      ["\u63D2\u4EF6 ID", plugin.id || selectedId],
      ["\u540D\u79F0", plugin.name],
      ["\u7248\u672C", plugin.version],
      ["\u63D2\u4EF6 API", plugin.plugin_api],
      ["API \u517C\u5BB9", statusBadge((plugin.api_compatibility || {}).status)],
      ["NetLab \u8303\u56F4", plugin.netlab],
      ["\u4F5C\u8005", plugin.author],
      ["\u72B6\u6001", statusLabel(plugin.status)],
      ["\u5FC5\u9700\u63D2\u4EF6", plugin.required ? "\u662F" : "\u5426"],
      ["\u8DEF\u5F84", plugin.path],
      ["\u52A0\u8F7D\u65F6\u95F4", plugin.loaded_at]
    ]));
    if (plugin.error) {
      const error = div("pc-alert bad");
      error.append(el("strong", null, "\u52A0\u8F7D\u9519\u8BEF"), el("p", null, String(plugin.error)));
      pane.append(error);
    }
    const capabilities = Array.isArray(plugin.capabilities) ? plugin.capabilities : [];
    const capSection = section("\u80FD\u529B\u58F0\u660E");
    const chips = div("pc-chips");
    if (capabilities.length) capabilities.forEach((item) => chips.append(chip(String(item))));
    else chips.append(el("span", "pc-hint", "\u672A\u58F0\u660E\u80FD\u529B"));
    capSection.append(chips);
    pane.append(capSection);
    return pane;
  }
  if (tab === "manifest") {
    const box = section("Manifest \u539F\u6587", "\u6765\u81EA\u63D2\u4EF6\u76EE\u5F55\u7684 plugin.json");
    box.append(preBlock(detailData.manifest || {}));
    pane.append(box);
    return pane;
  }
  if (tab === "dependencies") {
    const deps = detailData.dependencies || {};
    const declared = Object.entries(deps.declared || {});
    const items = Array.isArray(deps.items) ? deps.items : [];
    const dependents = Array.isArray(deps.dependents) ? deps.dependents : [];
    const graph = div("pc-graph");
    const left = div("pc-graph-col");
    left.append(el("div", "pc-graph-title", "\u4F9D\u8D56 \u2192 \u5F53\u524D\u63D2\u4EF6"));
    if (declared.length) {
      for (const [depId, range] of declared) {
        const node = div("pc-graph-node");
        node.append(el("strong", null, depId), el("small", null, String(range || "\u4EFB\u610F\u7248\u672C")));
        left.append(node);
      }
    } else left.append(div("pc-graph-empty", "\u65E0\u58F0\u660E\u4F9D\u8D56"));
    const center = div("pc-graph-node center");
    center.append(el("strong", null, String(plugin.id || selectedId)), el("small", null, "\u5F53\u524D\u63D2\u4EF6"));
    const right = div("pc-graph-col");
    right.append(el("div", "pc-graph-title", "\u88AB\u4F9D\u8D56 \u2190 \u5F53\u524D\u63D2\u4EF6"));
    if (dependents.length) {
      for (const dependent of dependents) {
        const node = div("pc-graph-node");
        const depId = typeof dependent === "string" ? dependent : String(dependent.plugin_id || dependent.id || dependent);
        node.append(el("strong", null, depId));
        right.append(node);
      }
    } else right.append(div("pc-graph-empty", "\u65E0\u63D2\u4EF6\u4F9D\u8D56\u5B83"));
    graph.append(left, center, right);
    pane.append(graph);
    const issues = Array.isArray(deps.issues) ? deps.issues : [];
    if (issues.length) {
      const alert = div("pc-alert bad");
      alert.append(el("strong", null, "\u4F9D\u8D56\u95EE\u9898"));
      const list = el("ul", "pc-alert-list");
      for (const issue of issues) list.append(el("li", null, String(issue.message || issue.code || "\u4F9D\u8D56\u95EE\u9898")));
      alert.append(list);
      pane.append(alert);
    }
    const tableBox = section("\u4F9D\u8D56\u660E\u7EC6");
    tableBox.append(table(["\u4F9D\u8D56", "\u7248\u672C\u8303\u56F4", "\u72B6\u6001", "\u8BF4\u660E"], items.map((item) => [
      String(item.plugin_id || item.id || ""),
      String(item.range || item.version_range || ""),
      statusLabel(item.status),
      String(item.message || "")
    ])));
    pane.append(tableBox);
    return pane;
  }
  if (tab === "permissions") {
    const permissions = detailData.permissions || {};
    const items = Array.isArray(permissions.items) ? permissions.items : [];
    const warnings = Array.isArray(permissions.warnings) ? permissions.warnings : [];
    const note = div("pc-alert warn");
    note.append(el("strong", null, "\u6743\u9650\u8FB9\u754C\uFF08manifest \u95F8\u95E8 + \u8FD0\u884C\u65F6\u5BA1\u8BA1\uFF09"), el("p", null, String(permissions.note || "\u52A0\u8F7D\u524D\u62D2\u7EDD\u672A\u6388\u6743/\u672A\u767B\u8BB0\u6743\u9650\uFF1B\u8FD0\u884C\u65F6\u5BA1\u8BA1\u5B88\u536B\u62E6\u622A\u672A\u6388\u6743\u7684\u6587\u4EF6/\u7F51\u7EDC/\u5B50\u8FDB\u7A0B/ctypes \u8C03\u7528\u3002")));
    pane.append(note);
    const box = section("\u6743\u9650\u6E05\u5355", permissions.summary ? "\u5171 " + String(permissions.summary.total) + " \u9879\uFF0C\u5DF2\u6388\u4E88 " + String(permissions.summary.granted) + " \u9879" : "");
    box.append(table(["\u6743\u9650", "\u98CE\u9669", "\u662F\u5426\u6388\u4E88", "\u8BF4\u660E"], items.map((item) => [
      String(item.name || ""),
      String(item.risk || ""),
      item.granted ? "\u662F" : "\u5426",
      String(item.description || "")
    ])));
    pane.append(box);
    if (warnings.length) {
      const warningBox = section("\u8B66\u544A");
      const list = el("ul", "pc-list-plain");
      warnings.forEach((warning) => list.append(el("li", null, String(warning))));
      warningBox.append(list);
      pane.append(warningBox);
    }
    return pane;
  }
  if (tab === "security") {
    const security = detailData.security || {};
    const platform = detailData.platform_security || {};
    const caps = security.capabilities || platform.capabilities || {};
    const reasons = Array.isArray(security.reasons) ? security.reasons : [];
    const verdict = div(security.allowed ? "pc-alert warn" : "pc-alert bad");
    verdict.append(
      el("strong", null, security.allowed ? "\u5B89\u5168\u7B56\u7565\u5141\u8BB8\u52A0\u8F7D" : "\u5B89\u5168\u7B56\u7565\u62D2\u7EDD\u52A0\u8F7D"),
      el("p", null, security.mode ? "\u5F53\u524D\u5B89\u5168\u6A21\u5F0F\uFF1A" + String(security.mode) : "\u5C1A\u672A\u8BC4\u4F30\u5B89\u5168\u6A21\u5F0F\uFF08\u63D2\u4EF6\u53EF\u80FD\u672A\u52A0\u8F7D\uFF09")
    );
    pane.append(verdict);
    const box = section("\u4FE1\u4EFB\u4E0E\u9694\u79BB\u80FD\u529B", "\u5B89\u5168\u6A21\u5F0F\u4E0E\u5E73\u53F0\u80FD\u529B\u6765\u81EA\u540E\u7AEF\u771F\u5B9E\u8BC4\u4F30");
    box.append(keyValueGrid([
      ["\u4FE1\u4EFB\u7EA7\u522B", security.trust || "\u672A\u58F0\u660E"],
      ["\u5B89\u5168\u6A21\u5F0F", security.mode || "\u672A\u8BC4\u4F30"],
      ["\u6587\u4EF6\u7CFB\u7EDF\u9694\u79BB", caps.filesystem_isolation ? "\u662F" : "\u5426\uFF08\u8FD0\u884C\u65F6\u5BA1\u8BA1\u5B88\u536B\uFF09"],
      ["\u7F51\u7EDC\u9694\u79BB", caps.network_isolation ? "\u662F" : "\u5426\uFF08\u8FD0\u884C\u65F6\u5BA1\u8BA1\u5B88\u536B\uFF09"],
      ["\u5B50\u8FDB\u7A0B\u9694\u79BB", caps.process_isolation ? "\u662F" : "\u5426\uFF08\u8FD0\u884C\u65F6\u5BA1\u8BA1\u5B88\u536B\uFF09"],
      ["\u8D44\u6E90\u9650\u5236", caps.resource_limits ? "\u662F" : "\u5426"],
      ["\u5E73\u53F0", platform.platform || "\u2014"]
    ]));
    pane.append(box);
    if (reasons.length) {
      const reasonBox = section("\u7B56\u7565\u8BF4\u660E");
      const list = el("ul", "pc-list-plain");
      reasons.forEach((reason) => list.append(el("li", null, String(reason))));
      reasonBox.append(list);
      pane.append(reasonBox);
    }
    return pane;
  }
  if (tab === "configuration") {
    pane.append(renderConfiguration());
    return pane;
  }
  if (tab === "runtime") {
    const runtime = detailData.runtime || {};
    pane.append(keyValueGrid([
      ["\u72B6\u6001", statusLabel(runtime.status)],
      ["\u52A0\u8F7D\u65F6\u95F4", runtime.loaded_at],
      ["\u5FC5\u9700\u63D2\u4EF6", runtime.required ? "\u662F" : "\u5426"],
      ["\u626B\u63CF\u540E\u5DF2\u8FC7\u671F", runtime.stale ? "\u662F" : "\u5426"]
    ]));
    const registered = runtime.registered || {};
    const rows = Object.entries(registered).map(([kind, value]) => [kind, typeof value === "string" ? value : JSON.stringify(value)]);
    const box = section("\u6CE8\u518C\u8868", "\u63D2\u4EF6\u52A0\u8F7D\u65F6\u5199\u5165\u7684\u5168\u5C40\u6CE8\u518C\u9879");
    box.append(table(["\u7C7B\u578B", "\u6CE8\u518C\u5185\u5BB9"], rows));
    pane.append(box);
    return pane;
  }
  if (tab === "logs") {
    const logs = Array.isArray(detailData.logs) ? detailData.logs : [];
    const box = section("\u63D2\u4EF6\u65E5\u5FD7", "\u6355\u83B7 netlab.plugin.* \u547D\u540D\u7A7A\u95F4\uFF0C\u6700\u591A\u4FDD\u7559 500 \u6761");
    box.append(table(["\u65F6\u95F4", "\u7EA7\u522B", "Logger", "\u6D88\u606F"], logs.map((item) => [
      String(item.time || ""),
      String(item.level || ""),
      String(item.logger || ""),
      String(item.message || "")
    ])));
    box.append(button("\u5237\u65B0\u65E5\u5FD7", "btn tiny", () => {
      void loadDetail();
    }));
    pane.append(box);
    return pane;
  }
  if (tab === "diagnostics") {
    pane.append(renderDiagnosticReport(detailData.diagnostics || {}));
    return pane;
  }
  if (tab === "files") {
    const files = Array.isArray(detailData.files) ? detailData.files : [];
    const box = section("\u63D2\u4EF6\u6587\u4EF6", String(files.length) + " \u4E2A\u6587\u4EF6\uFF08\u6700\u591A\u663E\u793A 500 \u4E2A\uFF09");
    box.append(table(["\u76F8\u5BF9\u8DEF\u5F84", "\u5927\u5C0F"], files.map((item) => [String(item.path || ""), formatBytes(Number(item.bytes || 0))])));
    pane.append(box);
    return pane;
  }
  return pane;
}
function renderConfiguration() {
  const config = detailData?.configuration || {};
  const schema = config.schema || {};
  const properties = schema.properties || {};
  const values = { ...config.defaults || {}, ...config.values || {} };
  const box = section("\u63D2\u4EF6\u914D\u7F6E", config.path ? String(config.path) : "data_root/<plugin_id>/config.json");
  const errors = Array.isArray(config.errors) ? config.errors : [];
  if (errors.length) {
    const alert = div("pc-alert bad");
    alert.append(el("strong", null, "\u73B0\u6709\u914D\u7F6E\u6587\u4EF6\u6709\u95EE\u9898"));
    const list = el("ul", "pc-alert-list");
    errors.forEach((error) => list.append(el("li", null, String(error))));
    alert.append(list);
    box.append(alert);
  }
  const keys = Object.keys(properties);
  if (!keys.length) {
    box.append(div("pc-empty small", "\u8BE5\u63D2\u4EF6\u672A\u58F0\u660E\u914D\u7F6E Schema\u3002\u63D2\u4EF6\u53EF\u4EE5\u5728 manifest \u4E2D\u901A\u8FC7 configuration \u6216 config_schema \u58F0\u660E\u3002"));
    return box;
  }
  const form = el("form", "pc-form");
  const getters = [];
  const required = Array.isArray(schema.required) ? schema.required.map(String) : [];
  for (const key of keys) {
    const spec = properties[key] || {};
    const type = String(spec.type || "string");
    const field = div("pc-field");
    field.append(el("label", "pc-field-label", key + (required.includes(key) ? " *" : "")));
    if (spec.description) field.append(el("span", "pc-field-hint", String(spec.description)));
    if (Array.isArray(spec.enum)) {
      const select = el("select", "pc-input");
      for (const optionValue of spec.enum) {
        const option = el("option", null, String(optionValue));
        option.value = String(optionValue);
        select.append(option);
      }
      select.value = String(values[key] ?? spec.default ?? spec.enum[0] ?? "");
      field.append(select);
      getters.push(() => select.value);
    } else if (type === "boolean") {
      const input = el("input", "pc-checkbox");
      input.type = "checkbox";
      input.checked = Boolean(values[key] ?? spec.default ?? false);
      field.append(input);
      getters.push(() => input.checked);
    } else if (type === "number" || type === "integer") {
      const input = el("input", "pc-input");
      input.type = "number";
      if (type === "integer") input.step = "1";
      const current = values[key] ?? spec.default;
      input.value = current === void 0 || current === null ? "" : String(current);
      field.append(input);
      getters.push(() => {
        const raw = input.value.trim();
        if (!raw) return void 0;
        const number = Number(raw);
        return type === "integer" ? Math.trunc(number) : number;
      });
    } else if (type === "object" || type === "array") {
      const textarea = el("textarea", "pc-input pc-textarea");
      textarea.rows = 5;
      const current = values[key] ?? spec.default ?? (type === "array" ? [] : {});
      textarea.value = JSON.stringify(current, null, 2);
      field.append(textarea);
      getters.push(() => {
        try {
          return JSON.parse(textarea.value);
        } catch {
          throw new Error("\u914D\u7F6E\u9879 " + key + " \u4E0D\u662F\u5408\u6CD5 JSON");
        }
      });
    } else {
      const input = el("input", "pc-input");
      input.type = "text";
      input.value = String(values[key] ?? spec.default ?? "");
      field.append(input);
      getters.push(() => input.value);
    }
    form.append(field);
  }
  const save = button("\u4FDD\u5B58\u914D\u7F6E", "btn primary", () => {
    void (async () => {
      const payload = {};
      try {
        for (let index = 0; index < keys.length; index += 1) payload[keys[index]] = getters[index]();
      } catch (error) {
        toast(errorText(error), "error", 7e3);
        return;
      }
      try {
        const pluginId = String(detailData?.plugin?.id || selectedId);
        const result = await jsonRequest(ENDPOINTS.pluginCenterConfig(pluginId), "PUT", { values: payload });
        if (result && Array.isArray(result.errors) && result.errors.length) {
          toast(String(result.errors[0]), "error", 7e3);
          return;
        }
        toast("\u914D\u7F6E\u5DF2\u4FDD\u5B58", "success");
        await loadDetail();
      } catch (error) {
        toast(errorText(error), "error", 7e3);
      }
    })();
  });
  const actions = div("pc-form-actions");
  actions.append(save);
  form.append(actions);
  box.append(form);
  return box;
}
function renderDiagnosticReport(report) {
  const wrap = div("pc-diagnostic");
  const env = report.environment || {};
  const checks = Array.isArray(report.checks) ? report.checks : [];
  const summary = report.summary || {};
  wrap.append(keyValueGrid([
    ["\u751F\u6210\u65F6\u95F4", report.generated_at],
    ["NetLab", env.netlab],
    ["Python", env.python],
    ["\u5E73\u53F0", env.platform],
    ["\u63D2\u4EF6\u76EE\u5F55", env.plugin_root],
    ["\u6570\u636E\u76EE\u5F55", env.data_root],
    ["\u65E5\u5FD7\u547D\u540D\u7A7A\u95F4", env.log_name]
  ]));
  if (Object.keys(summary).length) wrap.append(el("div", "pc-hint", "\u68C0\u67E5\u6C47\u603B\uFF1A" + JSON.stringify(summary)));
  const box = section("\u68C0\u67E5\u9879");
  box.append(table(["\u68C0\u67E5", "\u72B6\u6001", "\u6D88\u606F"], checks.map((check) => [
    String(check.id || check.code || ""),
    statusBadge(check.status),
    String(check.message || "")
  ])));
  wrap.append(box);
  return wrap;
}
function formatBytes(bytes) {
  if (!Number.isFinite(bytes) || bytes < 0) return "\u2014";
  if (bytes < 1024) return bytes + " B";
  if (bytes < 1024 * 1024) return (bytes / 1024).toFixed(1) + " KB";
  return (bytes / (1024 * 1024)).toFixed(1) + " MB";
}
async function showGlobalDiagnostics() {
  if (!mainEl) return;
  globalView = true;
  selectedId = "";
  renderList();
  mainEl.replaceChildren(div("pc-empty small", "\u6B63\u5728\u751F\u6210\u8BCA\u65AD\u62A5\u544A\u2026"));
  try {
    const report = await jsonRequest(ENDPOINTS.pluginCenterDiagnostics, "GET");
    const head = div("pc-detail-head");
    const title = div("pc-detail-title");
    title.append(el("h3", null, "\u63D2\u4EF6\u4E2D\u5FC3\u8BCA\u65AD"));
    title.append(el("div", "pc-plugin-id", "\u68C0\u67E5\u8FD0\u884C\u73AF\u5883\u3001\u63D2\u4EF6\u76EE\u5F55\u3001Manifest\u3001\u5165\u53E3\u6587\u4EF6\u3001\u9519\u8BEF\u8BB0\u5F55\u4E0E\u9501\u6587\u4EF6"));
    const actions = div("pc-actions");
    actions.append(
      button("\u5237\u65B0", "btn tiny", () => {
        void showGlobalDiagnostics();
      }),
      button("\u8FD4\u56DE\u63D2\u4EF6", "btn tiny primary", () => {
        globalView = false;
        const first = pickDefaultPlugin(plugins());
        if (first) {
          void selectPlugin(first);
        } else {
          renderEmpty();
        }
      })
    );
    head.append(title, actions);
    mainEl.replaceChildren(head, renderDiagnosticReport(report || {}));
  } catch (error) {
    mainEl.replaceChildren(div("pc-empty bad", "\u8BCA\u65AD\u5931\u8D25\uFF1A" + errorText(error)));
  }
}
function showLoadError(error) {
  if (!mainEl) return;
  mainEl.replaceChildren(div("pc-empty bad", "\u65E0\u6CD5\u8FDE\u63A5\u63D2\u4EF6\u4E2D\u5FC3\uFF1A" + errorText(error)));
}
export {
  openPluginCenter
};
