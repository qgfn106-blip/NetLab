# NetLab 代码地图（CODE_GUIDE）

> 适用仓库：`NetlabHome`；基线：`e525e2a`（2026-12-12）。
> 本文只回答“现在代码在哪里、怎么流动、改哪里”，不把目标架构写成既成事实。设计目标见 [FINAL_ARCHITECTURE.md](../../docs/architecture/FINAL_ARCHITECTURE.md)，迁移对照见 [ARCHITECTURE_MIGRATION_MAP.md](../../docs/architecture/ARCHITECTURE_MIGRATION_MAP.md)。
> 维护规则：移动/新增模块时同步更新本文第 1、3、4、6 节；不要继续把 `core/model` 的兼容 shim 当成主实现。

---

## 0. 读法：先建立三句话

1. **生产装配入口是 `netlab/interfaces/http/app.py` 的 `create_app()`**；`netlab/run.py` 启动的 `netlab.server:app` 也由该工厂创建，`server.py` 仅为兼容旧导入路径的过渡层，进程默认 `SERVICE` 不再作为业务权威。
2. **新内核路径是 `core.domain.Model` → `core.compiler.ModelCompiler` → `CompiledModel` → `core.runtime.Runtime`**；旧 `Scene`/`Simulation` 仍在运行，但属于遗留容器。
3. **`core/model` 不是新内核目录**：一半是兼容 re-export，另一半是尚未迁走的真实遗留实现；改代码前先查第 6 节。

| 我想…… | 先看 | 再看 |
| --- | --- | --- |
| 启动应用 | [`run.py`](../run.py) | [`interfaces/http/app.py`](../interfaces/http/app.py)、[`bootstrap/`](../bootstrap/) |
| 找 HTTP 端点 | [`interfaces/http/app.py`](../interfaces/http/app.py) 的 `create_app()` | 对应 [`server_*/`](../server_project/) |
| 找用例入口 | [`application/services/__init__.py`](../application/services/__init__.py) | 五个 `*Service` |
| 找模型/编译 | [`core/domain/model.py`](../core/domain/model.py)、[`core/compiler/`](../core/compiler/) | [`core/compiler/compiled_model.py`](../core/compiler/compiled_model.py) |
| 找运行/步进 | [`core/runtime/runtime.py`](../core/runtime/runtime.py) | [`core/runtime/state.py`](../core/runtime/state.py) |
| 找数值算法 | [`core/compute/`](../core/compute/) | `circuit/`、`analysis_metrics.py` |
| 找插件契约 | [`plugin_api/`](../plugin_api/) | [`plugins/manager.py`](../plugins/manager.py) |
| 判断是否旧实现 | 第 6 节 shim 表 | 第 8 节历史遗留 |

---

## 1. 顶层目录地图

### 1.1 仓库根 `NetlabHome/`

| 路径 | 角色 | 备注 |
| --- | --- | --- |
| [`frontend/`](../../frontend/) | 浏览器前端（TypeScript 源 + esbuild 产物） | 扁平功能文件，不是 `app/api/features/shared` 分层；后端只经 HTTP JSON 通信。 |
| [`netlab/`](../) | Python 后端主包 | 本文重点；包根含 `server.py`、`run.py`、`plotkit_bridge.py`。 |
| [`docs/`](../../docs/) | 仓库级设计/审计文档 | `docs/architecture/FINAL_*` 是目标设计，不是现状清单。 |
| [`tools/`](../../tools/) | 仓库级检查、压测、E2E 脚本 | 如 `check_architecture.py`、`check_docs_links.py`、`bench_*.py`。 |
| `examples/`、`extensions/`、`library/`、`mathspec/`、`MyProject/` | 示例、扩展、库、数学规范、用户工程 | 非内核代码；引用路径时不要混入 `netlab/core`。 |
| `NetlabExtras/` | 截图、备份、scratch、私有资料 | 不属于产品运行时。 |

### 1.2 `netlab/` 包内

