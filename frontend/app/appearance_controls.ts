// 外观设置与遥测质量（S5-40 从 app.ts 迁出）
import { CANVAS_DARK, CANVAS_LIGHT } from '../theme.tokens.js';
import { ACCENT_SWATCHES, PREF_DEFAULTS, applyAppearance, setPref, syncPrefControls, writePrefCache } from './appearance.js';
import { api, jsonRequest } from './net.js';
import { button } from './ui.js';
import { chartPalette, themeKey } from './theme.js';
import { markProjectDirty } from './project.js';
import { requestDraw } from './canvas_render.js';
import { $, $$ } from './dom.js';
import { state, ui } from './state.js';
import { toast } from './desktop.js';

let appearanceControlActions = {
  openIroColorPopover: (_anchor: HTMLElement, _value: string, _onChange: (value: string) => void): void => {},
};

export function setAppearanceControlActions(actions: {
  openIroColorPopover: (anchor: HTMLElement, value: string, onChange: (value: string) => void) => void;
}): void {
  appearanceControlActions = actions;
}

export function initAppearanceControls() {
    $('#segTheme')?.addEventListener('click', (event: MouseEvent) => {
      const target = (event.target! as Element).closest('button[data-value]') as HTMLElement | null;
      if (target) void setPref('theme', target.dataset.value);
    });
    $('#segMotion')?.addEventListener('click', (event: MouseEvent) => {
      const target = (event.target! as Element).closest('button[data-value]') as HTMLElement | null;
      if (target) void setPref('motion', target.dataset.value);
    });
    $('#segPerf')?.addEventListener('click', (event: MouseEvent) => {
      const target = (event.target! as Element).closest('button[data-value]') as HTMLElement | null;
      if (target) void setPref('perf', target.dataset.value);
    });
    $('#segInfoBar')?.addEventListener('click', (event: MouseEvent) => {
      const target = (event.target! as Element).closest('button[data-value]') as HTMLElement | null;
      if (!target) return;
      state.prefs.infobar = target.dataset.value !== 'off';
      applyAppearance();
    });
    const bindDrawingSeg = (id: string, apply: (value: string) => void) => {
      $(id)?.addEventListener('click', (event: MouseEvent) => {
        const target = (event.target! as Element).closest('button[data-value]') as HTMLElement | null;
        if (!target) return;
        apply(String(target.dataset.value || ''));
        markProjectDirty();
        requestDraw();
        syncPrefControls();
      });
    };
    bindDrawingSeg('#segSheet', (value) => { state.ui.drawingSheet = value; });
    bindDrawingSeg('#segDrawLabels', (value) => { state.ui.drawingLabels = value === 'on'; });
    bindDrawingSeg('#segDrawPage', (value) => { state.ui.drawingPage = Math.max(1, Math.min(9, Number(value) || 1)); });
    $('#segAutosave')?.addEventListener('click', (event: MouseEvent) => {
      const target = (event.target! as Element).closest('button[data-value]') as HTMLElement | null;
      if (!target) return;
      void saveAutosaveSetting({ autosave_enabled: target.dataset.value === 'on' });
    });
    $('#selAutosaveInterval')?.addEventListener('change', () => {
      const seconds = Number(($('#selAutosaveInterval') as HTMLInputElement).value);
      if (Number.isFinite(seconds)) void saveAutosaveSetting({ autosave_interval_seconds: seconds });
    });

    // 统一映射比例（图网络 → 画布 / 绘图工作室）
    $('#segMapScale')?.addEventListener('click', (event: MouseEvent) => {
      const btn = (event.target as Element | null)?.closest('button[data-value]') as HTMLElement | null;
      if (!btn) return;
      const val = Number(btn.dataset.value);
      if (!Number.isFinite(val) || val <= 0) return;
      void setPref('mapScale', val);
      toast(`图网络映射比例已设为 ${val}×`, 'ok', 1800);
    });

    // 节点外观、元件库外形、引脚尺寸
    $('#segNodeShape')?.addEventListener('click', (event: MouseEvent) => {
      const btn = (event.target as Element | null)?.closest('button[data-value]') as HTMLElement | null;
      if (!btn || !state.ui) return;
      state.ui.nodeStyle = btn.dataset.value!;
      const stBtn = $('#stNodeStyle');
      if (stBtn) stBtn.textContent = btn.dataset.value === 'dot' ? '节点·点' : btn.dataset.value === 'box' ? '节点·框' : '节点·圆';
      syncPrefControls();
      requestDraw();
    });
    $('#segSymbolStyle')?.addEventListener('click', (event: MouseEvent) => {
      const btn = (event.target as Element | null)?.closest('button[data-value]') as HTMLElement | null;
      if (!btn) return;
      void setPref('symbolStyle', btn.dataset.value || 'gb');
    });
    const pinRange = $('#rngPinSize') as HTMLInputElement | null;
    if (pinRange) {
      pinRange.addEventListener('input', () => {
        const val = Number(pinRange.value);
        const lbl = $('#rngPinSizeVal');
        if (lbl) lbl.textContent = String(val);
        state.prefs.pinSize = val;
        requestDraw();
      });
      pinRange.addEventListener('change', () => {
        void setPref('pinSize', Number(pinRange.value));
      });
    }

    // 画布与网格设置联动状态栏开关
    $('#selGridSpacing')?.addEventListener('change', () => {
      const sel = $('#selGridSpacing') as HTMLInputElement | null;
      if (!sel || !state.ui) return;
      state.ui.grid = Math.max(5, Math.min(80, Number(sel.value) || 20));
      requestDraw();
      toast(`网格间距已调整为 ${state.ui.grid} px`, 'ok', 1600);
    });
    $('#selGridSubdiv')?.addEventListener('change', () => {
      const sel = $('#selGridSubdiv') as HTMLInputElement | null;
      if (!sel || !state.ui) return;
      state.ui.gridSubdivisions = Math.max(1, Math.min(20, Number(sel.value) || 2));
      requestDraw();
    });
    $('#btnSetGridToggle')?.addEventListener('click', () => { ($('#stGrid') as HTMLButtonElement | null)?.click(); });
    $('#btnSetSnapToggle')?.addEventListener('click', () => { ($('#stSnap') as HTMLButtonElement | null)?.click(); });
    $('#btnSetSnapMarkToggle')?.addEventListener('click', () => { ($('#stSnapMark') as HTMLButtonElement | null)?.click(); });
    $('#btnSetOrthoToggle')?.addEventListener('click', () => { ($('#stOrtho') as HTMLButtonElement | null)?.click(); });

    // 最大历史备份保留个数 & 每日归档保留天数
    $('#inpAutosaveKeepRecent')?.addEventListener('change', () => {
      const inp = $('#inpAutosaveKeepRecent') as HTMLInputElement | null;
      const keep = Math.max(1, Math.min(200, Math.round(Number(inp?.value) || 10)));
      if (inp) inp.value = String(keep);
      state.project.autosaveKeepRecent = keep;
      void saveAutosaveSetting({ autosave_keep_recent: keep });
    });
    $('#inpAutosaveKeepDaily')?.addEventListener('change', () => {
      const inp = $('#inpAutosaveKeepDaily') as HTMLInputElement | null;
      const daily = Math.max(0, Math.min(30, Math.round(Number(inp?.value) || 0)));
      if (inp) inp.value = String(daily);
      state.project.autosaveKeepDaily = daily;
      void saveAutosaveSetting({ autosave_keep_daily: daily });
    });

    // 历史自动备份浏览器（渲染 / 刷新 / 立即创建 / 恢复 / 删除）
    const renderBackupHistory = async () => {
      const host = $('#backupHistoryList');
      if (!host) return;
      host.innerHTML = '<div class="backup-empty">正在加载历史备份…</div>';
      const mod = await import('./project.js');
      const items = await mod.listAutosaveBackups();
      host.innerHTML = '';
      if (!items.length) {
        host.innerHTML = '<div class="backup-empty">暂无历史自动备份</div>';
        return;
      }
      for (const item of items) {
        const row = document.createElement('div');
        row.className = 'backup-history-row';
        const meta = document.createElement('div');
        meta.className = 'backup-history-meta';
        const nm = document.createElement('span');
        nm.className = 'backup-history-name';
        nm.textContent = item.name;
        const tm = document.createElement('span');
        tm.className = 'backup-history-time';
        const kb = item.size > 0 ? ` · ${(item.size / 1024).toFixed(1)} KB` : '';
        const src = item.source === 'workspace' ? '工程快照' : '本地备份';
        tm.textContent = `${item.created.replace('T', ' ').slice(0, 19)} · ${src}${kb}`;
        meta.append(nm, tm);
        const actions = document.createElement('div');
        actions.className = 'backup-history-actions';
        const btnRestore = document.createElement('button');
        btnRestore.type = 'button';
        btnRestore.className = 'btn tiny primary';
        btnRestore.textContent = '恢复';
        btnRestore.addEventListener('click', async () => {
          await mod.restoreAutosaveBackup(item);
        });
        const btnDel = document.createElement('button');
        btnDel.type = 'button';
        btnDel.className = 'btn tiny';
        btnDel.textContent = '删除';
        btnDel.addEventListener('click', async () => {
          const ok = await mod.deleteAutosaveBackup(item);
          if (ok) void renderBackupHistory();
        });
        actions.append(btnRestore, btnDel);
        row.append(meta, actions);
        host.appendChild(row);
      }
    };
    $('#btnRefreshBackups')?.addEventListener('click', () => { void renderBackupHistory(); });
    $('#btnCreateBackupNow')?.addEventListener('click', async () => {
      const mod = await import('./project.js');
      if (await mod.createManualBackup('手动备份')) void renderBackupHistory();
    });

    // P-A4：字号 / 密度 / 圆角 / 线条 / 画布配色 —— 通用分段控件绑定
    const bindAppearSeg = (id: string, key: string, numeric: boolean) => {
      $(id)?.addEventListener('click', (event: MouseEvent) => {
        const target = (event.target! as Element).closest('button[data-value]') as HTMLElement | null;
        if (!target) return;
        const raw = String(target.dataset.value || '');
        void setPref(key, numeric ? Number(raw) : raw);
      });
    };
    bindAppearSeg('#segFont', 'fontScale', true);
    bindAppearSeg('#segDensity', 'density', false);
    bindAppearSeg('#segRadius', 'radius', true);
    bindAppearSeg('#segLine', 'lineWidth', true);
    bindAppearSeg('#segChart', 'chartPalette', false);
    // 数值精度 / 显示有效位数：工程级设置（随工程保存，不写全局偏好）
    const paintNumeric = () => {
      const seg = $('#segNumPrec');
      if (seg) seg.querySelectorAll('button[data-value]').forEach((node) => node.classList.toggle('active', (node as HTMLElement).dataset.value === (state.prefs.numericPrecision === 'standard' ? 'standard' : 'exact')));
      const inp = $('#inpNumDigits') as HTMLInputElement | null;
      if (inp) inp.value = String(state.prefs.numericDigits ?? 6);
    };
    (window as any).__paintNumeric = paintNumeric;
    $('#segNumPrec')?.addEventListener('click', (event: MouseEvent) => {
      const target = (event.target! as Element).closest('button[data-value]') as HTMLElement | null;
      if (!target) return;
      state.prefs.numericPrecision = target.dataset.value === 'standard' ? 'standard' : 'exact';
      void jsonRequest('/api/numeric-precision', 'POST', { mode: state.prefs.numericPrecision }).catch(() => {});
      markProjectDirty();
      paintNumeric();
      requestDraw();
    });
    $('#inpNumDigits')?.addEventListener('change', () => {
      const inp = $('#inpNumDigits') as HTMLInputElement;
      const n = Math.max(3, Math.min(17, Math.round(Number(inp.value) || 6)));
      inp.value = String(n);
      state.prefs.numericDigits = n;
      markProjectDirty();
      paintNumeric();
    });
    paintNumeric();

    // 5) 明暗强度微调（纸面/表面）：拖动实时应用，结束落盘
    $('#rngTone')?.addEventListener('input', () => {
      const input = $('#rngTone') as HTMLInputElement;
      state.prefs.surfaceTone = Number(input.value) || 0;
      applyAppearance();
      const toneLabel = $('#rngToneVal');
      const tone = Number(state.prefs.surfaceTone);
      if (toneLabel) toneLabel.textContent = tone === 0 ? '0' : (tone > 0 ? `+${tone.toFixed(2)}` : tone.toFixed(2));
    });
    $('#rngTone')?.addEventListener('change', () => { writePrefCache(); });

    const swatches = $('#accentSwatches');
    if (swatches) {
      for (const value of ACCENT_SWATCHES) {
        const node = button(value ? '' : 'A', 'swatch', () => {
          // 浅色与深色各自记忆：浅色写 accent（后端），深色写 accentDark（本地）
          if (themeKey() === 'dark') void setPref('accentDark', value);
          else void setPref('accent', value);
        });
        node.dataset.value = value;
        node.title = value ? `强调色 ${value}` : '默认强调色（跟随主题）';
        if (!value) node.classList.add('default');
        node.style.background = value || 'linear-gradient(135deg, #9b7247 50%, #eae5e1 50%)';
        node.dataset.swatch = value || 'default';
        swatches.appendChild(node);
      }
      // 2) 自定义强调色（iro 取色器，浅深各记）
      const custom = button('', 'swatch swatch-custom');
      custom.dataset.value = '__custom__';
      custom.title = '自定义强调色';
      custom.addEventListener('click', () => {
        const dark = themeKey() === 'dark';
        const current = (dark ? state.prefs.accentDark : state.prefs.accent) || '';
        const seed = current || (dark ? CANVAS_DARK.accent : CANVAS_LIGHT.accent);
        appearanceControlActions.openIroColorPopover(custom, seed, (hex: string) => {
          if (dark) void setPref('accentDark', hex);
          else void setPref('accent', hex);
        });
      });
      swatches.appendChild(custom);
    }

    // 恢复默认（外观 9 项回默认 = 当前外观）
    $('#btnResetAppearance')?.addEventListener('click', () => void resetAppearance());

    window.matchMedia('(prefers-color-scheme: dark)').addEventListener('change', () => {
      if ((state.prefs.theme || 'system') === 'system') applyAppearance();
    });
  }

  // P-A4：恢复默认（把外观 9 项偏好回退到默认值；默认=当前外观，不改则无视觉变化）。
  // 新增 6 项只存 localStorage（writePrefCache）；现有 5 项同步回后端 settings.json。
