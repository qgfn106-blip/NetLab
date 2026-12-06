import { div, el } from "./ui.js";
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
export {
  chip,
  keyValueGrid,
  preBlock,
  section,
  statusBadge,
  statusLabel,
  statusTone,
  table
};