| 路径 | 角色 | 关键内容 |
| --- | --- | --- |
| [`application/`](../application/) | 应用层用例编排 | `services/__init__.py` 的 `ApplicationServices`；`services/*.py` 五个服务；`commands/`、`queries/`、`dto/`、`ports/` 目前多为骨架。 |
| [`bootstrap/`](../bootstrap/) | 组合根/启动装配 | `create_application_services()`、`create_http_app()`、`run_desktop()`、`run_cli()`；只做装配，不放业务逻辑。 |
| [`interfaces/`](../interfaces/) | 入站适配器 | `http/app.py`、`http/dependencies/`、`desktop/`、`cli/`；`service_scope.py` 提供请求级 `ScopedService/ScopedFem/ScopedWorkspace`；`http/routers`、`middleware`、`schemas` 基本为空骨架。 |
| [`core/contracts/`](../core/contracts/) | 内核协议/数据类型契约 | 扁平 `model.py`、`compiler.py`、`runtime.py`、`compute.py`、`graph.py`、`solver.py`；不要放实现。 |
| [`core/domain/`](../core/domain/) | 领域模型 | `model.py`、`blockdefs.py`、`instances.py`、`records.py`、`ports.py`、`topology.py`、`units.py`、`validation.py`。 |
| [`core/compiler/`](../core/compiler/) | 静态编译 | `compiler.py`、`compiled_model.py`、`providers/`、`equations/`；输入 `Model`，输出 `CompiledModel`。 |
| [`core/runtime/`](../core/runtime/) | 运行时生命周期 | `runtime.py`、`state.py`；持运行态、步进、暂停/恢复、快照，不做数值公式。 |
| [`core/compute/`](../core/compute/) | 计算内核/后端 | `simulation.py`（旧容器）、`integration.py`（BE/梯形/Gear2 共享伴随模型）、`circuit/`、`analysis*.py`、`digital.py`、`fem.py`、`methods.py`、`statespace.py` 等。 |
| [`core/model/`](../core/model/) | 兼容层 + 遗留模型实现 | `compiled_model.py`、`runtime.py`、`plugins.py` 等是 shim；`project.py`、`scene.py`、`networks.py`、`graph.py` 等仍是真的。 |
| [`core/common/`](../core/common/) | 纯工具 | `canonical.py`、`clock.py`、`fastcopy.py`、`fields.py`、`limits.py`、`profiling.py`。 |
| [`core/compatibility/`](../core/compatibility/) | 旧 Scene 适配 | `scene_adapter.py` 的 `scene_initial_state(scene)`；临时桥，不是新功能落点。 |
| [`plugins/`](../plugins/) | 插件发现、加载、生命周期 | `manager.py`、`host.py`、`registry.py`、`sandbox.py`、`api/v1`、`api/v2`；插件算法在插件包里，不在管理器。 |
| [`plugin_api/`](../plugin_api/) | 插件公开契约 | `v1/__init__.py` 的 `PluginContext`；`v2/__init__.py` 的 `PluginContextV2` 与原生生命周期协议。 |
| [`plugin_center/`](../plugin_center/) | 插件中心管理面 | `scanner.py`、`manifest.py`、`dependencies.py`、`permissions.py`、`configuration.py`、`diagnostics.py`、`service.py`。 |
| [`infrastructure/`](../infrastructure/) | 基础设施适配 | `persistence/`、`filesystem/`、`cache/`、`process/`、`logging/`、`observability/`；多数仍是骨架。 |
| [`server.py`](../server.py) | 当前 FastAPI 入口与路由装配 | `SERVICE`、`app = FastAPI(...)`、`include_router(...)`；不是业务实现层。 |
| [`server_*/`](../server_project/) | 按领域拆分的 HTTP 路由 | `server_analysis/`、`server_blocks/`、`server_control/`、`server_extensions/`、`server_fem/`、`server_help/`、`server_networks/`、`server_plotkit/`、`server_plugin_center/`、`server_plugins/`、`server_preferences/`、`server_project/`、`server_scene/`、`server_shell/`、`server_tools/`、`server_workspace/`。 |
| [`run.py`](../run.py) | 统一启动脚本 | `main()` 解析参数；默认 `127.0.0.1:8010`；实际用 uvicorn 启动 `netlab.server.app`。 |
| [`desktop/`](../desktop/) | 桌面壳实现 | pywebview/WebView2；`interfaces/desktop` 只做桥接。 |
| [`tests/`](../tests/) | 后端测试 | `test_application_services.py` 等；改内核后先跑相关测试。 |
| [`docs/`](../docs/) | 包内文档 | 本文件、`MATH.md`、`EXTENSIBILITY_ARCHITECTURE.md`、`PLUGIN_GUIDE.md`、`PLUGIN_CENTER.md`。 |
| [`tools/`](../tools/) | 包内工具 | `bench.py` 与浏览器/CDP 辅助脚本；和仓库根 `tools/` 不是同一目录。 |

### 1.3 启动入口怎么选

```text
python -m netlab.desktop        # 桌面壳（pywebview），见 netlab/desktop/__main__.py
python -m netlab.run            # 浏览器模式，默认 127.0.0.1:8010，见 run.py
python -m netlab.server         # 仅模块级 ASGI 对象；生产启动实际由 run.py 持有 app
```

`bootstrap.run_desktop()` 转 `interfaces.desktop.main()`，最终到 `netlab.desktop`；`bootstrap.create_http_app()` 本应转 `interfaces.http.app.create_app()`，但该桥接当前有断链（见 §8）。

---

## 2. 分层职责与“什么不该放这里”

