# 构建、打包与发行

> 最后更新：2026-12-06
>
> 本文是 NetLab 发行工程的操作事实源；架构事实见
> [FINAL_ARCHITECTURE.md](architecture/FINAL_ARCHITECTURE.md)，依赖安装见
> [INSTALL.md](../INSTALL.md)。

## 1. 发行物形态

| 形态 | 入口 | 状态 |
| --- | --- | --- |
| Python wheel | `dist/netlab-<version>-py3-none-any.whl` | 已构建并做干净安装自检 |
| 源码运行 | `pip install -e .` 或仓库根目录直接运行 | 已支持 |
| Docker | `Dockerfile` / `docker-compose.yml` | 配置已提供；本机无 Docker，未做镜像构建验证 |
| 桌面打包 | `netlab.spec`（PyInstaller）+ `tools/packaging/netlab.iss` | 已构建；本机通过 selftest/--probe 与静默安装卸载冒烟（2026-12-06） |
| 离线 wheelhouse | `pip download` + `--no-index --find-links` | 已写入离线流程 |

版本以 `netlab/__init__.py::__version__` 为唯一来源，构建时由
`pyproject.toml` 的 `dynamic = ["version"]` 读取。

## 2. PlotKit 依赖（发行前必须解决）

`plotkit>=0.3,<0.4` 是 **必需依赖**，但它不是公共 PyPI 包。发行时二选一：

1. **源码相邻安装（开发/源码发行）**
   ```bash
   pip install -e ../PlotKit
   pip install -e .
   ```
2. **私有 wheelhouse（离线/生产）**
   ```bash
   # 在能构建 PlotKit 的机器上
   python -m pip wheel ../PlotKit -w wheelhouse
   python -m pip wheel . -w wheelhouse
   # 目标机器
   python -m pip install --no-index --find-links wheelhouse "netlab==<version>"
   ```

`netlab/requirements.txt` 无法从公共源解析 PlotKit，已在该文件注释说明；
CI/容器构建把 PlotKit 源码放到构建上下文 `.plotkit-src/`，由 Dockerfile
条件安装。**不要把 wheel 直接上传到没有 PlotKit 来源的索引后声称"可安装"。**

## 3. 构建 wheel

```bash
cd NetlabHome
python -m pip install --upgrade build wheel
python -m pip wheel . --no-deps --no-build-isolation -w dist
```

构建钩子（`setup.py::BuildPy`）会：

- 把仓库根 `frontend/` 复制到 `build_lib/netlab/static/`（只复制运行所需文件，
  排除 `*.ts`、`tests/`、`e2e/`、`scripts/`、`tools/`、`node_modules/`）；
- 把 `extensions/` 复制到 `build_lib/netlab/_bundled/extensions/`；
- `pyproject.toml` 的 `package-data` 声明 `static/**/*`、`_bundled/**/*`、`docs/**/*`。

因此 wheel 安装后：

- HTTP 静态资源从 `site-packages/netlab/static/` 提供；
- 插件根目录解析顺序为 `NETLAB_PLUGIN_DIR` → 仓库 `extensions/plugins` →
  `site-packages/netlab/_bundled/extensions/plugins`；
- 可写插件数据目录解析顺序为 `NETLAB_PLUGIN_DATA_DIR` →
  `extensions/plugin_data` → `~/.netlab/plugin_data`。

## 4. 本次发行验收记录（2026-12-05）

在 Windows + Python 3.13.9 上执行：

```bash
python -m pip wheel . --no-deps --no-build-isolation -w dist
```

结果：

- `dist/netlab-3.20.2-py3-none-any.whl`
- 大小：6,192,020 bytes
- SHA-256：`e733edfca1b6f16746cd769209935957ec5a3599400695d3f60e6b81bbf03722`
- wheel 内条目：721 个
- `netlab/static/index.html`：存在
- `netlab/static/`：123 个文件
- `netlab/_bundled/extensions/plugins/netlab.plotkit/plugin.json`：存在
- `netlab/docs/`：83 个文件

干净环境安装与自检：

```bash
python -m venv --system-site-packages ../NetlabReleaseCheck
../NetlabReleaseCheck/Scripts/python -m pip install --no-deps --force-reinstall dist/netlab-3.20.2-py3-none-any.whl
cd ../NetlabExtras
../NetlabReleaseCheck/Scripts/python ../NetlabHome/tools/healthcheck.py
```

结果 `passed=true`：Python 包 3.20.2、PlotKit 0.3.0、前端静态资源、HTTP
应用（30 routes）、rc_step 计算（fingerprint `37815b94…`，6 components）、
插件扫描（1 个 `netlab.plotkit`）、Runtime 创建全部通过。自检从
`site-packages/netlab/static` 读取前端，证明 wheel 内的静态资源与插件资源可用。

说明：该 venv 使用 `--system-site-packages` 是为了复用本机已安装的 PlotKit；
这是本仓库发行环境的外部必需依赖，不改变 wheel 自身的声明。

## 5. 源码安装

```bash
git clone https://github.com/qgfn106-blip/NetLab.git
cd NetLab/NetlabHome
python -m venv .venv
.venv/Scripts/python -m pip install -e ../PlotKit
.venv/Scripts/python -m pip install -e .
.venv/Scripts/python -m netlab.run
```

开发依赖用 `python -m pip install -r netlab/requirements-dev.txt`（仍先安装 PlotKit）。
启动后浏览器打开 `http://127.0.0.1:8010/`。

## 6. Docker

```bash
# 在 NetlabHome 构建上下文中准备 PlotKit 源码
cp -r ../PlotKit .plotkit-src
docker build -t netlab:3.20.2 .
docker run --rm -p 8010:8010 -v "$PWD/MyProject:/app/MyProject" netlab:3.20.2
```