export async function resetAppearance() {
    state.prefs = { ...state.prefs, ...PREF_DEFAULTS };
    applyAppearance();
    try {
      const response = await jsonRequest('/api/settings', 'PATCH', {
        theme: PREF_DEFAULTS.theme,
        ui_motion: PREF_DEFAULTS.motion,
        ui_perf: PREF_DEFAULTS.perf,
        ui_accent: PREF_DEFAULTS.accent,
      });
      state.settings = response.settings || state.settings;
      toast('外观已恢复默认', 'ok', 2000);
    } catch (error) {
      toast(`外观已恢复默认（本地）；后端未同步：${(error as Error).message}`, 'warn', 3200);
    }
  }

export async function saveAutosaveSetting(patch: Record<string, unknown>) {
    state.project.autosave = (patch.autosave_enabled !== undefined ? patch.autosave_enabled : state.project.autosave) as boolean;
    if (patch.autosave_interval_seconds) state.project.autosaveInterval = (patch.autosave_interval_seconds as number) * 1000;
    syncPrefControls();
    try {
      const response = await jsonRequest('/api/settings', 'PATCH', patch);
      state.settings = response.settings || state.settings;
      toast(patch.autosave_enabled === false ? '自动保存已关闭' : patch.autosave_enabled ? '自动保存已开启' : '快照间隔已更新', 'ok', 2000);
    } catch (error) {
      toast(`设置保存失败：${(error as Error).message}`, 'error', 3600);
    }
  }

  // ---- 设置窗（非模态内部浮窗） ---------------------------------------------
  export type TelemetryQuality = {
    sample_dt?: number | null;
    quant_bits?: number | null;
    interp_error_bound?: number | null;
    interp_error_bound_method?: string | null;
    fifo_depth?: number | null;
    delay_bound?: number | null;
    delay_bound_method?: string | null;
    assumptions?: string[];
    sim_time?: number;
    steps?: number;
    running?: boolean;
  };

