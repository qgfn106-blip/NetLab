# NetLab 最终架构（冻结版）

> 状态：**核心分层职责已冻结**（2026-12-06，main=`bd6953cd8f0ceabe756d1ba6e588c77a0786106f`）；实现验收状态、有条件冻结与遗留项见 [FINAL_ACCEPTANCE.md](FINAL_ACCEPTANCE.md)。
> 本文件是当前架构的唯一事实源；其他文档只能引用本文件，不得复制或改写架构定义。
> 目标结构是“职责边界”而非“文件拆分指标”，禁止创建空模块或为凑目录而拆文件。

## 1. 已实现的分层与目录

```text
frontend/
  app/                     # 前端 TypeScript 源码（编辑器、分析、工作台、图表）
  index.html  style.css  app.js  desktop-shim.js
netlab/
  bootstrap/               # 组合根
  interfaces/              # http/app.py、desktop/、cli/；HTTP 路由逐步从 server_*.py 迁入
  application/
    commands/ queries/ dto/ ports/
    services/{__init__,project,simulation,analysis,results,plugin}.py
  core/
    contracts/{model,compiler,runtime,compute,solver,graph}.py
    domain/{model,instances,topology,ports,components,blockdefs,records,units,validation}.py
    compiler/{compiler,compiled_model,contracts}.py
      equations/{ir,structural,assembly,compiler,backend,providers}.py
      providers/{signal,circuit,vector}.py
    runtime/{runtime,state}.py
    compute/{analysis,methods,nodal,statespace,transfer,simulation,...}.py
      circuit/{solver,elements,...}.py  fem/  math_accel/
    model/                 # 兼容层：scene / blocks / blocklib / project / ui_profile / engine_registry
    common/  compatibility/  equation/（兼容 shim）
  plugins/{manager,facade,host,rpc,permissions,sandbox,...}.py
  plugin_api/{v1,v2}/
  plugin_center/
  infrastructure/{filesystem,persistence,...}/
  server.py  server_*.py  run.py  desktop/  tests/  docs/
extensions/  tools/  docs/  reports/
pyproject.toml  README.md  ARCHITECTURE.md  INSTALL.md  CHANGELOG.md
```

说明：`core/model/` 不是新的业务层，而是 Scene/Block/Project/UI profile 与历史导入路径的兼容层；所有新实现应在 `core/domain`、`core/compiler`、`core/runtime`、`core/compute`。`interfaces/http/` 目前只有 `app.py`，HTTP 主体仍在 `netlab/server.py` + `server_*.py`，这是已知的 A06 迁移遗留。

## 2. 核心职责

### Domain
- 只描述物理/拓扑：Node、Edge、Port、Component、Connection、Parameters、Topology、Network、Model、Units、Constraints。
- 不持有 Runtime/Engine/UI/FastAPI/FS/求解器引用。
- 可序列化、可指纹、深层不可变。
- 必须分离三种模型：**ProjectDocument**（项目/网络集合/资源引用/元数据）、**SceneDocument**（编辑器位置/大小/外观/布局）、**Model**（物理拓扑/参数/数学行为）。
- UI 布局变化不得使数值编译缓存失效；`Model.from_scene` 不复制布局与选择态。

### Compiler
- 唯一入口：`compiled = ModelCompiler().compile(model)` → `CompiledModel`（`netlab/core/compiler/compiler.py:32`）。
- CompiledModel 必含：标准化拓扑、索引、组件执行描述、依赖图、变量自由度、诊断、执行计划、模型指纹、编译器版本、数学结构（`netlab/core/compiler/compiled_model.py:57`）。
- 完全独立、不可变、可复现指纹；非法模型不得创建 Runtime。
- 重复 ID、非法端点、类型不兼容在编译期发现；未知组件不得静默运行；插件组件须注册且通过兼容检查。
- 组件目录通过 Compiler Provider 解析；CompiledModel 不导入 Compute 注册表或具体电路元件。