| 层/目录 | 职责 | 不该放这里 |
| --- | --- | --- |
| `frontend/` | 画布、面板、轮询、绘图、交互状态 | Python 逻辑、求解器、直接文件读写 |
| `interfaces/` | HTTP/桌面/CLI 入站适配、参数解析、响应序列化 | 领域规则、数值算法、进程单例业务状态 |
| `application/` | 用例编排、事务边界、调用 domain/compiler/runtime | MNA/牛顿迭代、HTTP 对象、具体存储格式 |
| `bootstrap/` | 组合根、依赖装配、启动模式选择 | 任何算法、路由实现、全局可变业务状态 |
| `core/contracts/` | 稳定协议与 DTO 契约 | 具体实现、全局单例、I/O |
| `core/domain/` | 纯模型、块定义、端口、记录、校验 | 运行时状态、线程、求解器、HTTP |
| `core/compiler/` | 静态检查、拓扑排序、方程/装配计划生成 | 时间步进、I/O、UI 状态 |
| `core/runtime/` | 运行态、生命周期、快照、暂停/恢复 | 元件公式、分析报告格式、路由 |
| `core/compute/` | 数值内核、电路/信号/数字/FEM 后端、分析 | HTTP、应用服务、前端 DTO |
| `core/model/` | 兼容 re-export 与待迁移遗留实现 | **新功能**；新代码不应在此新增模块 |
| `core/common/` | 无业务语义的纯工具 | 领域策略、配置读取、全局状态 |
| `core/compatibility/` | 旧 `Scene` 到新运行态的适配 | 新协议、新功能、长期 API |
| `plugins/` | 扫描、依赖、加载、启停、沙箱、RPC | 某个插件自己的算法/面板实现 |
| `plugin_api/` | 插件可依赖的稳定 API | `PluginManager` 内部实现、宿主私有对象 |
| `plugin_center/` | 插件管理面：清单、诊断、权限、配置 | 计算内核、运行时步进 |
| `infrastructure/` | 文件、持久化、缓存、进程、日志适配 | 领域模型、编译/运行逻辑 |
| `server.py` + `server_*/` | HTTP 路由与请求/响应适配 | 算法、跨请求业务状态（理想上） |

### 2.1 依赖方向（目标红线）

```text
frontend ──HTTP──▶ server.py / server_* ──▶ application ──▶ core
                         │                         │
                         └── 遗留：SERVICE ─────────┘──▶ core/compute/simulation.py
bootstrap ──▶ application（组合根）
core 不得反向 import application / interfaces / server / desktop
```

现状例外：`server.py` 仍直接持 `SERVICE`；`core/runtime/runtime.py` 仍经 `core.model.engine_registry` 取引擎；`core/model/project.py` 仍被 `ProjectService` 直接 import。迁移时先记录例外，不要假装已经分层完成。

---

## 3. 核心模块地图

### 3.1 `core/domain` 与 `core/compiler`

| 文件 | 作用 | 关键点 |
| --- | --- | --- |
| [`core/domain/model.py`](../core/domain/model.py) | 静态模型 `Model` | `@dataclass(frozen=True)`；字段 `mode/integration/solve_algebraic/nodes/edges/blocks/fingerprint/source_revision`；`from_scene()` 是旧 `Scene` 入口。 |
| [`core/domain/blockdefs.py`](../core/domain/blockdefs.py) | 块/端口定义 | `PortDef`、`BlockDef`、`BlockStore`、`validate_block_structure`；块库的**新**定义落点。 |
| [`core/domain/instances.py`](../core/domain/instances.py) | 实例模型 | 元件/块实例及参数；与静态 `BlockDef` 分离。 |
| [`core/compiler/compiler.py`](../core/compiler/compiler.py) | `ModelCompiler` | `compile(model, *, solver_options=None)` 深拷贝节点/边、查重、provider/方程编译，返回 `CompiledModel`。 |
| [`core/compiler/compiled_model.py`](../core/compiler/compiled_model.py) | 编译产物 | frozen dataclass；含 `execution_payload()` 与 `create_runtime()`；不是运行态。 |
| `core/compiler/providers/` | 编译期 provider | `base`、`circuit`、`signal`、`vector`；把领域对象转成可执行计划。 |
| `core/compiler/equations/` | 方程编译 | `compiler.py` 的 `equation-compiler/1.0.0`；`ir/`、`assembly/`、`backend/`、`providers/`、`structural/`。 |

### 3.2 `core/runtime` 与 `core/compute`

| 文件/目录 | 作用 | 关键点 |
| --- | --- | --- |
| [`core/runtime/state.py`](../core/runtime/state.py) | `RuntimeState` | 纯数据；`from_payload()` / `to_payload()`；不持有 `Scene`。 |
| [`core/runtime/runtime.py`](../core/runtime/runtime.py) | `Runtime` | `initialize/pause/resume/step/reset`；内部 `_scene` 实际是 `RuntimeState`（历史字段名）；用 `create_engine(...)` 取后端。 |
| [`core/compute/simulation.py`](../core/compute/simulation.py) | 旧 `Simulation` 容器 | `default_simulation()` 工厂；持线程、锁、录制缓冲；`server.py` 的 `SERVICE` 仍在用。 |
| [`core/compute/circuit/solver.py`](../core/compute/circuit/solver.py) | `CircuitSolver` | MNA/牛顿迭代主力；`step()`、检查点、策略回退。 |
| `core/compute/circuit/` | 电路后端 | `elements.py`、`stamps.py`、`stamp_builder.py`、`catalog.py`、`descriptor*.py`、`ac_backend.py`、`analysis_*.py`；`nodal.py` 只是兼容入口。 |
| [`core/compute/analysis.py`](../core/compute/analysis.py) | 分析 facade | 保留公共 API；导入 `analysis_metrics`、`analysis_transfer`、`analysis_envelopes`、`analysis_loop`；`run_with_timeout()` 在线程中跑分析。 |
| `core/compute/analysis_metrics.py` | 指标分析实现 | 波形指标、统计量；旧文档说 `analysis.py` 一千多行是错的，实际 facade 只有 84 行。 |
| `core/compute/nodal.py` | 兼容 re-export | 转 `circuit.stamps/elements/catalog/solver`；不要在这里加新算法。 |
| `core/compute/` 其他 | 数字/信号/FEM/方法 | `digital.py`、`fem.py`、`methods.py`、`statespace.py`、`transfer.py`、`waveform.py`、`telemetry_quality.py` 等。 |

