# Netlab 架构

> 最后更新：2026-12-06
> 当前架构事实源：[docs/architecture/FINAL_ARCHITECTURE.md](docs/architecture/FINAL_ARCHITECTURE.md)。本文是面向开发者的可读版；两者冲突时以事实源与机器门禁 `docs/contracts/layers.yaml` 为准。

[![Netlab 分层架构](docs/architecture/assets/netlab-layers.svg)](docs/architecture/assets/netlab-layers.html)

## 0. 一句话

Netlab 把“模型描述（Domain）”“编译产物（Compiler/CompiledModel）”“运行态（Runtime）”“纯数值计算（Compute）”拆成四段，前端和 HTTP 只做适配；插件通过稳定的 `plugin_api` 在边界上扩展。

## 1. 目录即分层

```text
netlab/
├─ bootstrap/          组合根：装配 ApplicationServices、桌面/CLI 入口（HTTP app 目标桥接待接通）
├─ interfaces/         适配层：http / desktop / cli（HTTP 路由仍在 netlab/server_*.py 逐步迁入）
├─ application/        用例层：commands / queries / services / dto / ports
│  └─ services/        ApplicationServices、ProjectService、SimulationService、AnalysisService、ResultExportService、PluginService
├─ core/
│  ├─ contracts/       跨层稳定契约：model / compiler / runtime / compute / solver / graph
│  ├─ domain/          纯领域：Model、记录、拓扑、端口、BlockDef；不依赖框架
│  ├─ compiler/        ModelCompiler、CompiledModel、方程编译器、Provider
│  ├─ runtime/         Runtime、RuntimeState、快照与回滚
│  ├─ compute/         纯数值后端：信号流、电路 MNA、分析、FEM、传输函数
│  ├─ model/           兼容层：Scene/Block/Project/UI profile 与历史导入路径
│  ├─ common/          canonical、clock、limits、profiling 等通用工具
│  └─ compatibility/   Scene 适配等过渡代码
├─ plugins/            插件管理：manager、facade、host、rpc、permissions、sandbox
├─ plugin_api/         稳定插件 API：v1 / v2
├─ plugin_center/      应用内插件中心（扫描、配置、诊断）
├─ infrastructure/     文件系统、持久化等基础设施
├─ server.py           现有 FastAPI 入口（include server_* 路由）
├─ server_*.py         按领域拆分的 HTTP 路由（逐步迁入 interfaces/http）
├─ run.py              浏览器启动入口
└─ desktop/            桌面窗口壳（pywebview）
```

分层方向固定为：

```text
interfaces → application → core
                 │
                 ├─ COMPILER → COMPILEDMODEL
                 ├─ RUNTIME
                 └─ COMPUTE
core 只能依赖 core 内部允许的子包；不得反向依赖 interfaces / application / server / desktop / plugins。
```

## 2. 总体形状

```mermaid
flowchart LR
  U[浏览器 / 桌面窗口] --> I[interfaces：HTTP / desktop]
  I --> A[application：ApplicationServices]
  A --> C[compiler：ModelCompiler]
  A --> R[runtime：Runtime]
  C --> D[domain：Model / 拓扑 / 记录]
  C --> P[compiled：CompiledModel]
  P --> R
  R --> N[compute：信号流 / 电路 / FEM / 分析]
  A --> S[infrastructure：工程与快照持久化]
  PL[plugins：PluginManager / PluginFacade] -. 扩展引擎 .-> R
  PL -. 节点/连接/元件/分析 .-> N
```

更细的交互版本：[分层架构图](docs/architecture/assets/netlab-layers.html)（[SVG](docs/architecture/assets/netlab-layers.svg)）；一次运行的调用链见[运行数据流](docs/architecture/assets/runtime-dataflow.html)（[SVG](docs/architecture/assets/runtime-dataflow.svg)）；Runtime 状态变化见[生命周期图](docs/architecture/assets/runtime-lifecycle.html)（[SVG](docs/architecture/assets/runtime-lifecycle.svg)）。

## 3. 场景数据模型

### 3.1 工程文件（version 8）

工程文件 `*.netlab` 是 JSON，`version: 8`。顶层字段：