### Equation IR
- 统一表示代数/微分方程、状态变量、代数变量、输入输出、约束、变量依赖、方程结构、Jacobian、稀疏装配与线性/非线性求解。
- 同时支持 `E xdot + Ax = Bu` 与 `F(x,xdot,u,p,t)=0`；保留电路 MNA 专业装配 `Gv+Bi=s, B^T v-Di=e`。
- 统一数学契约 + 专业 Provider + 专用数值 Backend；EquationCompiler 统一结构分析、方程表示、编译缓存、诊断与求解接口（`netlab/core/compiler/equations/compiler.py:106`）。

### Compute Backend
- 契约生命周期：initialize / step / solve / diagnostics / dispose。
- Backend：SignalBackend、CircuitBackend、VectorBackend、FEMBackend。
- Solver：DenseLinearSolver、SparseLinearSolver、NonlinearSolver、TimeIntegrator、SpecializedSolver。
- 禁止 Runtime/Domain/前端重复数值逻辑。

### Runtime
- 唯一运行态权威：CompiledModel 引用、Backend、RuntimeState、SimulationClock、RuntimeGeneration、输入缓冲、求解器状态、统计、检查点、生命周期（`netlab/core/runtime/runtime.py:175`）。
- 负责初始化、步进、暂停/继续、重置、状态读取、检查点保存/恢复、资源释放、错误处理。
- 必须独立于 Scene/编辑器/ProjectDocument；不创建 UI Scene、不反向修改 ProjectDocument、不维护第二份权威模型。
- 多个 Runtime 可共享 CompiledModel，但不得共享可变运行态；一个 Runtime 失败/销毁/恢复不得污染其他 Runtime。
- Scene 只作为编辑文档/拓扑入口/兼容适配器；Simulation 迁移为应用服务与 Runtime 协调入口，不得成为第二 Runtime。

### Application / Interfaces
- `ApplicationServices`（`netlab/application/services/__init__.py:11`）是统一用例门面：CreateProject / LoadProject / SaveProject / CompileModel / CreateSimulation / StepSimulation / PauseSimulation / ResetSimulation / SaveRuntimeSnapshot / RestoreRuntimeSnapshot / InstallPlugin / EnablePlugin / DisablePlugin。
- HTTP/桌面/CLI 只做协议适配与 DTO 转换；不直接 import Domain 内部实现。

### Plugins
- 插件是受信任的进程内 Python 代码，不是 OS 级安全沙箱；`PluginManager` 负责 manifest 校验、依赖拓扑、入口执行、能力校验、注册表安装/卸载与状态展示。
- `plugin_api.v1` / `v2` 是稳定接口；插件能力包括节点/连接/元件/分析/数据格式/面板/视觉/模板/独立引擎。
- 辅助重计算可通过 `PluginContext.run_sandboxed()` 使用进程级资源沙箱（超时、内存、CPU、进程数、文件数）；不做文件/网络强制隔离。

## 3. 依赖方向

```text
Frontend → Interfaces → Application → Core
Application → Infrastructure（通过 Ports）
Application → Plugins（通过 Plugin Host Port）
Compiler → Domain、Compiler Providers（Provider 在编译期读取 Compute 的元件/方法目录）
CompiledModel → 独立、不可变，不 import Compute / Runtime
Runtime → CompiledModel、RuntimeState、Compute Backend 契约
Infrastructure ⇢ Application/Core Ports（实现，不反向）
Plugin → 稳定 Contracts / RPC / plugin_api
```

详细白名单与禁止项见 [FINAL_DEPENDENCY_RULES.md](FINAL_DEPENDENCY_RULES.md)；分层图见 [DEPENDENCY_GRAPH.md](DEPENDENCY_GRAPH.md)。

## 4. 一致性约束

1. 任何跨层调用必须经 `core/contracts` 或显式 Port；不得以“同包方便”为由直连实现。
2. `core/model/` 只能被旧调用方或兼容适配器使用；新架构模块不得把它当作实现依赖。
3. 新增的兼容入口必须在 [ARCHITECTURE_MIGRATION_MAP.md](ARCHITECTURE_MIGRATION_MAP.md) 登记删除条件。
4. `docs/contracts/layers.yaml` 是机器可读的唯一白名单；文档与代码冲突时先改代码/白名单，再同步文档。
5. 架构验收状态以 [FINAL_ACCEPTANCE.md](FINAL_ACCEPTANCE.md) 为准；“核心冻结”不等于所有外围迁移已完成。