### 3.3 `application`、`plugins`、`infrastructure`

| 文件/目录 | 作用 | 关键点 |
| --- | --- | --- |
| [`application/services/__init__.py`](../application/services/__init__.py) | `ApplicationServices` | 组合 `ProjectService`、`SimulationService`、`PluginService`、`AnalysisService`、`ResultExportService`；方法见 §4.2。 |
| `application/services/simulation.py` | `SimulationService` | `create(compiled)` 创建 `Runtime` 并 `initialize()`；只协调生命周期，不写数值算法。 |
| `application/services/project.py` | `ProjectService` | 当前仍直接 import `core.model.project` 的 `load/save/validate`；迁移期兼容。 |
| [`plugins/manager.py`](../plugins/manager.py) | `PluginManager` | `CAPABILITIES`、`scan()`、`set_enabled()`、依赖/权限校验收口；插件实现的宿主入口。 |
| [`plugin_api/v1/__init__.py`](../plugin_api/v1/__init__.py) | v1 插件 API | `PluginContext`；`register_compute/method/element/analysis/...`；`register_engine()` 注册引擎。 |
| [`plugin_api/v2/__init__.py`](../plugin_api/v2/__init__.py) | v2 原生生命周期 | `PluginContextV2`、`PluginCompiledModel`、`PluginRuntime`、`PluginModel`；v1 的加性扩展。 |
| [`plugin_center/service.py`](../plugin_center/service.py) | 插件中心服务 | 扫描、manifest、依赖、权限、配置、诊断；面向管理面，不参与实时仿真。 |
| [`infrastructure/persistence/`](../infrastructure/persistence/) | 持久化适配 | `ProjectRepository`、`SnapshotRepository`；实现仍在演进，使用前先看具体类。 |

---

## 4. 关键符号表

### 4.1 内核与运行

