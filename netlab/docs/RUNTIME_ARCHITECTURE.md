# Runtime 架构（P4 / 阶段 12）

> 状态：Implemented（2026-12-04）。本文描述已落地的 Model / CompiledModel / Runtime 三层边界、快照与执行流；目标是让 Runtime 可独立创建、步进、快照和恢复，不共享活 Scene 的可变节点。
> 依据：`CORE_ARCHITECTURE_V2_ROADMAP.md:86-95`（P4 验收）、`CORE_MODEL_V2.md`、`ENGINE_SPI_V2.md`、`ENGINE_LIFECYCLE.md`。
> 边界：不改现有 signal/circuit/vector 引擎的数值语义；Runtime 是执行容器，不是新的求解器；插件不得替换内建引擎。

## 1. 三层对象

| 层 | 类型 | 职责 | 生命周期 |
| --- | --- | --- | --- |
| 描述层 | `Model` | 从 Scene 提取不可变 NodeDesc/EdgeDesc 与 blocks，提供深拷贝、指纹、缓存键 | 随工程/模型编辑重建 |
| 编译层 | `CompiledModel` | 校验拓扑与端点、生成执行顺序、变量布局、组件/变量描述、方程结构、装配计划与诊断 | 一次编译产物，可缓存、可复现 |
| 运行层 | `Runtime` | 用编译产物重建独立 Scene/Engine，持有组件运行态，执行 step/reset/snapshot/restore/dispose | 每次运行独立创建 |

三层由 `netlab/core/model/` 下的 `model.py`、`compiled_model.py`、`runtime.py` 实现；`instance_model.py` 提供 `FrozenMapping`、`FrozenSequence`、`deep_freeze`、`deep_thaw`、`stable_fingerprint` 等不可变容器与稳定指纹工具。

## 2. Model 描述层

- `Model` 是 frozen dataclass：`mode`、`integration`、`solve_algebraic`、`nodes`、`edges`、`blocks`、`fingerprint`、`source_revision`。
- `Model.from_scene(scene)` 调用 `scene.to_payload(include_state=False, authored_data=True, include_all_blocks=True)`，因此不把运行时状态带进描述层。
- `Model.from_payload(payload)` 校验 nodes/edges/blocks 类型并构造 NodeDesc/EdgeDesc。
- 指纹排除节点 position/size/appearance 与边 route/waypoints/anchors/layout/appearance：布局变化不改变 `model_fingerprint`，不触发方程缓存失效；拓扑/参数变化才失效。
- `Model.compile()` 只委托 `compile_model(self)`，不持有引擎或运行态。

## 3. CompiledModel 编译层

`CompiledModel`（`compiled_model.py:289`）字段：`mode, integration, solve_algebraic, nodes, edges, blocks, node_index, edge_index, adjacency, order, components, dof_layout, equation_structure, assembly_plan, compiler_version, model_fingerprint, diagnostics, fingerprint`。

- `COMPILER_VERSION = "model-compiler/1.0.0"`。
- `_topological_order` 跳过 `!enabled` 或 `delay` 边；circuit 模式不判断拓扑环（由 MNA 处理），signal 模式检出环则记 `cycle_detected` 诊断并退回声明顺序。
- `dof_layout`：circuit 非 ground 节点按 id 排序生成 `V(node.id)`；支路电流按 inductor → vsource/BRIDGE_VSOURCE_KINDS → vcvs → opamp/comparator 分组生成 `I(edge.id)`；signal 按拓扑序生成 `node.name or node.id`。
- `equation_structure = {method: modified_nodal_analysis | signal_flow, node_equations, branch_equations, variable_count}`。
- `assembly_plan = ("validate_topology", "build_node_components", "build_edge_methods", "build_dof_layout", "initialize_runtime_state")`。
- `manifest()` 是编译产物的规范摘要；`execution_payload()` 只暴露运行需要的 scene payload；`cache_key` 等于编译指纹；`has_errors` 为真时 `create_runtime` 拒绝创建。
- 同一 Model 重复编译得到相同 fingerprint（测试 `test_three_layer_architecture.py`、`test_model_runtime_contract.py` 覆盖）。

## 4. Runtime 运行层

`Runtime`（`runtime.py`）的构造：

1. 读取 `compiled.execution_payload()`，新建独立 `Scene`；
2. 组件状态放入 `_component_states`（`NodeRuntime`），必要时从 `initial_state` 导入；
3. 通过 `create_engine(compiled.mode, scene, plan=compiled)` 创建引擎；旧的两参数工厂仅作为兼容回退；
4. 维护 `_generation`、`_disposed`、`_last_stats`、`_state_dirty` 等运行状态。

关键性质：

- Runtime 不共享活 Scene 的 NodeRecord；调用方传入的 `block_instances` 会逐块克隆，多个 Runtime 之间状态隔离。
- `step(dt, deadline=None)` 只推进自己的引擎；`reset()`、`zero_time()` 不影响其他 Runtime。
- `snapshot()` 返回 frozen `RuntimeSnapshot`，包含 version、mode、model_fingerprint、compiled_fingerprint、generation、state（engine checkpoint + components + clock）与 scene_fingerprint。
- `restore(snapshot)` 先 `verify(model_fingerprint, compiled_fingerprint, ...)`，拒绝模型/编译指纹不匹配的旧快照；`save_snapshot(path)` / `restore_from_file(path)` 使用 `SNAPSHOT_FILE_FORMAT = "netlab-runtime-snapshot-file/1"`。
- `dispose()` 后禁止继续 step/restore；引擎生命周期由 Runtime 管理。

