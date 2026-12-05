# 安装与部署

> 最后更新：2026-12-05
>
> 本文面向使用者与部署人员；发行工程细节（wheel 构建、Docker、桌面打包、离线 wheelhouse）见
> [docs/BUILD_AND_PACKAGING.md](docs/BUILD_AND_PACKAGING.md)。

NetLab 是纯本地 Web 应用：启动一个 Python 进程，用浏览器打开
`http://127.0.0.1:8010/` 即可。运行时不依赖云服务或外网资源；只有安装阶段需要网络
（或预先准备的 wheelhouse）。

## 1. 环境要求

| 项目 | 要求 |
| --- | --- |
| Python | 3.11 及以上（开发与验证覆盖 3.11 / 3.12 / 3.13） |
| 操作系统 | Windows 10/11、macOS、Linux |
| 浏览器 | Chrome / Edge / Firefox 等现代浏览器（Canvas 2D + ES2020） |
| 必需依赖 | `fastapi`、`uvicorn`、`numpy`、`scipy`、`plotkit>=0.3,<0.4` |
| 桌面版可选 | `pywebview` + WebView2；`pythonnet`；`PySide6`（见 `pyproject.toml` 的 `desktop` extra） |

> **PlotKit 不是公共 PyPI 包**。源码安装前先执行
> `pip install -e ../PlotKit`，或使用预先构建好的 PlotKit wheel；详见
> [docs/BUILD_AND_PACKAGING.md](docs/BUILD_AND_PACKAGING.md)。

## 2. 源码安装（推荐开发使用）

```bash
git clone https://github.com/qgfn106-blip/NetLab.git
cd NetLab/NetlabHome

python -m venv .venv
# Windows
.venv\Scripts\activate
# macOS/Linux
source .venv/bin/activate

python -m pip install -e ../PlotKit
python -m pip install -e .
python -m netlab.run
```

也可以不激活 venv，直接用 `.venv/Scripts/python -m ...`（Windows）或
`.venv/bin/python -m ...`（macOS/Linux）。

浏览器会打开 `http://127.0.0.1:8010/`。不自动打开浏览器或改端口：

```bash
python -m netlab.run --no-browser --port 8020
```

开发与测试依赖：

```bash
python -m pip install -r netlab/requirements-dev.txt
```

`requirements.txt` 不包含 PlotKit 的外部源，仍须先安装 PlotKit。

### 桌面窗口版（可选）

```bash
python -m pip install -e ".[desktop]"
python -m netlab.desktop
```

桌面壳只监听 `127.0.0.1`，窗口关闭即退出。Windows 也可双击
`netlab/start_desktop.bat`。

## 3. wheel 安装（发行使用）

从 `dist/` 或私有 wheelhouse 安装：

```bash
python -m pip install --no-index --find-links wheelhouse "netlab==3.20.2"
```

前提：wheelhouse 中同时有 PlotKit wheel（构建方法见
[docs/BUILD_AND_PACKAGING.md](docs/BUILD_AND_PACKAGING.md)）。安装后静态前端与
内置插件位于 `site-packages/netlab/static/` 与
`site-packages/netlab/_bundled/extensions/`，无需再单独复制 `frontend/`。

启动方式与源码安装相同：`python -m netlab.run`（或
`python -m uvicorn netlab.server:app --host 127.0.0.1 --port 8010`）。

## 4. 插件目录

插件包放在插件根目录的 `<plugin-id>/` 下，至少包含 `plugin.json` 与 Python 入口：

- 源码运行：`NetlabHome/extensions/plugins/`；
- wheel 运行：优先 `NETLAB_PLUGIN_DIR`，否则使用内置的
  `site-packages/netlab/_bundled/extensions/plugins/`；
- 可写插件数据：`NETLAB_PLUGIN_DATA_DIR` → `extensions/plugin_data/` →
  `~/.netlab/plugin_data/`。

启动时会自动扫描；也可在界面「插件管理」中扫描/启用/禁用/重载。插件只允许导入
`netlab.plugin_api.v1` / `v2`，规范见 `netlab/docs/PLUGIN_GUIDE.md`。
插件不是安全沙箱，请只安装可信来源。

## 5. 自检

```bash
python tools/healthcheck.py
```

期望输出 JSON 含 `"passed": true`，覆盖 Python 包、PlotKit、前端静态资源、HTTP
应用、rc_step 核心计算、插件扫描与 Runtime 创建。

桌面依赖安装后也可运行：

```bash
python -m netlab.desktop --selftest
```

## 6. 完全离线安装

思路：**在联网机器上准备 wheelhouse，拷到目标机器离线安装**。wheel 与操作系统、
CPU 架构、Python 版本绑定，目标机器最好与准备机器同平台同 Python 小版本。

联网机器：

```bash
cd NetlabHome
mkdir wheelhouse
python -m pip download -d wheelhouse -r netlab/requirements.txt
python -m pip wheel ../PlotKit -w wheelhouse
python -m pip wheel . -w wheelhouse
```

目标机器：

```bash
python -m pip install --no-index --find-links wheelhouse "netlab==3.20.2"
python -m netlab.run
```

升级前备份 `MyProject/`；升级命令把版本号替换为目标版本并重新执行
`pip install --no-index --find-links wheelhouse --force-reinstall ...`。
卸载 `pip uninstall netlab` 不会删除 `MyProject/`、`extensions/plugin_data/`
或 `~/.netlab/plugin_data/`。

## 7. Docker 与桌面安装器

Dockerfile 和 docker-compose.yml 已提供；桌面打包使用 `netlab.spec`（PyInstaller）。
两者的构建步骤、PlotKit 源码注入方式与验证边界见
[docs/BUILD_AND_PACKAGING.md](docs/BUILD_AND_PACKAGING.md)。