| 文件:符号 | 说明 |
| --- | --- |
| [`application/services/__init__.py:11`](../application/services/__init__.py#L11) `ApplicationServices` | 应用用例门面；组合五个服务；不是 FastAPI 对象。 |
| [`core/domain/model.py:25`](../core/domain/model.py#L25) `Model` | 不可变静态模型；字段见 §3.1。 |
| [`core/domain/model.py:55`](../core/domain/model.py#L55) `Model.from_scene` | 把旧 `Scene` 转成 `Model`；迁移期桥。 |
| [`core/domain/blockdefs.py:48`](../core/domain/blockdefs.py#L48) `PortDef` | 端口定义。 |
| [`core/domain/blockdefs.py:97`](../core/domain/blockdefs.py#L97) `BlockDef` | 块定义；新块类型从这里开始。 |
| [`core/domain/blockdefs.py:205`](../core/domain/blockdefs.py#L205) `BlockStore` | 块定义仓库/查询。 |
| [`core/domain/blockdefs.py:281`](../core/domain/blockdefs.py#L281) `validate_block_structure` | 块结构校验。 |
| [`core/compiler/compiler.py:32`](../core/compiler/compiler.py#L32) `ModelCompiler` | 编译器类；构造时准备 provider 注册表。 |
| [`core/compiler/compiler.py:40`](../core/compiler/compiler.py#L40) `ModelCompiler.compile` | 唯一推荐编译入口；返回 `CompiledModel`。 |
| [`core/compiler/compiled_model.py:57`](../core/compiler/compiled_model.py#L57) `CompiledModel` | 冻结编译产物；`execution_payload()` 给运行时，`create_runtime()` 建 `Runtime`。 |
| [`core/runtime/state.py:23`](../core/runtime/state.py#L23) `RuntimeState` | 运行态纯数据；`from_payload` / `to_payload`。 |
| [`core/runtime/runtime.py:175`](../core/runtime/runtime.py#L175) `Runtime` | 运行时门面；构造时从 `CompiledModel` 取 `RuntimeState`。 |
| [`core/runtime/runtime.py:372`](../core/runtime/runtime.py#L372) `Runtime.initialize` | 初始化后端并进入可步进状态。 |
| [`core/runtime/runtime.py:388`](../core/runtime/runtime.py#L388) `Runtime.pause` | 暂停。 |
| [`core/runtime/runtime.py:393`](../core/runtime/runtime.py#L393) `Runtime.resume` | 恢复。 |
| [`core/runtime/runtime.py:401`](../core/runtime/runtime.py#L401) `Runtime.step` | 单步；签名 `step(dt=None, *, deadline=None)`。 |
| [`core/runtime/runtime.py:417`](../core/runtime/runtime.py#L417) `Runtime.reset` | 重置到初始状态。 |
| [`core/compute/simulation.py:320`](../core/compute/simulation.py#L320) `Simulation` | 旧容器；`server.py` 的 `SERVICE` 仍用它，不是新内核入口。 |
| [`core/compute/simulation.py:1129`](../core/compute/simulation.py#L1129) `default_simulation` | 旧容器工厂；A06 遗留。 |
| [`core/compute/circuit/solver.py:133`](../core/compute/circuit/solver.py#L133) `CircuitSolver` | 电路求解器；`step()` 是主步进入口。 |
| [`core/compute/analysis.py:44`](../core/compute/analysis.py#L44) `run_with_timeout` | 分析超时包装；分析 facade 的公共工具。 |
| [`core/model/engine_registry.py:186`](../core/model/engine_registry.py#L186) `EngineAssembly` | 引擎装配结果/容器；旧模型目录里的真实实现。 |
| [`core/model/engine_registry.py:252`](../core/model/engine_registry.py#L252) `assemble_engine` | 按 mode/plan 装引擎；`Runtime` 最终走到这里。 |

### 4.2 `ApplicationServices` 用例方法

| 方法（行） | 实际去向 |
| --- | --- |
| `CreateProject` (22)、`LoadProject` (25)、`SaveProject` (28) | `ProjectService`；当前底层仍是 `core.model.project`。 |
| `CompileModel` (31) | 每次 `from ...core.compiler.compiler import ModelCompiler`，调用 `ModelCompiler().compile(...)`。 |
| `CreateSimulation` (36) | `SimulationService.create(compiled)` → `Runtime(compiled)` + `initialize()`。 |
| `StepSimulation` (39)、`PauseSimulation` (42)、`ResetSimulation` (45) | 转 `Runtime.step/pause/reset`。 |
| `SaveRuntimeSnapshot` (48)、`RestoreRuntimeSnapshot` (51) | `SimulationService` 的快照保存/恢复。 |
| `InstallPlugin` (54)、`EnablePlugin` (57)、`DisablePlugin` (60)、`UnloadPlugin` (63) | `PluginService` → `PluginManager`。 |
| `RunAnalysis` (66) | `AnalysisService`；分析实现仍在 `core.compute.analysis*`。 |
| `ExportResults` (69) | `ResultExportService`。 |

### 4.3 插件符号

| 文件:符号 | 说明 |
| --- | --- |
| [`plugins/manager.py:93`](../plugins/manager.py#L93) `CAPABILITIES` | 能力名单：compute/method/element/analysis/data_io/panel/template/engine/visual/domain/component/port_type/equation_provider/solver。 |
| [`plugins/manager.py:259`](../plugins/manager.py#L259) `PluginManager` | 插件生命周期管理器；`scan()`、`set_enabled()`、依赖/权限校验。 |
| [`plugins/manager.py:391`](../plugins/manager.py#L391) `PluginManager.scan` | 扫描插件目录；`load=True` 时同时加载。 |
| [`plugins/manager.py:816`](../plugins/manager.py#L816) `PluginManager.set_enabled` | 启停单个插件；失败时返回问题而不是静默。 |
| [`plugin_api/v1/__init__.py:240`](../plugin_api/v1/__init__.py#L240) `PluginContext` | v1 插件上下文；注册能力的主入口。 |
| [`plugin_api/v1/__init__.py:308`](../plugin_api/v1/__init__.py#L308) `PluginContext.register_engine` | 注册引擎；v1 插件常用。 |
| [`plugin_api/v2/__init__.py:149`](../plugin_api/v2/__init__.py#L149) `PluginCompiledModel` | v2 协议；插件自己的编译产物。 |
| [`plugin_api/v2/__init__.py:156`](../plugin_api/v2/__init__.py#L156) `PluginRuntime` | v2 原生运行时协议：`step/stats/reset/zero_time/probes/snapshot/restore/dispose`。 |
| [`plugin_api/v2/__init__.py:172`](../plugin_api/v2/__init__.py#L172) `PluginContextV2` | 继承 v1；新增 `register_domain/component/port_type/equation_provider/solver`。 |
| [`plugin_api/v2/__init__.py:197`](../plugin_api/v2/__init__.py#L197) `PluginModel` | v2 插件模型协议：`compile()` / `create_runtime()`。 |

---

## 5. 三条调用链

### 5.1 HTTP 请求链（当前生产路径）

| 步骤 | 位置 | 发生什么 |
| --- | --- | --- |
| 1 | [`run.py:156`](../run.py#L156) | `from netlab.server import app`。 |
| 2 | [`run.py:159`](../run.py#L159) | `uvicorn.run(app, host=args.host, port=args.port, ...)`。 |
| 3 | [`server.py:127`](../server.py#L127) | 创建 `app = FastAPI(...)`；`lifespan` 在 `:91`。 |
| 4 | [`server.py:82`](../server.py#L82) | 进程内 `SERVICE: NetworkContainer = default_simulation()`；这是遗留容器。 |
| 5 | [`server.py:206`](../server.py#L206) 起 | `server_project.init(...)`、`include_router(...)` 装配各 `server_*` 路由。 |
| 6 | `server_<domain>/routes.py` | 路由函数解析请求，直接调用 `SERVICE`/`FEM` 的具体方法；尚未统一走 `ApplicationServices`。 |
| 7 | `core/compute/simulation.py` | `SERVICE` 最终操作旧 `Simulation`，不是 `core.runtime.Runtime`。 |

新路径（已存在但未接管全部 HTTP）：`interfaces/http/dependencies.get_services()` → `bootstrap.create_application_services()` → `ApplicationServices` → `SimulationService.create()` → `Runtime`。`interfaces/http/app.py` 本应桥接 `server.get_app`，但该函数不存在，详见 §8。

### 5.2 编译链

| 步骤 | 位置 | 发生什么 |
| --- | --- | --- |
| 1 | [`core/domain/model.py:55`](../core/domain/model.py#L55) | `Model.from_scene(scene)` 把旧场景收成静态 `Model`。 |
| 2 | [`application/services/__init__.py:31`](../application/services/__init__.py#L31) | `ApplicationServices.CompileModel` 导入 `ModelCompiler` 并调用。 |
| 3 | [`core/compiler/compiler.py:40`](../core/compiler/compiler.py#L40) | `compile()`：`model.to_payload()`、深拷贝 nodes/edges、重复 id 诊断、provider/方程编译。 |
| 4 | [`core/compiler/compiled_model.py:57`](../core/compiler/compiled_model.py#L57) | 返回 `CompiledModel`，内含 `execution_payload()`、`equation_program`、`assembly_plan`。 |
| 5 | [`core/compiler/compiled_model.py:127`](../core/compiler/compiled_model.py#L127) | `create_runtime()` 可建 `Runtime`；`Runtime(compiled)` 也走同一路径。 |

要点：`CompiledModel` 不可变，不能把运行中波形/探针写回；运行态只在 `RuntimeState`/`Runtime`。

### 5.3 运行链

| 步骤 | 位置 | 发生什么 |
| --- | --- | --- |
| 1 | [`application/services/__init__.py:36`](../application/services/__init__.py#L36) | `CreateSimulation` 调 `SimulationService.create`。 |
| 2 | [`application/services/simulation.py:13`](../application/services/simulation.py#L13) | `create(compiled)`：`Runtime(compiled)`（`:18`），随后 `runtime.initialize()`（`:19`），存入 `_runtimes`。 |
| 3 | [`core/runtime/runtime.py:178`](../core/runtime/runtime.py#L178) | `Runtime.__init__`：`RuntimeState.from_payload(compiled.execution_payload())`（`:197`）。 |
| 4 | [`core/runtime/runtime.py:219`](../core/runtime/runtime.py#L219) | `create_engine(compiled.mode, self._scene, plan=compiled)`，进入 `core/model/engine_registry.py`。 |
| 5 | [`core/model/engine_registry.py:252`](../core/model/engine_registry.py#L252) | `assemble_engine(...)` 组装 `EngineAssembly`；电路模式最终到 `CircuitSolver`。 |
| 6 | [`core/runtime/runtime.py:401`](../core/runtime/runtime.py#L401) | `step(dt=None, *, deadline=None)` 推进一步；`pause` :388、`resume` :393、`reset` :417。 |
| 7 | [`core/compute/circuit/solver.py:133`](../core/compute/circuit/solver.py#L133) | `CircuitSolver.step()` 执行数值步进；`Simulation.step_once()` 是旧容器对应入口。 |

快照链：`ApplicationServices.SaveRuntimeSnapshot`（:48）→ `SimulationService.save_snapshot()`；恢复对应 `RestoreRuntimeSnapshot`（:51）。旧 `Simulation.snapshot()` 在 `core/compute/simulation.py:1083`，`Runtime.snapshot()` 在 `core/runtime/runtime.py` 内，两者不要混用。

---

## 6. 兼容 shim 清单（改代码前必看）

`core/model` 下这些文件不是实现，只是 re-export/警告转调：

| shim 文件 | 真正实现 |
| --- | --- |
| `core/model/compiled_model.py` | `core/compiler/compiled_model.py`；`compile_model()` 仅 warning 后委托 `ModelCompiler`。 |
| `core/model/runtime.py` | `core/runtime/runtime.py`。 |
| `core/model/plugins.py` | `netlab/plugins/manager.py`。 |
| `core/model/model.py` | `core/domain/model.py`。 |
| `core/model/instance_model.py` | `core/domain/instances.py`。 |
| `core/model/records.py` | `core/domain/records.py`（`EdgeRecord` / `NodeRecord`）。 |
| `core/model/ports.py` | `core/domain/ports.py`（`PinSpec` / `PortSpec`）。 |
| `core/model/plugin_facade.py` | `netlab/plugins/plugin_facade.py`。 |
| `core/model/plugin_permissions.py` | `netlab/plugins/plugin_permissions.py`。 |
| `core/equation/` | `core/compiler/equations/` 的整包 re-export。 |
| `core/compute/nodal.py` | `core/compute/circuit/{stamps,elements,catalog,solver}.py` 的兼容入口。 |
| `netlab/plugins/api/v1`、`netlab/plugins/api/v2` | `netlab/plugin_api/v1`、`v2` 的兼容入口。 |
| `netlab/plugins/sandbox.py` | 仅 3 行，实现仍在 `core/model/plugin_sandbox.py`。 |

**不是 shim 的 `core/model` 文件**（仍是真实实现/遗留）：`project.py`（约 1186 行，工程读写/迁移）、`scene.py`（旧 `Scene`/引擎装配）、`networks.py`（`NetworkContainer`）、`graph.py`（`Node`/`Connection`/`Network`）、`blocks.py`、`blocklib.py`、`templates.py`、`scene_engines.py`、`engine_registry.py`、`plugin_sandbox.py`、`extensions.py`、`builtins.py`。改这些文件前先确认是否在迁移范围内。

---

## 7. 常见修改指南

| 任务 | 主落点 | 还要检查 |
| --- | --- | --- |
| 改节点/块类型 | `core/domain/blockdefs.py` 的 `BlockDef`/`BlockStore`；旧注册仍在 `core/model/blocklib.py`、`blocks.py` | `core/compiler/providers/`、对应 `core/compute` 后端、`netlab/tests` |
| 改电路元件 | `core/compute/circuit/elements.py`（元件模型）、`stamps.py`/`stamp_builder.py`（装配）、`catalog.py`（注册） | `solver.py` 的 Newton/步进；`analysis_*` 与波形测试 |
| 改分析 | `core/compute/analysis_metrics.py` 或对应 `analysis_*.py`；公共 facade 是 `analysis.py` | `server_analysis/` 路由；前端 `frontend/app/analysis_*.ts`；`run_with_timeout` |
| 加插件 | `plugin_api/v1/__init__.py`（简单能力）或 `plugin_api/v2/__init__.py`（原生生命周期） | `plugins/manager.py` 的 `CAPABILITIES`/`scan`/`set_enabled`；`plugin_center` 的 manifest/诊断 |
| 加 HTTP 路由 | 对应 `server_<domain>/routes.py`，在 `server.py` 的 `include_router` 区挂载 | 若走新路径：`interfaces/http` + `ApplicationServices`；不要假设 `get_app` 可用（见 §8） |
| 改运行态/快照 | `core/runtime/state.py`、`core/runtime/runtime.py` | `application/services/simulation.py`；旧 `Simulation.snapshot` 不要当新 API |
| 加计算后端 | `core/model/engine_registry.py` 的 `EngineAssembly`/`assemble_engine` + `core/compute/` 新模块 | `plugin_api` 的 `register_engine`/`register_solver`；编译期 provider |
| 加前端面板 | `frontend/app/` 下按现有 `*_panel.ts`/`*_view.ts` 前缀文件 | `frontend/index.html`、`frontend/app.ts` 构建入口；不要直接改生成后的 `app.js` |

### 7.1 改代码的最短路径

1. 先确认目标属于“新内核”还是“旧容器”：涉及 `Scene`/`Simulation`/`SERVICE` 的是旧路径；涉及 `Model`/`CompiledModel`/`Runtime` 的是新路径。
2. 先用 `grep` 找符号的真实定义，不要停在 `core/model/*` 的 shim。
3. 改完至少跑对应测试：`netlab/tests/test_application_services.py`、`test_compiler*`、`test_runtime*`（按实际文件名）。
4. 如果新增/移动模块，补本文件第 1、3、6 节和第 4 节符号表。

---

## 8. 已知边界与历史遗留

| 编号 | 事实 | 影响/处理 |
| --- | --- | --- |
| A01 | `server.py` 仍以 `SERVICE: NetworkContainer = default_simulation()` 为核心（`:82`），路由直接用它。 | 新 `ApplicationServices` 尚未接管全部 HTTP；改造时逐路由迁移，不要一次性替换。 |
| A02 | `interfaces/http/app.py` / `__init__.py` 从 `server` 导入 `get_app`，但 `server.py` 只有 `app`，没有 `get_app`。 | `bootstrap.create_http_app()` 当前不可用；生产启动走 `run.py` 的 `from netlab.server import app`。修桥接或删桥接前不要宣称 interfaces 已接管。 |
| A03 | `server_*` 是实际路由实现；`interfaces/http/routers`、`middleware`、`schemas` 基本为空。 | HTTP 相关改动优先落在 `server_*`；不要把空骨架当已实现层。 |
| A04 | `core/model` 的 `compiled_model/runtime/plugins/model/instance_model/records/ports/plugin_facade/plugin_permissions` 是 shim。 | 新代码直接 import 真正实现；否则会绕一圈回到同一实现。 |
| A05 | `core/model` 的 `project.py`、`scene.py`、`networks.py`、`graph.py`、`blocks.py`、`blocklib.py`、`engine_registry.py`、`plugin_sandbox.py` 等仍是真实实现。 | 这是“兼容层不是空壳”的主因；迁移必须逐个模块做，不能整目录删除。 |
| A06 | 旧 `Simulation`（`core/compute/simulation.py:320`）仍被 `SERVICE` 使用；旧 `Scene` 仍在 `core/model/scene.py`。 | 新运行链用 `Runtime`；旧链修 bug 时不要误改新 `Runtime` 的语义。 |
| A07 | `core/model/graph.py` 不是 shim：含 `Node`/`Connection`/`Network` 真实类；契约在 `core/contracts/graph.py`。 | 不要把它加入第 6 节 shim 表；需要协议时看 `core/contracts`。 |
| A08 | `core/model/plugin_sandbox.py` 仍是沙箱实现；`plugins/sandbox.py` 只是薄兼容。 | 改沙箱逻辑去 `core/model/plugin_sandbox.py`，改插件管理去 `plugins/manager.py`。 |
| A09 | `core/equation/` 是 `core/compiler/equations/` 的 shim。 | 新方程代码放 `core/compiler/equations/`；旧 import 保留但不要扩展。 |
| A10 | `core/compute/nodal.py` 是兼容入口，真正电路实现在 `core/compute/circuit/`。 | 不要继续把 `nodal.py` 当主求解器；实现与行号应以 circuit 目录为准。 |
| A11 | `ApplicationServices` 已有 5 个服务和 16 个用例方法，但只被 `bootstrap` 与 `interfaces.http.dependencies` 使用。 | 它是新内核的推荐用例入口；接线前先补 HTTP 适配与测试。 |

### 8.1 文档中容易过时的说法

- “`Scene` 是唯一模型”：新路径是 `core.domain.Model`；`Scene` 是旧模型/适配输入。
- “`Simulation` 是运行入口”：新路径是 `Runtime`；`Simulation` 是 `SERVICE` 旧容器。
- “`core/model/compiled_model.py` 是编译产物实现”：它只是 re-export。
- “`core/compute/analysis.py` 是千行分析实现”：它是 84 行 facade；实现在 `analysis_metrics.py` 等。
- “`plugins.py` 是 767 行插件管理器”：当前 `core/model/plugins.py` 是 14 行 shim；真正管理器是 `plugins/manager.py`（约 915 行）。

---

## 9. 阅读顺序与自检

### 9.1 推荐路线（约半天）

1. [`server.py`](../server.py) 的 `app`/`SERVICE`/`include_router` → 任选一个 `server_control` 路由看请求如何落到旧容器。
2. [`application/services/__init__.py`](../application/services/__init__.py) 看 16 个用例方法；再读 [`simulation.py`](../application/services/simulation.py)。
3. [`core/runtime/runtime.py`](../core/runtime/runtime.py) 的 `__init__`、`initialize`、`step`、`pause`、`reset`。
4. [`core/compiler/compiled_model.py`](../core/compiler/compiled_model.py) → [`compiler.py`](../core/compiler/compiler.py) → [`core/domain/model.py`](../core/domain/model.py)。
5. 按需进入 [`core/compute/circuit/solver.py`](../core/compute/circuit/solver.py)（电路）或 [`core/compute/analysis.py`](../core/compute/analysis.py)（分析）。
6. 最后读第 6、8 节，避免把 shim/遗留当新实现。

### 9.2 自检入口

| 目的 | 位置 |
| --- | --- |
| 架构规则检查 | 仓库根 [`tools/check_architecture.py`](../../tools/check_architecture.py) |
| 文档链接检查 | 仓库根 [`tools/check_docs_links.py`](../../tools/check_docs_links.py) |
| 应用服务测试 | [`netlab/tests/test_application_services.py`](../tests/test_application_services.py) |
| 代码规范 | `NetlabExtras/Private-Docs/netlab/docs/CODE_STANDARDS.md`（内部私有库，不在本仓） |

### 9.3 相关文档

| 文档 | 用法 |
| --- | --- |
| [ARCHITECTURE.md](../../ARCHITECTURE.md) | 概念和分层背景；路径以本文和实际代码为准。 |
| [FINAL_ARCHITECTURE.md](../../docs/architecture/FINAL_ARCHITECTURE.md) | 冻结的最终分层职责与唯一事实源。 |
| [FINAL_DEPENDENCY_RULES.md](../../docs/architecture/FINAL_DEPENDENCY_RULES.md) | 目标依赖规则；与 §2.1 的现状例外对照阅读。 |
| [ARCHITECTURE_MIGRATION_MAP.md](../../docs/architecture/ARCHITECTURE_MIGRATION_MAP.md) | 旧路径到新分层的迁移对照与遗留状态。 |

---

*本文最后一次按 `bd6953c` 工作树核对；行号是当前快照，代码移动后会漂移。发现不一致时，以实际源码为准并更新本文件。*
