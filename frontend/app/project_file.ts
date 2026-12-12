/** 桌面端 .netlab 为 PROJECT_MAGIC + zlib 压缩；浏览器打开时必须先识别并解压。 */
export const PROJECT_MAGIC = new Uint8Array([0x1f, 0x4e, 0x4c, 0x41, 0x42, 0x01]);

export function isCompressedProject(raw: ArrayBuffer): boolean {
  if (raw.byteLength < PROJECT_MAGIC.length) return false;
  const head = new Uint8Array(raw, 0, PROJECT_MAGIC.length);
  return PROJECT_MAGIC.every((byte, index) => head[index] === byte);
}

export async function decodeProjectBytes(raw: ArrayBuffer): Promise<string> {
  if (!isCompressedProject(raw)) return new TextDecoder().decode(raw);
  if (typeof DecompressionStream === 'undefined') {
    throw new Error('当前浏览器不支持解压 .netlab 工程，请使用桌面版打开');
  }
  const stream = new Blob([raw.slice(PROJECT_MAGIC.length)])
    .stream()
    .pipeThrough(new DecompressionStream('deflate'));
  return new TextDecoder().decode(await new Response(stream).arrayBuffer());
}

export async function readProjectFile(file: File): Promise<string> {
  return decodeProjectBytes(await file.arrayBuffer());
}