- `project`：工程元信息（名称、说明、创建/修改时间等）；
- `scene`：节点与连接，节点含 `id`、`kind`、`position`、`params`、`ports`，连接含 `id`、`from`、`to`、`params`；
- `checksum`：工程内容校验（Project 负责），用于完整性与外部引用判断；
- `ui`：可选的视图状态（缩放、平移、选择）与 `netlab-ui/1` profile；
- `runtime`：可选运行态快照引用/内嵌数据（`netlab-runtime-snapshot-file/1`）。

### 3.2 Project / Scene / Model 三分离

- **Project**（`netlab/core/model/project.py`，兼容层）：工程文件读写、校验和、版本迁移；`PROJECT_VERSION = 8`。
- **Scene**（`netlab/core/model/scene.py`，兼容层）：编辑态的工作台场景，持有节点、连接、记录与 UI 布局；`Scene.ensure_engine()` 负责把场景装配成 Runtime。
- **Model**（`netlab/core/domain/model.py:25`）：编译输入，只含物理与拓扑（节点描述、连接描述、块定义、参数），**不含** UI 布局、选择状态、视口。`Model.from_scene(scene)` 与 `Model.from_payload(payload)` 负责边界转换；`Model.fingerprint` 不随节点拖动而变。

这条边界的意义：布局变化不会使编译缓存失效；同一个 Model 可以被不同前端或不同 Runtime 复用。

### 3.3 Block / 子图

`BlockDef`、`PortDef`、`BlockStore` 位于 `netlab/core/domain/blockdefs.py`（PortDef:48、BlockDef:97、BlockStore:205、validate_block_structure:281）；`netlab/core/model/blocks.py` 与 `netlab/core/compute/circuit_modules.py` 只做兼容导入。Block 是“可复用的子图定义”，`BlockRuntime` 负责实例化并把子图内节点映射到外层端口；限制：最大深度 6、节点 200、边 600、端口 32、定义数 128。

## 4. 编译与运行

### 4.1 ModelCompiler：唯一编译入口

`netlab/core/compiler/compiler.py:32` 的 `ModelCompiler.compile(model, *, solver_options=None) -> CompiledModel` 是唯一入口：

1. `model.to_payload()` 取得纯数据；
2. 建立独立的 `NodeDesc` / `EdgeDesc` 副本，做类型、端口、拓扑校验；
3. 解析 Block、建立索引、邻接表与拓扑序；
4. 计算代数环/强连通分量（SCC）与延迟切分；
5. 生成方程结构、装配计划与 `equation_program`；
6. 产出不可变 `CompiledModel`（`netlab/core/compiler/compiled_model.py:57`，`@dataclass(frozen=True)`）。

`CompiledModel` 字段包括 `mode`、`integration`、`solve_algebraic`、`nodes`、`edges`、`blocks`、`node_index`、`edge_index`、`adjacency`、`order`、`components`、`dof_layout`、`equation_structure`、`assembly_plan`、`compiler_version`、`model_fingerprint`、`diagnostics`、`fingerprint`、`equation_program`。它不导入 Compute，也不持有 Runtime。

### 4.2 Runtime：运行态唯一权威

`netlab/core/runtime/runtime.py:175` 的 `Runtime` 只接收 `CompiledModel`，在 `initialize()` 中装配运行态；`netlab/core/runtime/state.py:23` 的 `RuntimeState` 保存时钟、节点状态、记录缓冲、代数环状态与快照数据。

- `Runtime.step()` 推进一个时间步：按拓扑序计算节点，处理代数环延迟，提交事务，写入记录；
- `Runtime.pause()` / `resume()` / `paused` 控制运行；
- `Runtime.snapshot()` / `restore()` 生成和恢复 `netlab-runtime-snapshot-file/1`；
- Runtime 不创建 Scene，也不通过 `Scene` 做装配；Scene 只在 `Scene.ensure_engine()` 这一兼容入口调用 Runtime。

### 4.3 两种计算内核

**信号流 / 矢量**：`netlab/core/model/graph.py` 的 `Network`（兼容层）持有节点与连接，`step()` 按拓扑序求值；节点是 `NodeData`/`NodeCompute`，连接是 `ConnectionCompute`，统一上下文为 `netlab/core/contracts/graph.py:16 ComputeContext`。代数环通过延迟边切断，事务保证一步内状态一致。

