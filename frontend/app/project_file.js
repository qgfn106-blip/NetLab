const PROJECT_MAGIC = new Uint8Array([31, 78, 76, 65, 66, 1]);
function isCompressedProject(raw) {
  if (raw.byteLength < PROJECT_MAGIC.length) return false;
  const head = new Uint8Array(raw, 0, PROJECT_MAGIC.length);
  return PROJECT_MAGIC.every((byte, index) => head[index] === byte);
}
async function decodeProjectBytes(raw) {
  if (!isCompressedProject(raw)) return new TextDecoder().decode(raw);
  if (typeof DecompressionStream === "undefined") {
    throw new Error("\u5F53\u524D\u6D4F\u89C8\u5668\u4E0D\u652F\u6301\u89E3\u538B .netlab \u5DE5\u7A0B\uFF0C\u8BF7\u4F7F\u7528\u684C\u9762\u7248\u6253\u5F00");
  }
  const stream = new Blob([raw.slice(PROJECT_MAGIC.length)]).stream().pipeThrough(new DecompressionStream("deflate"));
  return new TextDecoder().decode(await new Response(stream).arrayBuffer());
}
async function readProjectFile(file) {
  return decodeProjectBytes(await file.arrayBuffer());
}
export {
  PROJECT_MAGIC,
  decodeProjectBytes,
  isCompressedProject,
  readProjectFile
};
