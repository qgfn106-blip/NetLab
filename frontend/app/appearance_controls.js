import { CANVAS_DARK, CANVAS_LIGHT } from "../theme.tokens.js";
import { ACCENT_SWATCHES, PREF_DEFAULTS, applyAppearance, setPref, syncPrefControls, writePrefCache } from "./appearance.js";
import { api, jsonRequest } from "./net.js";
import { button } from "./ui.js";
import { themeKey } from "./theme.js";
import { markProjectDirty } from "./project.js";
import { requestDraw } from "./canvas_render.js";
import { $ } from "./dom.js";
import { state } from "./state.js";
import { toast } from "./desktop.js";
let appearanceControlActions = {
  openIroColorPopover: (_anchor, _value, _onChange) => {
  }
};
function setAppearanceControlActions(actions) {
  appearanceControlActions = actions;
}
function initAppearanceControls() {
  $("#segTheme")?.addEventListener("click", (event) => {
    const target = event.target.closest("button[data-value]");
    if (target) void setPref("theme", target.dataset.value);
  });
  $("#segMotion")?.addEventListener("click", (event) => {
    const target = event.target.closest("button[data-value]");
    if (target) void setPref("motion", target.dataset.value);
  });
  $("#segPerf")?.addEventListener("click", (event) => {
    const target = event.target.closest("button[data-value]");
    if (target) void setPref("perf", target.dataset.value);
  });
  $("#segInfoBar")?.addEventListener("click", (event) => {
    const target = event.target.closest("button[data-value]");
    if (!target) return;
    state.prefs.infobar = target.dataset.value !== "off";
    applyAppearance();
  });
  const bindDrawingSeg = (id, apply) => {
    $(id)?.addEventListener("click", (event) => {
      const target = event.target.closest("button[data-value]");
      if (!target) return;
      apply(String(target.dataset.value || ""));
      markProjectDirty();
      requestDraw();
      syncPrefControls();
    });
  };
  bindDrawingSeg("#segSheet", (value) => {
    state.ui.drawingSheet = value;
  });
  bindDrawingSeg("#segDrawLabels", (value) => {
    state.ui.drawingLabels = value === "on";
  });
  bindDrawingSeg("#segDrawPage", (value) => {
    state.ui.drawingPage = Math.max(1, Math.min(9, Number(value) || 1));
  });
  $("#segAutosave")?.addEventListener("click", (event) => {
    const target = event.target.closest("button[data-value]");
    if (!target) return;
    void saveAutosaveSetting({ autosave_enabled: target.dataset.value === "on" });
  });
  $("#selAutosaveInterval")?.addEventListener("change", () => {
    const seconds = Number($("#selAutosaveInterval").value);
    if (Number.isFinite(seconds)) void saveAutosaveSetting({ autosave_interval_seconds: seconds });
  });
  $("#segMapScale")?.addEventListener("click", (event) => {
    const btn = event.target?.closest("button[data-value]");
    if (!btn) return;
    const val = Number(btn.dataset.value);
    if (!Number.isFinite(val) || val <= 0) return;
    void setPref("mapScale", val);
    toast(`\u56FE\u7F51\u7EDC\u6620\u5C04\u6BD4\u4F8B\u5DF2\u8BBE\u4E3A ${val}\xD7`, "ok", 1800);
  });
  $("#segNodeShape")?.addEventListener("click", (event) => {
    const btn = event.target?.closest("button[data-value]");
    if (!btn || !state.ui) return;
    state.ui.nodeStyle = btn.dataset.value;
    const stBtn = $("#stNodeStyle");
    if (stBtn) stBtn.textContent = btn.dataset.value === "dot" ? "\u8282\u70B9\xB7\u70B9" : btn.dataset.value === "box" ? "\u8282\u70B9\xB7\u6846" : "\u8282\u70B9\xB7\u5706";
    syncPrefControls();
    requestDraw();
  });
  $("#segSymbolStyle")?.addEventListener("click", (event) => {
    const btn = event.target?.closest("button[data-value]");
    if (!btn) return;
    void setPref("symbolStyle", btn.dataset.value || "gb");
  });
  const pinRange = $("#rngPinSize");
  if (pinRange) {
    pinRange.addEventListener("input", () => {
      const val = Number(pinRange.value);
      const lbl = $("#rngPinSizeVal");
      if (lbl) lbl.textContent = String(val);
      state.prefs.pinSize = val;
      requestDraw();
    });
    pinRange.addEventListener("change", () => {
      void setPref("pinSize", Number(pinRange.value));
    });
  }
  $("#selGridSpacing")?.addEventListener("change", () => {
    const sel = $("#selGridSpacing");
    if (!sel || !state.ui) return;
    state.ui.grid = Math.max(5, Math.min(80, Number(sel.value) || 20));
    requestDraw();
    toast(`\u7F51\u683C\u95F4\u8DDD\u5DF2\u8C03\u6574\u4E3A ${state.ui.grid} px`, "ok", 1600);
  });
  $("#selGridSubdiv")?.addEventListener("change", () => {
    const sel = $("#selGridSubdiv");
    if (!sel || !state.ui) return;
    state.ui.gridSubdivisions = Math.max(1, Math.min(20, Number(sel.value) || 2));
    requestDraw();
  });
  $("#btnSetGridToggle")?.addEventListener("click", () => {
    $("#stGrid")?.click();
  });
  $("#btnSetSnapToggle")?.addEventListener("click", () => {
    $("#stSnap")?.click();
  });
  $("#btnSetSnapMarkToggle")?.addEventListener("click", () => {
    $("#stSnapMark")?.click();
  });
  $("#btnSetOrthoToggle")?.addEventListener("click", () => {
    $("#stOrtho")?.click();
  });
  $("#inpAutosaveKeepRecent")?.addEventListener("change", () => {
    const inp = $("#inpAutosaveKeepRecent");
    const keep = Math.max(1, Math.min(200, Math.round(Number(inp?.value) || 10)));
    if (inp) inp.value = String(keep);
    state.project.autosaveKeepRecent = keep;
    void saveAutosaveSetting({ autosave_keep_recent: keep });
  });
  $("#inpAutosaveKeepDaily")?.addEventListener("change", () => {
    const inp = $("#inpAutosaveKeepDaily");
    const daily = Math.max(0, Math.min(30, Math.round(Number(inp?.value) || 0)));
    if (inp) inp.value = String(daily);
    state.project.autosaveKeepDaily = daily;
    void saveAutosaveSetting({ autosave_keep_daily: daily });
  });
  const renderBackupHistory = async () => {
    const host = $("#backupHistoryList");
    if (!host) return;
    host.innerHTML = '<div class="backup-empty">\u6B63\u5728\u52A0\u8F7D\u5386\u53F2\u5907\u4EFD\u2026</div>';
    const mod = await import("./project.js");
    const items = await mod.listAutosaveBackups();
    host.innerHTML = "";
    if (!items.length) {
      host.innerHTML = '<div class="backup-empty">\u6682\u65E0\u5386\u53F2\u81EA\u52A8\u5907\u4EFD</div>';
      return;
    }
    for (const item of items) {
      const row = document.createElement("div");
      row.className = "backup-history-row";
      const meta = document.createElement("div");
      meta.className = "backup-history-meta";
      const nm = document.createElement("span");
      nm.className = "backup-history-name";
      nm.textContent = item.name;
      const tm = document.createElement("span");
      tm.className = "backup-history-time";
      const kb = item.size > 0 ? ` \xB7 ${(item.size / 1024).toFixed(1)} KB` : "";
      const src = item.source === "workspace" ? "\u5DE5\u7A0B\u5FEB\u7167" : "\u672C\u5730\u5907\u4EFD";
      tm.textContent = `${item.created.replace("T", " ").slice(0, 19)} \xB7 ${src}${kb}`;
      meta.append(nm, tm);
      const actions = document.createElement("div");
      actions.className = "backup-history-actions";
      const btnRestore = document.createElement("button");
      btnRestore.type = "button";
      btnRestore.className = "btn tiny primary";
      btnRestore.textContent = "\u6062\u590D";
      btnRestore.addEventListener("click", async () => {
        await mod.restoreAutosaveBackup(item);
      });
      const btnDel = document.createElement("button");
      btnDel.type = "button";
      btnDel.className = "btn tiny";
      btnDel.textContent = "\u5220\u9664";
      btnDel.addEventListener("click", async () => {
        const ok = await mod.deleteAutosaveBackup(item);
        if (ok) void renderBackupHistory();
      });
      actions.append(btnRestore, btnDel);
      row.append(meta, actions);
      host.appendChild(row);
    }
  };
  $("#btnRefreshBackups")?.addEventListener("click", () => {
    void renderBackupHistory();
  });
  $("#btnCreateBackupNow")?.addEventListener("click", async () => {
    const mod = await import("./project.js");
    if (await mod.createManualBackup("\u624B\u52A8\u5907\u4EFD")) void renderBackupHistory();
  });
  const bindAppearSeg = (id, key, numeric) => {
    $(id)?.addEventListener("click", (event) => {
      const target = event.target.closest("button[data-value]");
      if (!target) return;
      const raw = String(target.dataset.value || "");
      void setPref(key, numeric ? Number(raw) : raw);
    });
  };
  bindAppearSeg("#segFont", "fontScale", true);
  bindAppearSeg("#segDensity", "density", false);
  bindAppearSeg("#segRadius", "radius", true);
  bindAppearSeg("#segLine", "lineWidth", true);
  bindAppearSeg("#segChart", "chartPalette", false);
  const paintNumeric = () => {
    const seg = $("#segNumPrec");
    if (seg) seg.querySelectorAll("button[data-value]").forEach((node) => node.classList.toggle("active", node.dataset.value === (state.prefs.numericPrecision === "standard" ? "standard" : "exact")));
    const inp = $("#inpNumDigits");
    if (inp) inp.value = String(state.prefs.numericDigits ?? 6);
  };
  window.__paintNumeric = paintNumeric;
  $("#segNumPrec")?.addEventListener("click", (event) => {
    const target = event.target.closest("button[data-value]");
    if (!target) return;
    state.prefs.numericPrecision = target.dataset.value === "standard" ? "standard" : "exact";
    void jsonRequest("/api/numeric-precision", "POST", { mode: state.prefs.numericPrecision }).catch(() => {
    });
    markProjectDirty();
    paintNumeric();
    requestDraw();
  });
  $("#inpNumDigits")?.addEventListener("change", () => {
    const inp = $("#inpNumDigits");
    const n = Math.max(3, Math.min(17, Math.round(Number(inp.value) || 6)));
    inp.value = String(n);
    state.prefs.numericDigits = n;
    markProjectDirty();
    paintNumeric();
  });
  paintNumeric();
  $("#rngTone")?.addEventListener("input", () => {
    const input = $("#rngTone");
    state.prefs.surfaceTone = Number(input.value) || 0;
    applyAppearance();
    const toneLabel = $("#rngToneVal");
    const tone = Number(state.prefs.surfaceTone);
    if (toneLabel) toneLabel.textContent = tone === 0 ? "0" : tone > 0 ? `+${tone.toFixed(2)}` : tone.toFixed(2);
  });
  $("#rngTone")?.addEventListener("change", () => {
    writePrefCache();
  });
  const swatches = $("#accentSwatches");
  if (swatches) {
    for (const value of ACCENT_SWATCHES) {
      const node = button(value ? "" : "A", "swatch", () => {
        if (themeKey() === "dark") void setPref("accentDark", value);
        else void setPref("accent", value);
      });
      node.dataset.value = value;
      node.title = value ? `\u5F3A\u8C03\u8272 ${value}` : "\u9ED8\u8BA4\u5F3A\u8C03\u8272\uFF08\u8DDF\u968F\u4E3B\u9898\uFF09";
      if (!value) node.classList.add("default");
      node.style.background = value || "linear-gradient(135deg, #9b7247 50%, #eae5e1 50%)";
      node.dataset.swatch = value || "default";
      swatches.appendChild(node);
    }
    const custom = button("", "swatch swatch-custom");
    custom.dataset.value = "__custom__";
    custom.title = "\u81EA\u5B9A\u4E49\u5F3A\u8C03\u8272";
    custom.addEventListener("click", () => {
      const dark = themeKey() === "dark";
      const current = (dark ? state.prefs.accentDark : state.prefs.accent) || "";
      const seed = current || (dark ? CANVAS_DARK.accent : CANVAS_LIGHT.accent);
      appearanceControlActions.openIroColorPopover(custom, seed, (hex) => {
        if (dark) void setPref("accentDark", hex);
        else void setPref("accent", hex);
      });
    });
    swatches.appendChild(custom);
  }
  $("#btnResetAppearance")?.addEventListener("click", () => void resetAppearance());
  window.matchMedia("(prefers-color-scheme: dark)").addEventListener("change", () => {
    if ((state.prefs.theme || "system") === "system") applyAppearance();
  });
}
async function resetAppearance() {
  state.prefs = { ...state.prefs, ...PREF_DEFAULTS };
  applyAppearance();
  try {
    const response = await jsonRequest("/api/settings", "PATCH", {
      theme: PREF_DEFAULTS.theme,
      ui_motion: PREF_DEFAULTS.motion,
      ui_perf: PREF_DEFAULTS.perf,
      ui_accent: PREF_DEFAULTS.accent
    });
    state.settings = response.settings || state.settings;
    toast("\u5916\u89C2\u5DF2\u6062\u590D\u9ED8\u8BA4", "ok", 2e3);
  } catch (error) {
    toast(`\u5916\u89C2\u5DF2\u6062\u590D\u9ED8\u8BA4\uFF08\u672C\u5730\uFF09\uFF1B\u540E\u7AEF\u672A\u540C\u6B65\uFF1A${error.message}`, "warn", 3200);
  }
}
async function saveAutosaveSetting(patch) {
  state.project.autosave = patch.autosave_enabled !== void 0 ? patch.autosave_enabled : state.project.autosave;
  if (patch.autosave_interval_seconds) state.project.autosaveInterval = patch.autosave_interval_seconds * 1e3;
  syncPrefControls();
  try {
    const response = await jsonRequest("/api/settings", "PATCH", patch);
    state.settings = response.settings || state.settings;
    toast(patch.autosave_enabled === false ? "\u81EA\u52A8\u4FDD\u5B58\u5DF2\u5173\u95ED" : patch.autosave_enabled ? "\u81EA\u52A8\u4FDD\u5B58\u5DF2\u5F00\u542F" : "\u5FEB\u7167\u95F4\u9694\u5DF2\u66F4\u65B0", "ok", 2e3);
  } catch (error) {
    toast(`\u8BBE\u7F6E\u4FDD\u5B58\u5931\u8D25\uFF1A${error.message}`, "error", 3600);
  }
}
function formatQualityNumber(value, unit = "") {
  if (value === null || value === void 0) return "\u2014";
  if (!Number.isFinite(value)) return String(value);
  return `${value.toLocaleString("zh-CN", { maximumFractionDigits: 6 })}${unit}`;
}
function setQualityText(selector, text) {
  const node = $(selector);
  if (node) node.textContent = text;
}
async function refreshTelemetryQuality() {
  const status = $("#diagStatus");
  if (status) status.textContent = "\u8BFB\u53D6\u4E2D\u2026";
  try {
    const payload = await api("/api/diagnostics/telemetry");
    const quality = payload?.telemetry || {};
    const assumptions = (quality.assumptions || []).filter((item) => item.trim().length > 0);
    const missing = [];
    if (quality.sample_dt === null || quality.sample_dt === void 0) missing.push("sample_dt");
    if (quality.interp_error_bound === null || quality.interp_error_bound === void 0) missing.push("interp_error_bound");
    if (quality.delay_bound === null || quality.delay_bound === void 0) missing.push("delay_bound");
    setQualityText("#diagSampleDt", formatQualityNumber(quality.sample_dt, " s"));
    setQualityText(
      "#diagQuantBits",
      quality.quant_bits === null || quality.quant_bits === void 0 ? "\u672A\u542F\u7528\u91CF\u5316" : `${quality.quant_bits} bit`
    );
    setQualityText(
      "#diagInterpBound",
      quality.interp_error_bound === null || quality.interp_error_bound === void 0 ? "\u672A\u58F0\u660E" : `${formatQualityNumber(quality.interp_error_bound)}${quality.interp_error_bound_method ? `\uFF08${quality.interp_error_bound_method}\uFF09` : ""}`
    );
    setQualityText("#diagFifoDepth", formatQualityNumber(quality.fifo_depth, " \u5E27"));
    setQualityText(
      "#diagDelayBound",
      quality.delay_bound === null || quality.delay_bound === void 0 ? "\u672A\u58F0\u660E" : `${formatQualityNumber(quality.delay_bound, " s")}${quality.delay_bound_method ? `\uFF08${quality.delay_bound_method}\uFF09` : ""}`
    );
    setQualityText("#diagAssumptions", assumptions.length ? `\u5047\u8BBE\uFF1A${assumptions.join("\uFF1B")}` : "\u5047\u8BBE\uFF1A\u2014");
    if (status) {
      status.textContent = missing.length ? `\u4E0D\u5B8C\u6574\uFF1A\u7F3A\u5C11 ${missing.join("\u3001")}` : "\u5B8C\u6574\uFF08\u53EF\u7528\uFF09";
      status.dataset.state = missing.length ? "partial" : "ok";
    }
  } catch (error) {
    if (status) {
      status.textContent = `\u8BFB\u53D6\u5931\u8D25\uFF1A${error.message}`;
      status.dataset.state = "error";
    }
  }
}
export {
  formatQualityNumber,
  initAppearanceControls,
  refreshTelemetryQuality,
  resetAppearance,
  saveAutosaveSetting,
  setAppearanceControlActions,
  setQualityText
};