**电路**：`netlab/core/compute/circuit/solver.py:133 CircuitSolver` 做 MNA 装配与稀疏求解；`netlab/core/compute/circuit/elements.py:16 CircuitElement` 定义元件契约。Newton-Raphson 外层迭代，gmin stepping / source stepping 处理难收敛；支持 DC 工作点、AC 小信号扫频与 Bode；三种积分方法：梯形、后向欧拉、Gear2（BDF2）。

### 4.4 复数分析（R39）

`netlab/core/compute/analysis.py` 与 `core/compute/transfer.py` 提供统一频响入口；复数图求解 `(I-W(jω))y=b`，电路侧走复数 MNA，延迟用精确 `e^{-jωT}`。前端由 `frontend/app/analysis.ts` 发起请求、`analysis_workbench.ts` 渲染分析结果；`ac_analysis.ts` 只是电路分析窗口外壳，三者都不在浏览器里重算。

### 4.5 插件引擎

`netlab/core/model/engine_registry.py` 的 `EngineRegistry` 按 `mode` 选择引擎：内置 `signal`/`circuit`/`vector` 不可替换；插件可通过 `PluginContext.register_engine()`（`netlab/plugin_api/v1/__init__.py:308`）注册新的 mode，由 `_PluginRuntime` 适配为 Runtime 可用的引擎。插件引擎生命周期见[生命周期图](docs/architecture/assets/runtime-lifecycle.html)。

## 5. 参数、元件与扩展

- **参数系统**：节点/连接参数支持数值、布尔、枚举、字符串、文件/曲线引用；声明在 `ParamSpec`，校验在编译期完成，运行期只读。
- **元件库**：`netlab/core/domain/components.py` 与 `core/domain/ports.py` 定义元件与端口；电路元件在 `core/compute/circuit/elements.py` 与 `elements_*.py` 中实现。
- **公式与方程**：`netlab/core/compiler/equations/` 是方程 IR、解析、装配与后端；`core/equation/` 是兼容 shim（`from ..compiler.equations... import *`），不要再新增实现。
- **插件**：`netlab/plugins/manager.py:259 PluginManager` 负责 manifest 校验、依赖拓扑、加载与生命周期；`netlab/plugins/plugin_facade.py` 暴露给插件的门面；`plugin_api/v1`/`v2` 是稳定接口；`plugin_center/` 提供应用内管理。

## 6. 线程与数据流

- HTTP/桌面主线程只处理请求与 UI；仿真在 `SimulationService` 管理的 Runtime 线程中推进，计算任务通过 `core/compute/analysis.py:44 run_with_timeout` 隔离超时。
- 记录缓冲：Runtime 每步把节点/连接记录写入环形缓冲；前端通过 `/api/live` 与 `/api/records` 拉取增量，按时间轴回放。
- 快照：`GET /api/runtime/snapshot` 导出、`POST /api/runtime/snapshot/restore` 恢复；文件格式 `netlab-runtime-snapshot-file/1`。
- 前端数据流：`frontend/index.html` → `frontend/app/app.js`（模块入口）→ 各 feature 模块；TypeScript 编译为 `frontend/app.js`，不直接访问 Python 内部对象，只走 HTTP API。

## 7. 前端

```text
frontend/
├─ index.html            单页外壳
├─ style.css             主题与布局
├─ app/                  TypeScript 源码（编辑器、图表、分析、工作台）
├─ app.js                esbuild 构建产物
└─ desktop-shim.js       桌面窗口注入
```

前端只负责编辑、显示与交互：不实现求解器，不持有权威运行态；所有计算通过 HTTP API 交给后端。UI profile（`netlab-ui/1`）与主题令牌在 `frontend/app/` 内解析，simple/professional 模式共用同一套场景数据。

## 8. 依赖规则

机器门禁：`docs/contracts/layers.yaml`；说明见 [docs/architecture/FINAL_DEPENDENCY_RULES.md](docs/architecture/FINAL_DEPENDENCY_RULES.md)。

