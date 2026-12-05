# 构建、打包与发行

> 最后更新：2026-12-05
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
| 桌面打包 | `netlab.spec`（PyInstaller） | 配置已提供；本机未执行桌面安装器构建 |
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
- 大小：6,192,025 bytes
- SHA-256：`a37b0581964ee74129795749a389f6a48d15f5060053ed4972856f606bdb6804`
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

## 7. 桌面打包

`netlab.spec` 已声明：

- `datas=[("frontend", "frontend"), ("extensions", "extensions"), ("netlab/_vendor", "netlab/_vendor")]`；
- `collect_all("plotkit")`、`collect_all("webview")`、`collect_all("pythonnet")`。

桌面依赖通过 `pyproject.toml` 的 `desktop` extra 安装（`pywebview`、
`pythonnet`、`PySide6`）。构建命令：

```bash
python -m pip install -e ".[desktop]"
pyinstaller netlab.spec
```

**未验证项**：本机未安装 PyInstaller / 桌面打包依赖，未执行安装器构建；
正式发行前需在 Windows 干净虚拟机验证安装、升级、卸载与快捷方式。
当前状态属于"A18 桌面安装器待验证"，不宣称已完成。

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
