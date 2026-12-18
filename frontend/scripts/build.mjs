// 统一前端构建入口：自动收集 app/*.ts，避免每轮改 package.json。
// 纯类型模块（如 app/types.ts）编译结果为空，不生成 .js，也不进入漂移门。
import { build } from 'esbuild';
import { readFileSync, readdirSync, rmSync, writeFileSync } from 'node:fs';
import path from 'node:path';
import { GB_SYMBOL_MODULE, renderGbSymbolsModule } from './gen_gb_symbols.mjs';

const root = process.cwd();
// M1：gb_symbols_data.ts 必须与后端 gb.json 同源；不一致直接拒绝构建。
if (readFileSync(GB_SYMBOL_MODULE, 'utf8') !== renderGbSymbolsModule().source) {
  throw new Error('app/gb_symbols_data.ts 与 gb.json 不一致，请先运行：npm run gen:symbols');
}
// D-2 / N-21：版本唯一来源是 netlab/__init__.py；构建时注入 __NETLAB_BUILD__。
const versionSource = readFileSync(path.join(root, '..', 'netlab', '__init__.py'), 'utf8');
const versionMatch = versionSource.match(/^__version__\s*=\s*"([^"]+)"/m);
if (!versionMatch) throw new Error('netlab/__init__.py 缺少 __version__');
const version = versionMatch[1];
const define = { __NETLAB_BUILD__: JSON.stringify(version) };
const appDir = path.join(root, 'app');
const appEntries = readdirSync(appDir)
  .filter((name) => name.endsWith('.ts') && !name.endsWith('.d.ts'))
  .sort()
  .map((name) => `app/${name}`);

const entries = ['app.ts', 'app.utils.ts', 'theme.tokens.ts', ...appEntries];

function runtimeText(text) {
  return text
    .replace(/\/\*[\s\S]*?\*\//g, '')
    .replace(/^\s*\/\/.*$/gm, '')
    .replace(/export\s*\{\s*\}\s*;?/g, '')
    .trim();
}

for (const entry of entries) {
  const result = await build({
    entryPoints: [entry],
    outdir: root,
    outbase: root,
    format: 'esm',
    target: 'es2020',
    logLevel: 'warning',
    write: false,
    define,
  });
  const out = result.outputFiles[0];
  if (!runtimeText(out.text)) {
    rmSync(out.path, { force: true });
    continue;
  }
  writeFileSync(out.path, out.text);
}

await build({
  entryPoints: ['desktop-shim.ts'],
  outfile: path.join(root, 'desktop-shim.js'),
  format: 'iife',
  target: 'es2020',
  logLevel: 'warning',
  define,
});