export function formatQualityNumber(value: number | null | undefined, unit = ''): string {
    if (value === null || value === undefined) return '—';
    if (!Number.isFinite(value)) return String(value);
    return `${value.toLocaleString('zh-CN', { maximumFractionDigits: 6 })}${unit}`;
  }

export function setQualityText(selector: string, text: string) {
    const node = $(selector);
    if (node) node.textContent = text;
  }

export async function refreshTelemetryQuality() {
    const status = $('#diagStatus');
    if (status) status.textContent = '读取中…';
    try {
      const payload = await api('/api/diagnostics/telemetry');
      const quality = (payload?.telemetry || {}) as TelemetryQuality;
      const assumptions = (quality.assumptions || []).filter((item) => item.trim().length > 0);
      const missing: string[] = [];
      if (quality.sample_dt === null || quality.sample_dt === undefined) missing.push('sample_dt');
      // quant_bits=None 表示"当前链路未启用量化"，是合法状态，不算缺失。
      if (quality.interp_error_bound === null || quality.interp_error_bound === undefined) missing.push('interp_error_bound');
      if (quality.delay_bound === null || quality.delay_bound === undefined) missing.push('delay_bound');
      setQualityText('#diagSampleDt', formatQualityNumber(quality.sample_dt, ' s'));
      setQualityText(
        '#diagQuantBits',
        quality.quant_bits === null || quality.quant_bits === undefined ? '未启用量化' : `${quality.quant_bits} bit`,
      );
      setQualityText(
        '#diagInterpBound',
        quality.interp_error_bound === null || quality.interp_error_bound === undefined
          ? '未声明'
          : `${formatQualityNumber(quality.interp_error_bound)}${quality.interp_error_bound_method ? `（${quality.interp_error_bound_method}）` : ''}`,
      );
      setQualityText('#diagFifoDepth', formatQualityNumber(quality.fifo_depth, ' 帧'));
      setQualityText(
        '#diagDelayBound',
        quality.delay_bound === null || quality.delay_bound === undefined
          ? '未声明'
          : `${formatQualityNumber(quality.delay_bound, ' s')}${quality.delay_bound_method ? `（${quality.delay_bound_method}）` : ''}`,
      );
      setQualityText('#diagAssumptions', assumptions.length ? `假设：${assumptions.join('；')}` : '假设：—');
      if (status) {
        status.textContent = missing.length ? `不完整：缺少 ${missing.join('、')}` : '完整（可用）';
        status.dataset.state = missing.length ? 'partial' : 'ok';
      }
    } catch (error) {
      if (status) {
        status.textContent = `读取失败：${(error as Error).message}`;
        status.dataset.state = 'error';
      }
    }
  }
