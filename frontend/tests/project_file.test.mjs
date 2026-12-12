import test from 'node:test';
import assert from 'node:assert/strict';
import { deflateSync } from 'node:zlib';

const { PROJECT_MAGIC, decodeProjectBytes, isCompressedProject, readProjectFile } = await import('../app/project_file.js');

function compressedBytes(text) {
  const body = deflateSync(Buffer.from(text, 'utf8'));
  const raw = new Uint8Array(PROJECT_MAGIC.length + body.length);
  raw.set(PROJECT_MAGIC, 0);
  raw.set(body, PROJECT_MAGIC.length);
  return raw.buffer;
}

test('decodeProjectBytes 读取普通 JSON 文本', async () => {
  const text = JSON.stringify({ format: 'netlab-project', version: 8 });
  const raw = new TextEncoder().encode(text).buffer;
  assert.equal(isCompressedProject(raw), false);
  assert.equal(await decodeProjectBytes(raw), text);
});

test('decodeProjectBytes 识别并解压桌面 .netlab', async () => {
  const text = JSON.stringify({ format: 'netlab-project', version: 8, name: 'rc' });
  const raw = compressedBytes(text);
  assert.equal(isCompressedProject(raw), true);
  assert.equal(await decodeProjectBytes(raw), text);
});

test('readProjectFile 同时支持普通与压缩文件', async () => {
  const text = '{"ok":true}';
  const plain = new File([text], 'plain.netlab');
  const packed = new File([compressedBytes(text)], 'packed.netlab');
  assert.equal(await readProjectFile(plain), text);
  assert.equal(await readProjectFile(packed), text);
});
