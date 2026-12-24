import { el, div, button } from "./ui.js";
import { state, ui } from "./state.js";
import { closeModal } from "./dialogs_build.js";
import { jsonRequest } from "./net.js";
import {
  EXPORT_MARGIN,
  EXPORT_SCALE,
  clampMargin,
  clampScale,
  defaultExportChoice,
  resolvedExportStyle
} from "./export_request.js";
const PREVIEW_DEBOUNCE_MS = 180;
const EXPORT_MODAL_CLASS = "export-modal";
function scenePreviewKey() {
  const scene = state.scene;
  if (!scene) return "";
  if (scene.revision !== void 0 && scene.revision !== null) return String(scene.revision);
  let hash = 2166136261;
  const mix = (value) => {
    const text = String(value ?? "");
    for (let i = 0; i < text.length; i++) {
      hash ^= text.charCodeAt(i);
      hash = Math.imul(hash, 16777619);
    }
  };
  for (const node of scene.nodes ?? []) {
    mix(node.id);
    mix(node.x);
    mix(node.y);
  }
  for (const edge of scene.edges ?? []) {
    mix(edge.id);
    mix(edge.source);
    mix(edge.target);
  }
  return `${scene.nodes?.length ?? 0}:${scene.edges?.length ?? 0}:${(hash >>> 0).toString(36)}`;
}
function selectField(label, values, current) {
  const select = el("select", "export-select");
  for (const [value, text] of values) {
    const option = el("option", null, text);
    option.value = value;
    select.appendChild(option);
  }
  select.value = current;
  const row = div("export-row");
  row.append(el("span", "export-row-label", label), select);
  return { select, row };
}
function numberField(label, value, range) {
  const input = el("input", "export-number");
  input.type = "number";
  input.min = String(range.min);
  input.max = String(range.max);
  input.step = String(range.step);
  input.value = String(value);
  const row = div("export-row");
  row.append(el("span", "export-row-label", label), input);
  return { input, row };
}
function textField(label, value, placeholder) {
  const input = el("input", "export-text");
  input.type = "text";
  input.value = value;
  input.placeholder = placeholder;
  input.maxLength = 80;
  const row = div("export-row");
  row.append(el("span", "export-row-label", label), input);
  return { input, row };
}
function checkField(label, checked, text) {
  const input = el("input", "export-check");
  input.type = "checkbox";
  input.checked = checked;
  const wrap = el("label", "export-check-label");
  wrap.append(input, el("span", null, text));
  const row = div("export-row");
  row.append(el("span", "export-row-label", label), wrap);
  return { input, row };
}
function styleText(style, projectStyle) {
  if (style === "follow-project") return `\u8DDF\u968F\u5DE5\u7A0B\uFF08\u5F53\u524D ${projectStyle === "classic" ? "\u7ECF\u5178" : "GB"}\uFF09`;
  return style === "classic" ? "\u7ECF\u5178" : "GB";
}
function modeText(mode) {
  return mode === "schematic" ? "\u539F\u7406\u56FE" : "\u573A\u666F\u6570\u636E";
}
function destinationText(destination) {
  return destination === "desktop-save-dialog" ? "\u684C\u9762\u4FDD\u5B58\u5BF9\u8BDD\u6846" : "\u6D4F\u89C8\u5668\u4E0B\u8F7D";
}
function routeText(route) {
  return route === "free" ? "\u76F4\u8FDE" : "\u6B63\u4EA4\u7ED5\u969C";
}
function summaryText(choice, context) {
  const resolved = resolvedExportStyle(choice.style, context);
  const styleLabel = resolved === "classic" ? "\u7ECF\u5178" : "GB";
  const parts = [
    "SchemDraw",
    choice.style === "follow-project" ? `\u8DDF\u968F\u5DE5\u7A0B\u2192${styleLabel}` : styleLabel,
    modeText(choice.mode),
    choice.format.toUpperCase(),
    destinationText(choice.destination)
  ];
  if (choice.mode === "schematic") {
    parts.push(routeText(choice.route));
    parts.push(choice.includeValues ? "\u663E\u793A\u53C2\u6570\u503C" : "\u9690\u85CF\u53C2\u6570\u503C");
    parts.push(`\u7559\u767D ${clampMargin(choice.margin)}`);
    parts.push(`${clampScale(choice.scale)}\xD7`);
  }
  return parts.join(" \xB7 ");
}
function openExportDialog(options) {
  return new Promise((resolve) => {
    closeModal();
    let settled = false;
    let busy = false;
    let previewTimer = null;
    let sceneWatch = null;
    let sceneWatchKey = "";
    let previewSeq = 0;
    let lastPreviewKey = "";
    const context = {
      projectStyle: options.projectStyle === "gb" ? "gb" : "classic",
      projectName: options.projectName || "",
      networkName: options.networkName || ""
    };
    const initial = defaultExportChoice(
      context,
      options.initialMode === "scene-data" ? "scene-data" : "schematic",
      options.desktopAvailable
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
      document.removeEventListener("keydown", onKey, true);
      ui.modalCard.classList.remove(EXPORT_MODAL_CLASS);
      ui.modal.classList.add("hidden");
      ui.modalCard.replaceChildren();
      resolve();
    };
    const cancel = () => finish();
    const onKey = (event) => {
      if (event.key === "Escape") {
        event.preventDefault();
        cancel();
      }
    };
    const heading = el("h3", null, "\u5BFC\u51FA");
    const help = el("p", "help", "\u5DE6\u4FA7\u662F\u5B9E\u65F6\u9884\u89C8\uFF0C\u53F3\u4FA7\u53C2\u6570\u6539\u52A8\u540E\u4F1A\u81EA\u52A8\u91CD\u7B97\uFF1B\u9884\u89C8\u4E0E\u6700\u7EC8\u5BFC\u51FA\u4F7F\u7528\u540C\u4E00\u63A5\u53E3\u3001\u540C\u4E00\u7EC4\u53C2\u6570\u3002\u6E32\u67D3\u5668\u3001\u6837\u5F0F\u3001\u6E32\u67D3\u6A21\u5F0F\u3001\u683C\u5F0F\u4E0E\u76EE\u6807\u5F7C\u6B64\u72EC\u7ACB\u3002");
    const previewPane = div("export-preview-pane");
    const preview = div("export-preview");
    preview.dataset.role = "preview";
    const previewCanvas = div("export-preview-canvas");
    previewCanvas.dataset.role = "preview-canvas";
    const previewSummary = div("export-preview-summary");
    previewSummary.dataset.role = "preview-summary";
    preview.append(previewCanvas, previewSummary);
    previewPane.append(preview);
    const quickEdit = document.createElement("details");
    quickEdit.className = "export-quick-edit";
    quickEdit.dataset.role = "quick-edit";
    quickEdit.append(el("summary", null, "\u5FEB\u901F\u4FEE\u6539\u7535\u8DEF\u6570\u636E\uFF08\u5E94\u7528\u540E\u9884\u89C8\u81EA\u52A8\u5237\u65B0\uFF09"));
    const quickBody = div("export-quick-body");
    const quickSelect = document.createElement("select");
    quickSelect.className = "export-select";
    quickSelect.dataset.role = "quick-node";
    const quickName = document.createElement("input");
    quickName.className = "export-text";
    quickName.dataset.role = "quick-name";
    const quickParams = document.createElement("textarea");
    quickParams.className = "export-quick-params";
    quickParams.dataset.role = "quick-params";
    quickParams.rows = 3;
    quickParams.spellcheck = false;
    const quickApply = button("\u5E94\u7528\u4FEE\u6539", "btn");
    quickApply.dataset.role = "quick-apply";
    const quickStatus = el("span", "export-quick-status", "");
    quickStatus.dataset.role = "quick-status";
    const quickRow = (label, control) => {
      const row = div("export-row");
      row.append(el("span", "export-row-label", label), control);
      return row;
    };
    quickBody.append(
      quickRow("\u5668\u4EF6", quickSelect),
      quickRow("\u540D\u79F0", quickName),
      quickRow("\u53C2\u6570 JSON", quickParams),
      quickRow("", quickApply),
      quickStatus
    );
    quickEdit.append(quickBody);
    previewPane.append(quickEdit);
    const form = div("export-form");
    form.dataset.role = "form";
    const renderer = selectField("\u6E32\u67D3\u5668", [["schemdraw", "SchemDraw"]], "schemdraw");
    renderer.select.dataset.role = "renderer";
    renderer.select.disabled = true;
    const style = selectField("\u6837\u5F0F", [
      ["follow-project", "\u8DDF\u968F\u5DE5\u7A0B"],
      ["gb", "GB"],
      ["classic", "\u7ECF\u5178"]
    ], initial.style);
    style.select.dataset.role = "style";
    const mode = selectField("\u6E32\u67D3\u6A21\u5F0F", [
      ["schematic", "\u539F\u7406\u56FE"],
      ["scene-data", "\u573A\u666F\u6570\u636E"]
    ], initial.mode);
    mode.select.dataset.role = "mode";
    const format = selectField("\u683C\u5F0F", [["svg", "SVG"]], initial.format);
    format.select.dataset.role = "format";
    const destination = selectField("\u76EE\u6807", options.desktopAvailable ? [["desktop-save-dialog", "\u684C\u9762\u4FDD\u5B58\u5BF9\u8BDD\u6846"], ["browser-download", "\u6D4F\u89C8\u5668\u4E0B\u8F7D"]] : [["browser-download", "\u6D4F\u89C8\u5668\u4E0B\u8F7D"]], initial.destination);
    destination.select.dataset.role = "destination";
    destination.select.disabled = !options.desktopAvailable;
    const route = selectField("\u5BFC\u7EBF\u8D70\u7EBF", [
      ["orthogonal", "\u6B63\u4EA4\u7ED5\u969C"],
      ["free", "\u76F4\u8FDE"]
    ], initial.route);
    route.select.dataset.role = "route";
    const values = checkField("\u53C2\u6570\u503C", initial.includeValues, "\u663E\u793A\u5143\u4EF6\u53C2\u6570\u503C");
    values.input.dataset.role = "values";
    const margin = numberField("\u56FE\u7EB8\u7559\u767D", initial.margin, EXPORT_MARGIN);
    margin.input.dataset.role = "margin";
    const scale = numberField("\u7F29\u653E", initial.scale, EXPORT_SCALE);
    scale.input.dataset.role = "scale";
    const title = textField("\u6807\u9898", initial.title, "\u5DE5\u7A0B\u540D");
    title.input.dataset.role = "title";
    const subtitle = textField("\u526F\u6807\u9898", initial.subtitle, "\u7F51\u7EDC\u540D");
    subtitle.input.dataset.role = "subtitle";
    form.append(
      renderer.row,
      style.row,
      mode.row,
      format.row,
      destination.row,
      route.row,
      values.row,
      margin.row,
      scale.row,
      title.row,
      subtitle.row
    );
    const layout = div("export-layout");
    layout.append(previewPane, form);
    const errorBox = div("export-error hidden");
    const actions = div("modal-actions");
    const cancelBtn = button("\u53D6\u6D88", "btn", cancel);
    const exportBtn = button("\u5BFC\u51FA", "btn primary");
    actions.append(cancelBtn, exportBtn);
    const openEditor = options.openEditor;
    if (openEditor) actions.prepend(button("\u6253\u5F00\u7ED8\u5236\u7F16\u8F91\u5668", "btn", openEditor));
    const readNumber = (input, fallback) => {
      const raw = input.value.trim();
      if (!raw) return fallback;
      return Number(raw);
    };
    const readChoice = () => ({
      renderer: "schemdraw",
      style: style.select.value,
      mode: mode.select.value,
      format: format.select.value,
      destination: destination.select.value,
      route: route.select.value,
      includeValues: values.input.checked,
      margin: clampMargin(readNumber(margin.input, EXPORT_MARGIN.initial)),
      scale: clampScale(readNumber(scale.input, EXPORT_SCALE.initial)),
      title: title.input.value,
      subtitle: subtitle.input.value
    });
    const quickNodes = () => (state.scene?.nodes || []).filter((node) => node.kind === "device");
    const quickFill = () => {
      const nodes = quickNodes();
      const current = nodes.find((node) => node.id === quickSelect.value) || nodes[0];
      if (!current) return;
      quickSelect.value = current.id;
      quickName.value = current.name || "";
      quickParams.value = JSON.stringify(current.params || {});
      quickStatus.textContent = "";
    };
    for (const node of quickNodes()) {
      const option = document.createElement("option");
      option.value = node.id;
      option.textContent = `${node.name || node.id} \xB7 ${node.params?.element || node.kind}`;
      quickSelect.append(option);
    }
    quickSelect.addEventListener("change", quickFill);
    quickApply.addEventListener("click", () => {
      void (async () => {
        const node = (state.scene?.nodes || []).find((item) => item.id === quickSelect.value);
        if (!node) return;
        let params;
        try {
          params = JSON.parse(quickParams.value);
        } catch {
          quickStatus.textContent = "\u53C2\u6570 JSON \u683C\u5F0F\u9519\u8BEF";
          return;
        }
        if (!params || typeof params !== "object" || Array.isArray(params)) {
          quickStatus.textContent = "\u53C2\u6570\u5FC5\u987B\u662F JSON \u5BF9\u8C61";
          return;
        }
        quickStatus.textContent = "\u6B63\u5728\u5E94\u7528\u2026";
        try {
          const resp = await jsonRequest(`/api/nodes/${encodeURIComponent(node.id)}`, "PATCH", {
            name: quickName.value,
            params
          });
          if (!resp?.node) throw new Error("\u540E\u7AEF\u672A\u8FD4\u56DE\u4FEE\u6539\u540E\u7684\u8282\u70B9");
          const index = state.scene?.nodes?.findIndex((item) => item.id === node.id) ?? -1;
          if (state.scene?.nodes && index >= 0) state.scene.nodes[index] = resp.node;
          if (state.scene) state.scene.revision = resp.revision ?? (state.scene.revision ?? 0) + 1;
          quickStatus.textContent = "\u5DF2\u5E94\u7528\uFF0C\u9884\u89C8\u5DF2\u5237\u65B0";
          state.needsDraw = true;
        } catch (error) {
          quickStatus.textContent = `\u5E94\u7528\u5931\u8D25\uFF1A${error instanceof Error ? error.message : String(error)}`;
        }
      })();
    });
    quickFill();
    quickEdit.hidden = quickNodes().length === 0;
    const syncFormat = () => {
      const wanted = mode.select.value === "schematic" ? [["svg", "SVG"]] : [["json", "JSON"]];
      format.select.replaceChildren();
      for (const [value, text] of wanted) {
        const option = el("option", null, text);
        option.value = value;
        format.select.appendChild(option);
      }
      format.select.value = wanted[0][0];
    };
    const schematicOnlyControls = [
      style.select,
      route.select,
      values.input,
      margin.input,
      scale.input,
      title.input,
      subtitle.input
    ];
    const renderPlaceholder = (text, state2) => {
      previewCanvas.dataset.state = state2;
      previewCanvas.replaceChildren(el("div", "export-preview-placeholder", text));
    };
    const runPreview = async (choiceForPreview) => {
      if (!options.preview) return;
      const seq = ++previewSeq;
      const key = JSON.stringify(choiceForPreview) + "|" + scenePreviewKey();
      if (key === lastPreviewKey && previewCanvas.dataset.state === "ready") return;
      previewCanvas.dataset.state = "loading";
      if (!previewCanvas.querySelector("svg")) renderPlaceholder("\u6B63\u5728\u751F\u6210\u9884\u89C8\u2026", "loading");
      try {
        const svg = await options.preview(choiceForPreview);
        if (seq !== previewSeq || settled) return;
        if (typeof svg !== "string" || !/<svg[\s>]/i.test(svg)) throw new Error("\u540E\u7AEF\u672A\u8FD4\u56DE SVG \u9884\u89C8");
        previewCanvas.innerHTML = svg;
        previewCanvas.dataset.state = "ready";
        lastPreviewKey = key;
      } catch (error) {
        if (seq !== previewSeq || settled) return;
        const message = error instanceof Error ? error.message : String(error);
        lastPreviewKey = "";
        renderPlaceholder(`\u9884\u89C8\u751F\u6210\u5931\u8D25\uFF1A${message}`, "error");
      }
    };
    const schedulePreview = (immediate = false) => {
      const current = readChoice();
      if (current.mode !== "schematic" || !options.preview) {
        previewSeq += 1;
        if (previewTimer !== null) {
          clearTimeout(previewTimer);
          previewTimer = null;
        }
        lastPreviewKey = "";
        renderPlaceholder(
          current.mode === "schematic" ? "\u5F53\u524D\u5165\u53E3\u672A\u63D0\u4F9B\u5B9E\u65F6\u9884\u89C8\u3002" : "\u573A\u666F\u6570\u636E\uFF1A\u5BFC\u51FA\u5F53\u524D\u573A\u666F\u7684 JSON \u5FEB\u7167\uFF0C\u4E0D\u751F\u6210\u539F\u7406\u56FE\u9884\u89C8\u3002",
          "placeholder"
        );
        return;
      }
      if (previewTimer !== null) clearTimeout(previewTimer);
      previewSeq += 1;
      previewTimer = setTimeout(() => {
        previewTimer = null;
        void runPreview(readChoice());
      }, immediate ? 0 : PREVIEW_DEBOUNCE_MS);
    };
    const refresh = (immediate = false) => {
      const current = readChoice();
      previewSummary.textContent = summaryText(current, context);
      const schematic = current.mode === "schematic";
      for (const control of schematicOnlyControls) control.disabled = !schematic;
      schedulePreview(immediate);
    };
    style.select.addEventListener("change", () => refresh());
    mode.select.addEventListener("change", () => {
      syncFormat();
      refresh(true);
    });
    format.select.addEventListener("change", () => refresh());
    destination.select.addEventListener("change", () => refresh());
    route.select.addEventListener("change", () => refresh());
    values.input.addEventListener("change", () => refresh());
    for (const input of [margin.input, scale.input, title.input, subtitle.input]) {
      input.addEventListener("input", () => refresh());
    }
    margin.input.addEventListener("change", () => {
      margin.input.value = String(clampMargin(readNumber(margin.input, EXPORT_MARGIN.initial)));
      refresh();
    });
    scale.input.addEventListener("change", () => {
      scale.input.value = String(clampScale(readNumber(scale.input, EXPORT_SCALE.initial)));
      refresh();
    });
    const submit = async () => {
      if (busy) return;
      busy = true;
      exportBtn.disabled = true;
      exportBtn.textContent = "\u5BFC\u51FA\u4E2D\u2026";
      errorBox.classList.add("hidden");
      errorBox.textContent = "";
      try {
        await options.run(readChoice());
        if (!settled) finish();
      } catch (error) {
        if (settled) return;
        const message = error instanceof Error ? error.message : String(error);
        errorBox.textContent = `\u5BFC\u51FA\u5931\u8D25\uFF1A${message}`;
        errorBox.classList.remove("hidden");
        exportBtn.disabled = false;
        exportBtn.textContent = "\u5BFC\u51FA";
        busy = false;
      }
    };
    exportBtn.addEventListener("click", () => {
      void submit();
    });
    syncFormat();
    ui.modalCard.classList.add(EXPORT_MODAL_CLASS);
    ui.modalCard.append(heading, help, layout, errorBox, actions);
    ui.modal.classList.remove("hidden");
    refresh(true);
    sceneWatchKey = scenePreviewKey();
    sceneWatch = setInterval(() => {
      if (settled) return;
      const key = scenePreviewKey();
      if (key === sceneWatchKey) return;
      sceneWatchKey = key;
      schedulePreview();
    }, 300);
    document.addEventListener("keydown", onKey, true);
  });
}
export {
  openExportDialog
};