## 5. 执行流

```text
Scene (authored, no runtime state)
  -> Model.from_scene / from_payload
  -> Model.compile() -> CompiledModel (validate, order, dof_layout, diagnostics)
  -> CompiledModel.create_runtime(initial_state=...) -> Runtime (独立 Scene + Engine)
  -> Runtime.step(dt) / reset() / zero_time()
  -> Runtime.snapshot() -> RuntimeSnapshot -> save/restore
```

编译与运行严格分层：Runtime 不重新推导执行顺序/变量布局，直接使用 CompiledModel 的 `plan`；引擎只消费计划。

## 6. 与 Plugin V2 的接口

- 插件注册的 `EquationProviderSpec` / `SolverSpec` 通过 `PluginManager` 的注册表暴露（见 `PLUGIN_ARCHITECTURE_V2.md`）。
- v2 native-lifecycle 插件契约见 `plugin_api/v2`：`PluginModel.compile() -> PluginCompiledModel`，随后 `PluginModel.create_runtime(compiled, *, initial_state=None, block_instances=None, solver_options=None) -> PluginRuntime`；宿主通过鸭子类型调用，不强制继承内部类。
- 插件 Runtime 必须提供 `engine, scene, step, snapshot/restore, dispose` 以及 Scene 所需的 `stats()/reset()/zero_time()/probes()`；插件不得替换 builtin signal/circuit/vector Engine。
- 插件入口是受信任的进程内 Python 代码；权限仍由 `PluginFacade` / `PermissionPolicy` 约束。插件可选的重计算/辅助代码通过 `plugin_sandbox.run_python_sandboxed()` 在独立进程执行，Windows 用 Job Object、POSIX 用 setrlimit 限制内存/CPU/子进程数/打开文件数；这是资源隔离，不是文件/网络强制访问控制。插件中心诊断接口 `/api/plugins/center/diagnostics` 返回 `sandbox` 后端与可用限制。

## 7. Recorder 与 Runtime 分离

- Runtime 不内建 Recorder，也不依赖任何 UI/绘图组件；录制器是 Runtime 外部的消费者。
- 录制器只允许通过 Runtime 的公共接口取数：`Runtime.step(dt)`、`Runtime.time`、`Runtime.stats()`、`Runtime.probes()`、`Runtime.component_state(node_id)`、`Runtime.snapshot()`；不得读取 `Model` / `CompiledModel` 的内部结构，也不得直接修改 Runtime 或 Engine 的私有状态。
- `Runtime.probes()` 返回引擎探针的深拷贝字典，`Runtime.time` 返回当前运行时钟；两者共同构成录制器的采样接口（`Runtime.stats()` 返回引擎统计，可能为空）。
- 现有 `netlab.core.compute.simulation.Recorder` 仍是通用环形缓冲，不引用 Model/CompiledModel；P4 不改变旧 Simulation 路径，新 Runtime 由调用方用上述接口采样。
- 边界测试：`test_recorder_can_sample_runtime_without_touching_compiled_model` 只用 Runtime 的 `time/probes` 推入 Recorder 一帧并断言内容，不把编译产物交给录制器。

## 8. 快照 HTTP API 与桌面入口

- `GET /api/runtime/snapshot`：在 `service.current.lock` 内调用 `runtime.snapshot()`，返回 `{format: SNAPSHOT_FILE_FORMAT, snapshot, sim}`；不写工程文件。
- `POST /api/runtime/snapshot/restore`：请求体 `{format?, snapshot}`；`format` 必须等于 `SNAPSHOT_FILE_FORMAT`，`RuntimeSnapshot.from_payload()` 校验版本/checksum/模型指纹/编译指纹/场景指纹后恢复；失败返回 409/422，不静默接受。
- 前端 `frontend/app/runtime_snapshot.ts` 从“仿真”菜单提供“保存运行态快照…”与“载入运行态快照…”；保存走 `projectDownloadText` 下载 JSON，载入读文件后 POST，成功后刷新状态。
- 边界：快照只覆盖运行态（引擎 checkpoint + 组件状态 + 时钟），不覆盖工程文件/模型编辑；模型、编译产物或场景结构变化后旧快照会被拒绝。

## 9. 验收与测试

- `netlab/tests/test_three_layer_architecture.py`：Model/CompiledModel/Runtime 分离、编译产物可复现、Runtime 独立 Scene、Recorder 仅依赖 Runtime 采样接口。
- `netlab/tests/test_model_runtime_contract.py`：Runtime 快照版本/指纹校验、block 实例隔离。
- `netlab/tests/test_p2a_instance_model.py`、`test_compiled_graph.py`：冻结容器与编译图。
- 现有引擎默认路径未改动；Runtime 通过 `create_engine(..., plan=compiled)` 适配。
