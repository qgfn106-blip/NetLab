import { ENDPOINTS } from "./endpoints.js";
import { api, jsonRequest } from "./net.js";
import { projectDownloadText } from "./project.js";
import { toast } from "./desktop.js";
function snapshotFileName() {
  const now = /* @__PURE__ */ new Date();
  const pad = (value) => String(value).padStart(2, "0");
  return `runtime-snapshot-${now.getFullYear()}${pad(now.getMonth() + 1)}${pad(now.getDate())}-${pad(now.getHours())}${pad(now.getMinutes())}${pad(now.getSeconds())}.json`;
}
function messageOf(error) {
  return error instanceof Error ? error.message : String(error);
}
async function openRuntimeSnapshotSave() {
  try {
    const response = await api(ENDPOINTS.runtimeSnapshot, { timeoutMs: 6e4 });
    const payload = { format: response.format, snapshot: response.snapshot };
    projectDownloadText(JSON.stringify(payload, null, 2), snapshotFileName());
    toast("\u8FD0\u884C\u6001\u5FEB\u7167\u5DF2\u5BFC\u51FA\uFF1B\u5BFC\u5165\u65F6\u9700\u6A21\u578B\u3001\u7F16\u8BD1\u4E0E\u573A\u666F\u6307\u7EB9\u4E00\u81F4", "ok", 3600);
  } catch (error) {
    toast(`\u5BFC\u51FA\u8FD0\u884C\u6001\u5FEB\u7167\u5931\u8D25\uFF1A${messageOf(error)}`, "error", 5e3);
  }
}
async function openRuntimeSnapshotRestore(onRestored) {
  const input = document.createElement("input");
  input.type = "file";
  input.accept = ".json,application/json";
  input.addEventListener("change", () => {
    void (async () => {
      const file = input.files && input.files[0];
      if (!file) return;
      let payload;
      try {
        payload = JSON.parse(await file.text());
      } catch {
        toast("\u8FD0\u884C\u6001\u5FEB\u7167\u4E0D\u662F\u5408\u6CD5 JSON", "error", 5e3);
        return;
      }
      try {
        await jsonRequest(ENDPOINTS.runtimeSnapshotRestore, "POST", payload);
        toast("\u8FD0\u884C\u6001\u5FEB\u7167\u5DF2\u6062\u590D", "ok", 2600);
        await onRestored?.();
      } catch (error) {
        toast(`\u6062\u590D\u8FD0\u884C\u6001\u5FEB\u7167\u5931\u8D25\uFF1A${messageOf(error)}`, "error", 6e3);
      }
    })();
  });
  input.click();
}
export {
  openRuntimeSnapshotRestore,
  openRuntimeSnapshotSave
};
