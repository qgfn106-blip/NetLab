// 导出请求的纯函数层：选项类型、默认值、范围校验与 /api/export/schematic 查询串。
// 弹窗、预览与最终导出都从这里取参数，保证「预览 = 所见即所得」使用同一接口同一参数。
// 不依赖 DOM，可在 Node 单测里直接导入。

export type ExportStyle = 'follow-project' | 'gb' | 'classic';
export type ExportMode = 'schematic' | 'scene-data';
export type ExportFormat = 'svg' | 'json';
export type ExportDestination = 'desktop-save-dialog' | 'browser-download';
export type ExportRoute = 'orthogonal' | 'free';
export type ResolvedExportStyle = 'gb' | 'classic';

export interface ExportChoice {
  renderer: 'schemdraw';
  style: ExportStyle;
  mode: ExportMode;
  format: ExportFormat;
  destination: ExportDestination;
  /** 导线走线：正交绕障（orthogonal）或端点直连（free）。 */
  route: ExportRoute;
  /** 是否在原理图上显示元件参数值。 */
  includeValues: boolean;
  /** 图纸留白（世界单位，0–120）。 */
  margin: number;
  /** 整图输出倍率（0.25–4）。 */
  scale: number;
  /** 标题（导出文件头部的工程名）。 */
  title: string;
  /** 副标题（网络名）。 */
  subtitle: string;
}

export interface ExportContext {
  projectStyle: ResolvedExportStyle;
  projectName: string;
  networkName: string;
}

export const EXPORT_MARGIN = { min: 0, max: 120, step: 1, initial: 18 } as const;
export const EXPORT_SCALE = { min: 0.25, max: 4, step: 0.05, initial: 1 } as const;
/** 预览请求携带的标记头；最终导出不带，便于 E2E 与日志区分两者。 */
export const EXPORT_PREVIEW_HEADER = 'X-Netlab-Preview';

export function clampMargin(value: number): number {
  if (!Number.isFinite(value)) return EXPORT_MARGIN.initial;
  const clamped = Math.min(EXPORT_MARGIN.max, Math.max(EXPORT_MARGIN.min, value));
  return Math.round(clamped * 10) / 10;
}

export function clampScale(value: number): number {
  if (!Number.isFinite(value)) return EXPORT_SCALE.initial;
  const clamped = Math.min(EXPORT_SCALE.max, Math.max(EXPORT_SCALE.min, value));
  return Math.round(clamped * 100) / 100;
}

export function formatForMode(mode: ExportMode): ExportFormat {
  return mode === 'scene-data' ? 'json' : 'svg';
}

/** 「跟随工程」按工程当前符号风格解析成 gb 或 classic。 */
export function resolvedExportStyle(
  style: ExportStyle,
  context: Pick<ExportContext, 'projectStyle'>,
): ResolvedExportStyle {
  return style === 'follow-project' ? context.projectStyle : style;
}

export function defaultExportChoice(
  context: ExportContext,
  mode: ExportMode = 'schematic',
  desktopAvailable = false,
): ExportChoice {
  return {
    renderer: 'schemdraw',
    style: 'follow-project',
    mode,
    format: formatForMode(mode),
    destination: desktopAvailable ? 'desktop-save-dialog' : 'browser-download',
    route: 'orthogonal',
    includeValues: true,
    margin: EXPORT_MARGIN.initial,
    scale: EXPORT_SCALE.initial,
    title: context.projectName,
    subtitle: context.networkName,
  };
}

/** 构造原理图导出/预览共用的查询串；顺序固定，便于测试与日志比对。 */
export function schematicExportQuery(choice: ExportChoice, context: ExportContext): string {
  const params = new URLSearchParams();
  params.set('name', choice.title.trim());
  params.set('network', choice.subtitle.trim());
  params.set('style', resolvedExportStyle(choice.style, context));
  params.set('route', choice.route === 'free' ? 'free' : 'orthogonal');
  params.set('values', choice.includeValues ? 'true' : 'false');
  params.set('margin', String(clampMargin(choice.margin)));
  params.set('scale', String(clampScale(choice.scale)));
  return params.toString();
}

export function schematicExportUrl(choice: ExportChoice, context: ExportContext): string {
  return `/api/export/schematic?${schematicExportQuery(choice, context)}`;
}
