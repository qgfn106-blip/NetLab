const EXPORT_MARGIN = { min: 0, max: 120, step: 1, initial: 18 };
const EXPORT_SCALE = { min: 0.25, max: 4, step: 0.05, initial: 1 };
const EXPORT_PREVIEW_HEADER = "X-Netlab-Preview";
function clampMargin(value) {
  if (!Number.isFinite(value)) return EXPORT_MARGIN.initial;
  const clamped = Math.min(EXPORT_MARGIN.max, Math.max(EXPORT_MARGIN.min, value));
  return Math.round(clamped * 10) / 10;
}
function clampScale(value) {
  if (!Number.isFinite(value)) return EXPORT_SCALE.initial;
  const clamped = Math.min(EXPORT_SCALE.max, Math.max(EXPORT_SCALE.min, value));
  return Math.round(clamped * 100) / 100;
}
function formatForMode(mode) {
  return mode === "scene-data" ? "json" : "svg";
}
function resolvedExportStyle(style, context) {
  return style === "follow-project" ? context.projectStyle : style;
}
function defaultExportChoice(context, mode = "schematic", desktopAvailable = false) {
  return {
    renderer: "schemdraw",
    style: "follow-project",
    mode,
    format: formatForMode(mode),
    destination: desktopAvailable ? "desktop-save-dialog" : "browser-download",
    route: "orthogonal",
    includeValues: true,
    margin: EXPORT_MARGIN.initial,
    scale: EXPORT_SCALE.initial,
    title: context.projectName,
    subtitle: context.networkName
  };
}
function schematicExportQuery(choice, context) {
  const params = new URLSearchParams();
  params.set("name", choice.title.trim());
  params.set("network", choice.subtitle.trim());
  params.set("style", resolvedExportStyle(choice.style, context));
  params.set("route", choice.route === "free" ? "free" : "orthogonal");
  params.set("values", choice.includeValues ? "true" : "false");
  params.set("margin", String(clampMargin(choice.margin)));
  params.set("scale", String(clampScale(choice.scale)));
  return params.toString();
}
function schematicExportUrl(choice, context) {
  return `/api/export/schematic?${schematicExportQuery(choice, context)}`;
}
export {
  EXPORT_MARGIN,
  EXPORT_PREVIEW_HEADER,
  EXPORT_SCALE,
  clampMargin,
  clampScale,
  defaultExportChoice,
  formatForMode,
  resolvedExportStyle,
  schematicExportQuery,
  schematicExportUrl
};