| 层 | 允许依赖 | 禁止 |
| --- | --- | --- |
| `core.domain` | 仅标准库与 `core.common` | compute / runtime / model.scene / application / interfaces / infrastructure / plugins |
| `core.contracts` | 仅标准库与 `core.common` | 其他 core 子包 |
| `core.compiler` | `core.domain`、`core.contracts`、`core.common` | compute / runtime / interfaces / application / server / desktop |
| `core.runtime` | `core.contracts`、`core.compiler.compiled_model`、`core.common` | model.scene / interfaces / application / server / desktop |
| `core.compute` | `core.contracts`、`core.domain`、`core.common` | interfaces / application / server / desktop / plugins |
| `application` | `core`、`infrastructure`、`plugins`（经端口） | interfaces / server / desktop |
| `interfaces` | `application`、`bootstrap` | core 实现细节 |
| `plugins` | `plugin_api`、`core.contracts` | server / desktop / interfaces |

`netlab/core/model/` 是明确的兼容层：允许保留 Scene/Block/Project 与历史导入路径，但不得成为新实现的家；兼容项退出条件见 [docs/architecture/ARCHITECTURE_MIGRATION_MAP.md](docs/architecture/ARCHITECTURE_MIGRATION_MAP.md) 与 [docs/architecture/CLEANUP_RECORD.md](docs/architecture/CLEANUP_RECORD.md)。

## 9. 想改功能去哪

| 想做的事 | 去哪里 |
| --- | --- |
| 改节点/连接求值 | `netlab/core/compute/methods.py`、`core/model/graph.py`（兼容层） |
| 改电路元件或求解器 | `netlab/core/compute/circuit/`（`solver.py`、`elements*.py`） |
| 改编译流程或校验 | `netlab/core/compiler/compiler.py`、`core/domain/validation.py` |
| 改运行态行为 | `netlab/core/runtime/runtime.py`、`core/runtime/state.py` |
| 改 HTTP 接口 | `netlab/server.py` 与 `netlab/server_*.py`（逐步迁 `netlab/interfaces/http/`） |
| 改应用用例 | `netlab/application/services/` |
| 改插件机制 | `netlab/plugins/`、`netlab/plugin_api/`、`netlab/plugin_center/` |
| 改前端界面 | `frontend/app/`（改后运行 `npm run build`） |
| 加架构门禁 | `docs/contracts/layers.yaml`、`tools/check_architecture.py` |

## 10. 不变式

1. `ModelCompiler` 是唯一编译入口，`CompiledModel` 不可变且不导入 Compute。
2. Runtime 只从 `CompiledModel` 装配，不创建 Scene；Scene 只在兼容入口 `Scene.ensure_engine()` 使用。
3. Domain 不依赖任何外层；Compute 不接触 HTTP / 应用 / 插件。
4. 前端只显示与交互，不实现求解器；所有权威计算在后端。
5. 插件是进程内受信代码，不是 OS 级安全沙箱；资源沙箱只限资源，不替代文件/网络隔离。
6. 每个工程文件写当前 `version: 8`；旧版本迁移集中在 `core/model/project.py`。
7. 兼容层只能 re-export 或适配，不得新增业务逻辑；退出条件必须记录在迁移映射中。

## 相关文档

- [docs/architecture/FINAL_ARCHITECTURE.md](docs/architecture/FINAL_ARCHITECTURE.md) —— 目标架构与职责冻结
- [docs/architecture/FINAL_DEPENDENCY_RULES.md](docs/architecture/FINAL_DEPENDENCY_RULES.md) —— 依赖白名单与绝对禁止
- [docs/architecture/DEPENDENCY_GRAPH.md](docs/architecture/DEPENDENCY_GRAPH.md) —— 层图与门禁结果
- [docs/architecture/FINAL_ACCEPTANCE.md](docs/architecture/FINAL_ACCEPTANCE.md) —— 验收项与未闭合项
- [netlab/docs/CODE_GUIDE.md](netlab/docs/CODE_GUIDE.md) —— 代码地图与关键调用链
- [netlab/docs/MATH.md](netlab/docs/MATH.md) —— 数学原理总览
