# Changelog

All notable changes to Netlab are recorded here. The format follows
Keep a Changelog, and versions follow the package metadata in
`netlab/__init__.py`.

## Unreleased

### Added

- 三层模型架构：新增 `Model` / `CompiledModel` / `Runtime` 分层与 `EngineAssembly`；编译产物不可变，Runtime 使用独立场景与组件运行态注册表，快照携带校验和并支持恢复组件状态；插件模式继续兼容 `step(dt)` 旧接口，Runtime 之间拷贝块实例以保证状态隔离。
- 应用内插件中心：新增 `netlab.plugin_center`（扫描/Manifest 校验/依赖解析/权限说明/配置/诊断/生命周期服务）与 `/api/plugins/center` API，前端提供总览、列表、详情九标签、依赖图、权限、配置、运行状态、日志与诊断；入口为“插件→插件中心…”和模块库“插件管理”。
- Plugin API v2：可选 native lifecycle（`PluginModel.compile/create_runtime`、`PluginCompiledModel`、`PluginRuntime`），v1 `EngineSpec` 与适配器保持兼容。
- 新增 `netlab/core/semver.py`（严格语义化版本与范围、prerelease 比较）、`engine_registry_scope()` 注册表作用域和 `PluginFacade` 门面；`PluginContext.register_*` 经门面在注册期强制校验 manifest 能力声明。
- 项目级 `EngineRegistry`：`PluginManager` / `Scene` / `NetworkContainer` / `Simulation` / 服务端可注入独立注册表，插件引擎不再只能写入进程级全局注册表（N-07）。
- Runtime 快照文件持久化：新增 `netlab-runtime-snapshot-file/1` 独立文件格式与 `RuntimeSnapshot.save/load`、`Runtime.save_snapshot/restore_from_file`，原子写入；普通工程保存仍不含运行态。
- 插件 manifest 权限闸门：`PermissionPolicy` 在导入插件代码前拒绝未登记或未授予的权限声明，`PluginContext.data_path` 限制插件数据目录穿越。
- 插件辅助重计算资源沙箱：新增 `plugin_sandbox.run_python_sandboxed()` 与 `PluginContext.run_sandboxed()`；Windows Job Object / POSIX rlimit 限制内存、CPU、子进程数与打开文件数，超时终止进程组（非文件/网络强制隔离）。
- 运行态快照桌面入口：新增 GET `/api/runtime/snapshot` 与 POST `/api/runtime/snapshot/restore`，前端“仿真”菜单支持导出/导入 RuntimeSnapshot JSON；导入按模型/编译/场景指纹拒绝不匹配快照。
- 回路增益 exact 模式：`extract_branch_loop` / `analysis.loop_analysis` 新增 `loop_gain_mode="exact"`，在有限运放增益系统上直接求 L/G；默认仍为 `asymptotic`，非法模式显式拒绝。
- 最终架构收敛：新增 `netlab/core/{contracts,domain,compiler,runtime}`、`netlab/application`、`netlab/infrastructure`、`netlab/interfaces`、`netlab/bootstrap` 与 `netlab/plugins`；`ModelCompiler` 成为唯一编译入口，`CompiledModel` 独立于 Compute 注册表，EquationCompiler 进入默认编译链，`Runtime` 改用 `RuntimeState` 而不再创建 Scene。
- 发行工程：`setup.py` 在构建时把 `frontend/` 与 `extensions/` 收进 wheel 的 `netlab/static/` 与 `netlab/_bundled/`，补全 package-data、健康检查、FEM 冻结检查与架构门禁脚本；新增 `docs/BUILD_AND_PACKAGING.md`。

### Changed

- 插件 Manifest 的 `netlab` 版本范围改为严格解析：拒绝 `||`、`~=`、通配符和尾随垃圾；插件 API 主版本仅接受 1/2。
- CompiledModel 拓扑序与邻接表现忽略禁用边和延迟边；电路模式不再把物理闭环误报为拓扑环；Runtime 将编译计划传入内置引擎并按 `compiled.order` 装配。
- 计算指纹排除节点 position/size/appearance 与边 route/waypoints/anchors/layout/appearance，表现层改动不再使编译缓存失效。
- 插件中心权限页改为展示 manifest 闸门语义与未授予权限，不再表述为“仅声明与展示”。
- 核心模块迁移到目标分层：`Model` / `NodeDesc` / `EdgeDesc` → `core/domain`，`Runtime` → `core/runtime`，插件管理器与门面 → `plugins/`，方程编译器 → `core/compiler/equations`；旧路径保留兼容 re-export，退出条件记录在 `docs/architecture/ARCHITECTURE_MIGRATION_MAP.md`。

### Security

- 插件引擎注册期只做无副作用静态校验，不再以 `factory(None)` 探测插件工厂；真实校验推迟到首次装配。
- 插件加载前执行 manifest 权限闸门：未授权/未登记权限直接拒绝加载；入口插件的 OS 级文件、网络、子进程调用仍由宿主/容器负责，不宣称强制隔离；辅助重计算可选 `plugin_sandbox` 做进程级资源隔离。

