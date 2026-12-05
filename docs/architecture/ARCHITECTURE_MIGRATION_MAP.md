# NetLab 架构迁移矩阵

> 迁移起点：main=e4272c7（2026-12-05）；当前验收基线：main=bd6953c（2026-12-06）。状态含义：done=已迁移并有测试；partial=新入口已建立但旧实现/调用方仍在；compat=仅保留兼容；planned=待迁移。
> 迁移原则：先找原实现→列全部调用者→确认真实职责→划新归属→定新接口→迁移唯一实现→留兼容入口→改调用方→架构边界测试→新旧对拍→删除重复实现→更新文档。

## 一、核心模块归属

| 现有位置 | 目标归属 | 职责 | 状态 |
|---|---|---|---|
| netlab/core/domain/{model,instances,topology,validation,units,components,ports}.py + netlab/core/contracts/graph.py | netlab/core/domain、netlab/core/contracts | 物理拓扑、不可变容器、纯拓扑/校验/单位、计算回调契约 | **done**：Model/NodeDesc/EdgeDesc/NodeRecord/EdgeRecord/PortSpec/PINS 已迁入；ComputeContext/NodeData 等回调契约在 contracts；旧 core/model 同名文件为 shim |
| netlab/core/compiler/{contracts,compiled_model,compiler}.py + providers/ | netlab/core/compiler | 唯一 ModelCompiler/CompiledModel 与组件 Provider | **done**：compile 链唯一入口；CompiledModel 不导入 Compute；旧 compiled_model 为 shim |
| netlab/core/compiler/equations/* | netlab/core/compiler/equations | Equation IR、结构分析、装配与方程编译 | **done（编译契约）**：每次 ModelCompiler.compile 均生成 equation_program；旧 core/equation 为 shim |
| netlab/core/model/engine_registry.py | netlab/core/compiler 装配入口 + bootstrap | EngineAssembly 三阶段装配 | partial：内建模式走 Model.from_scene→ModelCompiler→RuntimeState；插件引擎仍走 create_engine 兼容分支 |
| netlab/core/runtime/{runtime,state}.py | netlab/core/runtime | RuntimeState 与唯一运行态权威 | **done**：Runtime 不再创建 Scene，内部 RuntimeState 纯数据；旧 core/model/runtime.py 为 shim |
| netlab/core/model/scene.py | netlab/core/compatibility/scene_adapter.py + frontend/app/ | 编辑文档/拓扑入口/兼容适配器 | compat：ensure_engine 与运行态镜像保留，供旧接口与桌面/HTTP 调用 |
| netlab/core/model/project.py（ProjectDocument） | netlab/core/domain + netlab/infrastructure/persistence | 项目/网络集合/资源引用/元数据 | partial：ProjectRepository 已在 netlab/infrastructure/persistence 建立，核心解析仍由 core/model/project 承担 |
| netlab/core/model/networks.py、graph.py、blocks.py、blocklib.py、templates.py、scene_engines.py | netlab/core/domain + netlab/core/compiler | 拓扑、图算法、块库与模板 | partial：BlockDef/PortDef/BlockStore 已迁到 core/domain/blockdefs.py；graph/networks/project/templates 仍保留在 core/model 作为工程/模板兼容实现，未完成全量 Domain 迁移 |
| netlab/plugins/{manager,host,registry,dependencies,permissions,facade,sandbox,rpc}.py | netlab/plugins | 插件生命周期、依赖、权限、进程边界 | **done（管理器）**：manager/host/registry/permissions/facade 已迁入；真实实现 `core/model/plugin_sandbox.py` 因测试兼容暂留，`netlab/plugins/sandbox.py` 为 re-export |
| netlab/core/compute/* | netlab/core/compute | 数值后端与求解器 | partial：算法与引擎保留；契约已由 core/contracts 提供，专业 Backend 适配仍待逐项接入 |
| netlab/core/common/* | netlab/core/contracts + infrastructure/logging | 通用错误、限制、日志 | partial：limits 保留，logging/observability 已有基础设施入口 |

## 二、接口与外围

| 现有位置 | 目标归属 | 状态 |
|---|---|---|
| netlab/server.py + netlab/server_* 路由 | netlab/interfaces/http/ | partial：`interfaces/http/app.py` 已建立，实际路由仍由 server_* 提供 |
| netlab/desktop/ | netlab/interfaces/desktop | partial：入口已转发，桌面壳仍直接依赖旧 server_host |
| netlab/plugin_api/{v1,v2} | netlab/plugin_api/{v1,v2}（稳定接口，不迁入 plugins） | **done**：稳定 API 包保留，plugins 通过门面适配 |
| netlab/plugin_center/ | netlab/plugins/{registry,dependencies,permissions} | **done**：生产导入已改 plugins.manager；旧包保留 UI 适配 |
| netlab/core/compute/simulation.py（Simulation） | netlab/application/services + netlab/core/runtime | partial：`SimulationService` 已提供 Runtime 驱动入口；旧 Simulation 保留为兼容路径 |
| netlab/vscode_bridge.py、plotkit_bridge.py | netlab/interfaces 适配器 | partial：作为外围适配器保留，未进入核心依赖 |

## 三、Batch 0–8 执行状态

- Batch 0 事实基线+架构冻结：**done**；FINAL_ARCHITECTURE.md、FINAL_DEPENDENCY_RULES.md、本矩阵、新增 FEM 冻结与健康检查工具。
- Batch 1 发布工程与依赖收敛：**done**：setup.py build_py 复制 frontend→netlab/static 与 extensions→netlab/_bundled；wheel `netlab-3.20.2-py3-none-any.whl`（721 files，sha256 e733edf…）在干净 venv 安装后 healthcheck `passed=true`；记录见 docs/BUILD_AND_PACKAGING.md。
- Batch 2 Domain/Model 收敛：**done（核心）**：Model/records/instances 已迁 domain；ProjectDocument/SceneDocument/Model 三分离仍有兼容层。
- Batch 3 CompiledModel/Compiler 统一：**done**：唯一 ModelCompiler/CompiledModel，Provider 化 circuit/signal/vector；CompiledModel 不依赖 Compute。
- Batch 4 Runtime/Compute 解耦：**done（核心）**：Runtime 使用 RuntimeState，不创建 Scene；多实例隔离与快照测试通过；Scene 兼容镜像保留。
- Batch 5 EquationCompiler/数值链路统一：**partial**：Equation IR 已进入每次 compile，signal-flow/circuit-mna Provider 已生成并可结构分析；实际数值执行仍由专业 Engine/Backend 承担，新旧数值对拍尚无独立门禁（既有 evals 作为基线）。
- Batch 6 插件系统收敛：**done（管理器）**：统一扫描/加载/启停/卸载/重载、依赖与权限入口已落 netlab/plugins；真实 OS 沙箱边界仍明确标注为受限。
- Batch 7 Application/Interfaces/Frontend 收敛：**partial**：Application Services/Commands/Queries/Ports、Infrastructure、Interfaces 骨架、bootstrap 已建立；HTTP 路由实现与 frontend 目录重组未完成。
- Batch 8 最终清理+统一验收：**done（交付物齐全）**：架构门禁 A1/A2/A3/A6/A7 全 0、FEM 冻结 passed、全量 pytest 通过、科学验证/性能/插件兼容/发行安装报告已落盘；正式冻结判定与遗留项见 docs/architecture/FINAL_ACCEPTANCE.md。

## 四、验收与清理证据

- 清理记录：docs/architecture/CLEANUP_RECORD.md
- 自动检查与门禁：docs/architecture/AUTOMATED_CHECKS.md
- 科学验证：docs/validation/SCIENTIFIC_VALIDATION.md
- 性能基线：docs/validation/PERFORMANCE_BASELINE.md
- 插件兼容：docs/validation/PLUGIN_COMPATIBILITY.md
- 发行安装：docs/BUILD_AND_PACKAGING.md
- 最终验收与十问：docs/architecture/FINAL_ACCEPTANCE.md
- 依赖图：docs/architecture/DEPENDENCY_GRAPH.md

## 五、兼容清单（必须登记）

| 兼容入口 | 原接口 | 新接口 | 退出条件 |
|---|---|---|---|
| netlab/core/model/compiled_model.py | compile_model()/CompiledModel | netlab/core/compiler/compiled_model.compile_model()/CompiledModel | 全仓无旧 import 且 DeprecationWarning 不再出现 |
| netlab/core/model/model.py、instance_model.py、records.py | Model/NodeDesc/EdgeDesc/NodeRecord | netlab/core/domain 同名实现 | 全仓无旧 import |
| netlab/core/model/runtime.py | Runtime/RuntimeSnapshot | netlab/core/runtime/runtime.py | 全仓无旧 import |
| netlab/core/equation/* | EquationCompiler 等 | netlab/core/compiler/equations/* | 全仓无旧 import |
| netlab/core/model/plugins.py、plugin_facade.py、plugin_permissions.py | PluginManager/PluginFacade/PermissionPolicy | netlab/plugins/* | 全仓无旧 import |
| netlab/core/compatibility/scene_adapter.py | Scene → initial_state | CompiledModel.create_runtime(initial_state=...) | Runtime 不再创建 Scene（已完成） |
| netlab/core/model/engine_registry.py create_engine/assemble_engine | Scene → Engine | ModelCompiler → CompiledModel → Runtime | 所有调用方改用 ModelCompiler/Runtime |
| netlab/plugin_api/v1、v2 | 旧插件 API | netlab/plugins/api | 兼容测试覆盖 + 公告弃用版本 |
