# NetLab 最终架构（冻结版）

> 状态：**目标架构规范已冻结**（2026-12-05，基线 main=e4272c7）；实现验收状态、有条件冻结与遗留项见 [FINAL_ACCEPTANCE.md](FINAL_ACCEPTANCE.md)。
> 本文件是当前架构的唯一事实源；其他文档只能引用本文件，不得复制或改写架构定义。
> 目标结构是"职责边界"而非"文件拆分指标"，禁止创建空模块或为凑目录而拆文件。

## 1. 分层与目录

```text
frontend/
  app/ api/ features/{editor,analysis,workbench,runtime,project,plugin_center}/
  shared/{ui,charts,state,utils}/ assets/ index.html style.css
netlab/
  bootstrap/
  interfaces/
    http/{routers,middleware,schemas,dependencies}/
    desktop/ cli/
  application/{commands,queries,services,dto,ports}/
  core/
    contracts/{model,compiler,runtime,compute,solver}/
    domain/{model,topology,components,ports,units,validation}/
    compiler/{model,topology,equations/{ir,structural,assembly,compiler.py},
              providers/{signal,circuit,vector},cache}/
    runtime/{lifecycle,session,state,clock,scheduler,snapshot}/
    compute/{contracts,solvers/{linear,sparse,nonlinear,time_integration},
             backends/{signal,circuit,vector,fem},analysis,numerical}/
  plugins/{api/{v1,v2},manager,registry,dependencies,permissions,host,rpc,sandbox}/
  infrastructure/{persistence,filesystem,cache,process,logging,observability}/
  compatibility/
extensions/ library/ mathspec/ tools/ docs/ reports/
pyproject.toml requirements.lock Dockerfile docker-compose.yml netlab.spec
README.md ARCHITECTURE.md INSTALL.md CHANGELOG.md
```

## 2. 核心职责

### Domain
- 只描述物理/拓扑：Node、Edge、Port、Component、Connection、Parameters、Topology、Network、Model、Units、Constraints。
- 不持有 Runtime/Engine/UI/FastAPI/FS/求解器引用。
- 可序列化、可指纹、深层不可变。
- 必须分离三种模型：**ProjectDocument**（项目/网络集合/资源引用/元数据）、**SceneDocument**（编辑器位置/大小/外观/布局）、**Model**（物理拓扑/参数/数学行为）。
- UI 布局变化不得使数值编译缓存失效。

### Compiler
- 唯一入口：`compiled = ModelCompiler().compile(model)` → `CompiledModel`。
- CompiledModel 必含：标准化拓扑、索引、组件执行描述、依赖图、变量自由度、诊断、执行计划、模型指纹、编译器版本、数学结构。
- 完全独立、不可变、可复现指纹；非法模型不得创建 Runtime。
- 重复 ID、非法端点、类型不兼容在编译期发现；未知组件不得静默运行；插件组件须注册且通过兼容检查。
- 组件目录通过 Compiler Provider 解析；CompiledModel 不导入 Compute 注册表或具体电路元件。

### Equation IR
- 统一表示代数/微分方程、状态变量、代数变量、输入输出、约束、变量依赖、方程结构、Jacobian、稀疏装配与线性/非线性求解。
- 同时支持 `E xdot + Ax = Bu` 与 `F(x,xdot,u,p,t)=0`；保留电路 MNA 专业装配 `Gv+Bi=s, B^T v-Di=e`。
- 统一数学契约 + 专业 Provider + 专用数值 Backend；EquationCompiler 统一结构分析、方程表示、编译缓存、诊断与求解接口。

### Compute Backend
- 契约生命周期：initialize / step / solve / diagnostics / dispose。
- Backend：SignalBackend、CircuitBackend、VectorBackend、FEMBackend。
- Solver：DenseLinearSolver、SparseLinearSolver、NonlinearSolver、TimeIntegrator、SpecializedSolver。
- 禁止 Runtime/Domain/前端重复数值逻辑。

### Runtime
- 唯一运行态权威：CompiledModel 引用、Backend、RuntimeState、SimulationClock、RuntimeGeneration、输入缓冲、求解器状态、统计、检查点、生命周期。
- 负责初始化、步进、暂停/继续、重置、状态读取、检查点保存/恢复、资源释放、错误处理。
- 必须独立于 Scene/编辑器/ProjectDocument；不创建 UI Scene、不反向修改 ProjectDocument、不维护第二份权威模型。
- 多个 Runtime 可共享 CompiledModel，但不得共享可变运行态；一个 Runtime 失败/销毁/恢复不得污染其他 Runtime。
- Scene 只作为编辑文档/拓扑入口/兼容适配器；Simulation 迁移为应用服务与 Runtime 协调入口，不得成为第二 Runtime。

## 3. 依赖方向

```text
Frontend → Interfaces → Application → (Domain, Runtime)
Domain → Compiler
Compiler → Compute Contracts
CompiledModel → Compute Backend → Numerical Solvers
Infrastructure 实现 Application/Core 外部端口
Plugin 经稳定 Contracts/RPC
```

禁止：Domain→Compute/Runtime；Compute→HTTP/Frontend；Runtime→Scene/FastAPI；Solver→ProjectDocument；Frontend→Python 内部；插件→core 私有。
必须形成单向、可自动检查的 DAG。

## 4. 插件系统
- 统一扫描/发现/加载/卸载/启用/禁用/重载、依赖解析、版本兼容、生命周期、日志诊断、权限声明、事务回滚、异常隔离。
- 内置可信插件可进程内执行；第三方不可信插件必须有独立执行边界。
- 必须区分：Manifest 权限、PluginFacade 能力、进程资源限制、OS 文件系统权限、OS 网络权限。
- 未真实执行测试前不得宣称"已强制隔离"。
- 旧 Plugin API v1/v2 保留兼容与迁移淘汰策略。

## 5. Application Use Cases
CreateProject、LoadProject、SaveProject、ModifyScene、CompileModel、CreateSimulation、StepSimulation、PauseSimulation、ResetSimulation、SaveRuntimeSnapshot、RestoreRuntimeSnapshot、InstallPlugin、EnablePlugin、DisablePlugin、UnloadPlugin、RunAnalysis、ExportResults。
HTTP/桌面/CLI 共用应用服务。

## 6. 持久化
严格区分为三类，各有版本、校验、迁移、错误恢复、原子写入与兼容策略：
- Project Persistence（.netlab 工程，v8）
- Runtime Snapshot（runtime snapshot file v1）
- Compiled Cache
禁止 Runtime 状态混入 .netlab。

## 7. 验收门禁 G1–G10
G1 依赖方向；G2 Model 不可变性与稳定指纹；G3 CompiledModel 独立可复现；G4 Runtime 隔离；G5 EquationCompiler 统一链路；G6 插件生命周期与安全；G7 持久化；G8 前端契约；G9 发行安装；G10 FEM 冻结。
所有门禁必须可在干净环境复跑；CI 全绿只代表构建通过，不代表功能正确。

## 8. 变更规则
任何接口变更必须同时提供：兼容适配器 + 迁移机制 + 自动化测试 + 退出条件。
不得在 main 直接做高风险重构；一 PR 一架构批次；不得覆盖并行会话的 BACKLOG.md / DOCS_INDEX.md。