- VS Code 集成不再以 `--without-connection-token` 启动：每次拉起生成随机连接
  token（`--connection-token-file` + `?tkn=`），并停止复用 8790 上已有服务器，
  避免本机网页直连未鉴权的完整 IDE；见 `docs/VSCODE_INTEGRATION.md`。
- 桌面 token 守卫：非 ASCII token 头返回 403 而非 500；`/openapi.json`、`/docs`、
  `/redoc` 也要求 token；bootstrap 种 cookie 增加 `Secure` 与 8 小时 `Max-Age`，
  并校验 Host/Origin 必须为本机回环地址。
- 工程导入：FEM 配置在提交失败时回滚；扩展注册表被替换成 dict 子类时事务在写入
  前拒绝，回滚先校验全部注册表再清空，杜绝半提交。

### Fixed

- 依赖：将 `opentelemetry-api` 限制在 `<1.46`，避免 FastAPI 0.165 telemetry 在 OTel 1.46 的 `_logs.get_logger` 新签名下抛 TypeError，导致 CI/e2e 全部失败。
- 断环/闭环分析：`feedback_sign` 按 +1 负反馈、-1 正反馈的物理符号约定校验与传播；信号流/电路候选不再硬编码极性，闭环合成统一为 T=G/(1+L)，前端反馈类型标签同步修正；工作台所有使用反馈极性的分析（环路、Nyquist、开环阶跃）在极性未确认时拒绝分析，不再默认按负反馈执行。
- 梯形积分源值改为步末采样（原先与伴随模型的历史项重复计权，正弦激励收敛阶
  只有 ~1.0，现为 ~2.0）；电感首步用后向欧拉启动（阶跃激励下电感电流不再从 0
  起跳），新增 RLC 正弦/阶跃收敛阶回归用例。

### Changed

- WP-8: paired ladder/grid/star benchmarks could not prove a stable global
  benefit from raising `SolverOptions.sparse_threshold` / `SimConfig.sparse_threshold`,
  so the default stays 512; `step()` and circuit `stats()` now expose the
  selected `sparse` backend.
- WP-8: opt-in AC Woodbury fast path (`NETLAB_MATH_ACCEL_P3=on`, matrix size
  >=160, reactive ratio <=0.10) with a cheap LU-pivot condition estimate and a
  per-frequency backward-residual guard that falls back to the full solve;
  default remains `off`. Paired benchmarks: 7.9x/11.0x/8.8x at n=400/600/800
  with 200 frequencies, 1.51x for all-node probes at n=400; see
  `docs/WP8_AC_SWEEP.md`.
- D-2 / N-21: version now has a single source (`netlab/__init__.py`).
  `frontend/index.html` uses the `__NETLAB_VERSION__` placeholder, filled at
  response time; `UI_BUILD` is injected by the esbuild build script.
- D-2 / N-20: added `requirements.lock` generated from a clean editable
  install, plus a `tools/check_version.py` CI guard.

## 3.20.2 — 2026-11-14

### Fixed

- UI：深色主题对比度与浮窗缩放夹取修正。

## 3.20.1 — 2026-11-08

### Added

- PlotKit is packaged as an official `netlab.plotkit` panel plugin under
  `extensions/plugins/` while preserving the existing vendor fallback.
- Shared `SimClock` and `SimConfig.numerical_params()` /
  `presentation_params()` APIs.
- Numerical benchmark suite (`netlab/tests/benchmarks/`) and a Python test
  workflow (`.github/workflows/python-tests.yml`).
- `VISION.md`, `MILESTONES.md`, and the hash-table optimization research
  report.

### Changed

- `SolverOptions.sparse_threshold` and `SimConfig.sparse_threshold` default
  changed from 200 to 512; explicit `sparse="on"` / `sparse="off"` behavior is
  unchanged.
- `Scene.add_edge()` now defaults `auto_delay=False`; algebraic cycles require
  explicit `auto_delay=True` or `solve_algebraic=True`.
- `Scene.solve_algebraic` is persisted in scene payloads and exposed through
  `PUT /api/scene/algebraic`.
- Recorder timestamps reflect actual sample intervals instead of nominal
  solver `dt`.
- Recorder channels use stable node/edge ids internally and map to display
  names at `Simulation.live()` / analysis boundaries, so renames do not split
  historical curves.
- `APP_BUILD` now reads `netlab.__version__`; package metadata uses the same
  dynamic version source.

### Fixed

- Removed silent signal-mode topology rewriting during scene loading.
- Added path whitelist checks for project/workspace/desktop bridge operations.
- Corrected the DSU test assertion and tightened numerical acceptance ranges.

## 3.20.0 — 2026-11-07

- Prior baseline release. See `netlab/docs/内部进度文档（私有仓）` for the detailed
  engineering history.
