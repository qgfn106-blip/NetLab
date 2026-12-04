// 运行态快照：RuntimeSnapshot 的桌面导出/导入入口。
// 与工程文件解耦：失败由后端按模型/编译/场景指纹拒绝，不在前端做近似校验。
import { ENDPOINTS } from './endpoints.js';
import { api, jsonRequest } from './net.js';
import { projectDownloadText } from './project.js';
import { toast } from './desktop.js';

type RuntimeSnapshotFile = {
  format?: string;
  snapshot?: unknown;
  sim?: unknown;
};

function snapshotFileName(): string {
  const now = new Date();
  const pad = (value: number): string => String(value).padStart(2, '0');
  return `runtime-snapshot-${now.getFullYear()}${pad(now.getMonth() + 1)}${pad(now.getDate())}-${pad(now.getHours())}${pad(now.getMinutes())}${pad(now.getSeconds())}.json`;
}

function messageOf(error: unknown): string {
  return error instanceof Error ? error.message : String(error);
}

export async function openRuntimeSnapshotSave(): Promise<void> {
  try {
    const response = (await api(ENDPOINTS.runtimeSnapshot, { timeoutMs: 60000 })) as RuntimeSnapshotFile;
    const payload = { format: response.format, snapshot: response.snapshot };
    projectDownloadText(JSON.stringify(payload, null, 2), snapshotFileName());
    toast('运行态快照已导出；导入时需模型、编译与场景指纹一致', 'ok', 3600);
  } catch (error) {
    toast(`导出运行态快照失败：${messageOf(error)}`, 'error', 5000);
  }
}

export async function openRuntimeSnapshotRestore(onRestored?: () => void | Promise<void>): Promise<void> {
  const input = document.createElement('input');
  input.type = 'file';
  input.accept = '.json,application/json';
  input.addEventListener('change', () => {
    void (async () => {
      const file = input.files && input.files[0];
      if (!file) return;
      let payload: unknown;
      try {
        payload = JSON.parse(await file.text());
      } catch {
        toast('运行态快照不是合法 JSON', 'error', 5000);
        return;
      }
      try {
        await jsonRequest(ENDPOINTS.runtimeSnapshotRestore, 'POST', payload);
        toast('运行态快照已恢复', 'ok', 2600);
        await onRestored?.();
      } catch (error) {
        toast(`恢复运行态快照失败：${messageOf(error)}`, 'error', 6000);
      }
    })();
  });
  input.click();
}