或 `docker compose up --build`。镜像内启动
`python -m uvicorn netlab.server:app --host 0.0.0.0 --port 8010`。

**未验证项**：本次环境没有 Docker，未执行镜像构建与容器内健康检查；
Dockerfile/docker-compose 只做了静态检查。正式发行前须在 CI 或装有 Docker
的机器上补跑并记录结果。

## 7. 桌面打包（Windows x64，已实测）

技术栈：PyInstaller 6.22.3（onedir）+ pywebview/WebView2 + Inno Setup 6.7.3。
构建机：Windows 11 x64、Python 3.13.9、Node 24.19.0。

### 7.1 构建前端

```bash
cd frontend
npm ci --no-audit --no-fund
npm run build
```

`npm run build` 生成 `frontend/app.js`、`frontend/app/*.js`、`desktop-shim.js`
和主题 CSS；`netlab.spec` 会把 `frontend/` 复制为包内 `netlab/static/`
（排除 `node_modules`、`*.ts`、测试/脚本等文件）。

### 7.2 构建 PyInstaller 目录

```bash
python -m PyInstaller --clean --noconfirm netlab.spec
```

产物为 `dist/netlab/netlab.exe`（本机 31,747,578 字节）和
`dist/netlab/_internal/`；整目录 1,460 个文件、574,267,188 字节。
`netlab.spec` 的关键点：

- `frontend/` → `netlab/static/`；`extensions/` 同时映射到 `extensions/`
  与 `netlab/_bundled/extensions/`，确保 `netlab.plotkit` 在两个插件根下都能被解析；
- 收集 PlotKit/webview/pythonnet 的数据与动态库，但不 `collect_all("plotkit")`，
  避免把可选 Jupyter/pandas/VTK 栈拖进发行包；
- `tools/packaging/netlab_entry.py` 在冻结环境中把 `NETLAB_FRONTEND_DIR`
  指向包内 `netlab/static`，并把 `NETLAB_PLUGIN_DATA_DIR` 指向
  `%USERPROFILE%\.netlab\plugin_data`。

### 7.3 自检

```bash
dist\netlab\netlab.exe --selftest
```

本机结果：退出码 0，输出
`{'url': 'http://127.0.0.1:...', 'status': 200, 'shim_injected': True, 'shim_status': 200}`。

GUI 冒烟：

```bash
dist\netlab\netlab.exe --probe --seconds 15
```

本机结果：退出码 0，`has_bridge=true`、`has_win_ctl=true`、`has_command=true`、
`has_autosave_roundtrip=true`；WebView2 窗口实际创建（约 18 秒后自动关闭）。

### 7.4 构建安装器

```bash
ISCC.exe tools\packaging\netlab.iss
```

产物：`dist\installer\NetLab-Setup-3.20.2-win-x64.exe`（本机 146,906,822 字节）。
脚本要点：固定 AppId（升级保留安装目录）、开始菜单/桌面快捷方式、卸载入口、
`PrivilegesRequired=lowest` 默认按当前用户安装（可选管理员）、LZMA2/max 压缩、
简体中文/英文双语（中文语言文件随仓库放在 `tools/packaging/ChineseSimplified.isl`）。
用户数据 `%APPDATA%\Netlab\NetlabDesktop\window.json`、
`%USERPROFILE%\.netlab\plugin_data` 和用户工程目录均不在 `{app}` 内，卸载不删除。

### 7.5 静默安装/卸载冒烟

```bash
NetLab-Setup-3.20.2-win-x64.exe /VERYSILENT /SUPPRESSMSGBOXES /NORESTART /SP- ^
  /DIR="<临时目录>" /LOG="<安装日志>"
<临时目录>\netlab.exe --selftest
<临时目录>\unins000.exe /VERYSILENT /SUPPRESSMSGBOXES /NORESTART /SP- /LOG="<卸载日志>"
```

本机结果：安装、selftest、卸载均退出 0；安装日志出现
`Installation process succeeded.`；卸载后安装目录、开始菜单和桌面快捷方式均移除。

### 7.6 校验和

`dist/SHA256SUMS` 同时记录安装器与 `dist/netlab/netlab.exe`；
`dist/installer/SHA256SUMS` 记录安装器单独校验。安装器 SHA-256：
`6b4ec55d85c5f01577abd0667ea9d3707208837457deac7b48123950ba770f3a`。

### 7.7 已知限制

- 安装器与主程序未做代码签名，SmartScreen 可能提示未知发布者；
- 本机完成了安装/卸载冒烟，未在全新 Windows 虚拟机做升级覆盖、无 WebView2
  运行时的兜底验证；正式发行前仍需在干净 VM 复核；
- PyInstaller 收集了 Anaconda 科学栈（含 MKL），目录约 548 MiB，安装器压缩后
  约 140 MiB；如后续精简依赖，应重新测量。

## 8. 离线安装与升级

联网机器：

```bash
pip download -d wheelhouse -r netlab/requirements.txt
pip wheel ../PlotKit -w wheelhouse
pip wheel . -w wheelhouse
```

目标机器：

```bash
python -m pip install --no-index --find-links wheelhouse "netlab==<version>"
```

升级：先备份 `MyProject/`，再 `pip install --force-reinstall --no-index --find-links wheelhouse "netlab==<new>"`；
工程文件与 Runtime 快照分别有 `version: 8` 与 `netlab-runtime-snapshot-file/1` 的兼容/迁移策略，见
[FINAL_ARCHITECTURE.md](architecture/FINAL_ARCHITECTURE.md) 的持久化章节。

卸载：`pip uninstall netlab`。用户工程与插件数据在 `MyProject/`、
`extensions/plugin_data/` 或 `~/.netlab/plugin_data/`，卸载 Python 包不会删除这些目录。
