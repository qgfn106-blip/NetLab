import { el, div, button } from "./ui.js";
import { state, ui } from "./state.js";
import { closeModal } from "./dialogs_build.js";
import { jsonRequest } from "./net.js";
let studioNoteList = null;
function sceneAnnotations() {
  if (!studioNoteList) studioNoteList = [];
  const scene = state.scene;
  if (scene) scene.annotations = studioNoteList;
  return studioNoteList;
}
function escapeXml(text) {
  return text.replace(/[<>&\"]/g, (ch) => ({ "<": "&lt;", ">": "&gt;", "&": "&amp;", '"': "&quot;" })[ch] || ch);
}
function annotateSvg(svg, list) {
  if (!list.length) return svg;
  const marks = list.map((a) => `<text x="${a.x}" y="${a.y}" font-size="${a.size || 18}" fill="#a8541f" font-family="Microsoft YaHei, sans-serif">${escapeXml(a.text)}</text>`).join("");
  return svg.replace("</svg>", marks + "</svg>");
}
function openSchematicStudio(options) {
  closeModal();
  const root = div("schematic-studio");
  const title = el("h3", null, "\u539F\u7406\u56FE\u7ED8\u5236\u7F16\u8F91\u5668");
  const help = el("p", "help", "\u5DE6\u4FA7\u4E3A\u5B9E\u65F6\u9884\u89C8\uFF1A\u9009\u4E2D\u5668\u4EF6\u53EF\u6539\u6587\u5B57/\u53C2\u6570/\u65CB\u8F6C/\u5F15\u811A\u955C\u50CF\uFF1B\u6DFB\u52A0\u6587\u5B57\u540E\u7ACB\u5373\u53E0\u5230\u56FE\u4E0A\u3002\u6240\u6709\u4FEE\u6539\u5373\u65F6\u5199\u56DE\u5F53\u524D\u573A\u666F\u3002");
  const toolbar = div("studio-toolbar");
  const zoomOut = button("\u2212", "btn", () => {
    scale = Math.max(0.5, scale - 0.1);
    applyScale();
  });
  const zoomIn = button("+", "btn", () => {
    scale = Math.min(2.5, scale + 0.1);
    applyScale();
  });
  const scaleLabel = el("span", "studio-scale-label", "100%");
  const refreshBtn = button("\u5237\u65B0\u9884\u89C8", "btn", () => {
    void reload();
  });
  toolbar.append(zoomOut, zoomIn, scaleLabel, refreshBtn);
  const stage = div("schematic-studio-canvas");
  let scale = 1;
  const applyScale = () => {
    const svg = stage.querySelector("svg");
    if (svg) {
      svg.style.width = `${Math.round(scale * 100)}%`;
      svg.style.height = "auto";
    }
    scaleLabel.textContent = `${Math.round(scale * 100)}%`;
  };
  const panel = div("schematic-studio-panel");
  const nodeSelect = el("select", "studio-input");
  const nameInput = el("input", "studio-input");
  const paramsInput = el("textarea", "studio-input studio-textarea");
  const rotationInput = el("input", "studio-input");
  rotationInput.type = "number";
  const mirrorSelect = el("select", "studio-input");
  for (const [value, text] of [["", "\u4E0D\u955C\u50CF"], ["x", "\u5DE6\u53F3\u955C\u50CF\uFF08X\uFF09"], ["y", "\u4E0A\u4E0B\u955C\u50CF\uFF08Y\uFF09"], ["xy", "\u53CC\u8F74\u955C\u50CF\uFF08XY\uFF09"]]) {
    const opt = document.createElement("option");
    opt.value = value;
    opt.textContent = text;
    mirrorSelect.appendChild(opt);
  }
  const applyNode = button("\u5E94\u7528\u4FEE\u6539", "btn primary");
  const status = el("p", "studio-status", "");
  const fillNodes = () => {
    nodeSelect.replaceChildren();
    for (const node of state.scene?.nodes || []) {
      const opt = document.createElement("option");
      opt.value = node.id || "";
      opt.textContent = `${node.name || node.id || ""} \xB7 ${node.params?.element || node.kind || ""}`;
      nodeSelect.appendChild(opt);
    }
  };
  const fillFromNode = () => {
    const node = (state.scene?.nodes || []).find((item) => item.id === nodeSelect.value);
    if (!node) return;
    nameInput.value = node.name || "";
    paramsInput.value = JSON.stringify(node.params || {});
    rotationInput.value = String(Number(node.data?.rotation) || 0);
    mirrorSelect.value = String(node.data?.mirror || "");
  };
  nodeSelect.addEventListener("change", fillFromNode);
  applyNode.addEventListener("click", () => {
    const node = (state.scene?.nodes || []).find((item) => item.id === nodeSelect.value);
    if (!node) return;
    try {
      const parsed = JSON.parse(paramsInput.value || "{}");
      const nextData = Object.assign({}, node.data || {}, {
        rotation: Number(rotationInput.value) || 0,
        mirror: mirrorSelect.value || ""
      });
      void (async () => {
        status.textContent = "\u6B63\u5728\u5E94\u7528\u2026";
        try {
          const resp = await jsonRequest(`/api/nodes/${encodeURIComponent(node.id || "")}`, "PATCH", {
            name: nameInput.value,
            params: parsed,
            data: nextData
          });
          if (!resp?.node) throw new Error("\u540E\u7AEF\u672A\u8FD4\u56DE\u4FEE\u6539\u540E\u7684\u8282\u70B9");
          const index = state.scene?.nodes?.findIndex((item) => item.id === node.id) ?? -1;
          if (state.scene?.nodes && index >= 0) state.scene.nodes[index] = resp.node;
          if (state.scene) state.scene.revision = resp.revision ?? (state.scene.revision || 0) + 1;
          status.textContent = "\u5DF2\u5E94\u7528\uFF0C\u9884\u89C8\u5DF2\u5237\u65B0";
          state.needsDraw = true;
          void reload();
        } catch (error) {
          status.textContent = `\u5E94\u7528\u5931\u8D25\uFF1A${error instanceof Error ? error.message : String(error)}`;
        }
      })();
    } catch (error) {
      status.textContent = `\u53C2\u6570 JSON \u65E0\u6548\uFF1A${error instanceof Error ? error.message : String(error)}`;
    }
  });
  const textInput = el("input", "studio-input");
  textInput.placeholder = "\u8F93\u5165\u8981\u6DFB\u52A0\u7684\u6587\u5B57";
  const addText = button("\u6DFB\u52A0\u6587\u5B57", "btn");
  addText.addEventListener("click", () => {
    const text = textInput.value.trim();
    if (!text || !state.scene) return;
    const list = sceneAnnotations();
    list.push({ id: `note-${Date.now()}`, text, x: 40, y: 40 + list.length * 26, size: 18 });
    state.scene.revision = (state.scene.revision || 0) + 1;
    textInput.value = "";
    status.textContent = "\u5DF2\u6DFB\u52A0\u6587\u5B57\u6807\u6CE8";
    void reload();
  });
  panel.append(
    el("h4", null, "\u5668\u4EF6\u7F16\u8F91"),
    nodeSelect,
    el("label", "studio-label", "\u540D\u79F0"),
    nameInput,
    el("label", "studio-label", "\u53C2\u6570 JSON"),
    paramsInput,
    el("label", "studio-label", "\u65CB\u8F6C\uFF08\u5EA6\uFF09"),
    rotationInput,
    el("label", "studio-label", "\u5F15\u811A\u955C\u50CF"),
    mirrorSelect,
    applyNode,
    el("h4", null, "\u6DFB\u52A0\u6587\u5B57"),
    textInput,
    addText,
    status
  );
  root.append(title, help, toolbar, div("schematic-studio-body"), panel);
  root.children[3].append(stage);
  ui.modalCard.className = "modal-card schematic-studio-modal";
  ui.modalCard.replaceChildren(root);
  ui.modal.classList.remove("hidden");
  async function reload() {
    try {
      const svg = await options.preview();
      stage.innerHTML = svg;
      applyScale();
    } catch (error) {
      stage.textContent = `\u9884\u89C8\u5931\u8D25\uFF1A${error instanceof Error ? error.message : String(error)}`;
    }
  }
  fillNodes();
  fillFromNode();
  void reload();
}
export {
  annotateSvg,
  openSchematicStudio,
  sceneAnnotations
};
