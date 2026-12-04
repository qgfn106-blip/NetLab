# 插件架构 V2（P4 / 阶段 12）

> 状态：Implemented（2026-12-04）。本文描述 plugin_api v1 → v2 的加性注册协议、生命周期、冲突/启用规则与外部机械域示例。
> 依据：`CORE_ARCHITECTURE_V2_ROADMAP.md:86-95`（P4 验收）、`ENGINE_SPI_V2.md`、`RUNTIME_ARCHITECTURE.md`。
> 边界：插件入口是受信任的进程内 Python 代码；辅助重计算可调用 `PluginContext.run_sandboxed()` 在独立进程做资源隔离（非文件/网络强制隔离）。v2 不替换内建 signal/circuit/vector 引擎，不改变默认编译路径。

## 1. 版本与兼容

| plugin_api | 宿主行为 |
| --- | --- |
| 1.x | `PluginContext`（v1）与既有能力注册；EngineSpec 走 v1 适配器 |
| 2.0 | `PluginContextV2`，在 v1 全部能力之上增加 Domain/Component/PortType/EquationProvider/Solver 声明式注册 |

`PluginManifest.from_payload` 只接受 `netlab-plugin/1` schema，`plugin_api` 主版本必须为 1 或 2；能力必须非空且属于宿主 `CAPABILITIES`。v2 是加性扩展：v1 插件、v1 EngineSpec 与 v1 导入路径保持不变。

## 2. 能力矩阵

| 能力 | 注册方法 | 宿主注册表 | v1 | v2 |
| --- | --- | --- | --- | --- |
| compute / method / element | `register_compute/method/element` | `COMPUTE_SPECS` / `METHOD_SPECS` / `ELEMENT_SPECS` | ✓ | ✓ |
| analysis / data_io / panel / template / visual | 对应 `register_*` | 分析注册表 / 本地字典 | ✓ | ✓ |
| engine | `register_engine_spec` | `EngineRegistry`（禁止替换 builtin） | ✓ | ✓ |
| domain | `register_domain(DomainSpec)` | `PluginManager.domains` | — | ✓ |
| component | `register_component(ComponentSpec)` | `.components` | — | ✓ |
| port_type | `register_port_type(PortTypeSpec)` | `.port_types` | 本地 facade 字典 | ✓ 且进入宿主注册表 |
| equation_provider | `register_equation_provider(EquationProviderSpec)` | `.equation_providers` | — | ✓ |
| solver | `register_solver(SolverSpec)` | `.solvers` | — | ✓ |

`PluginFacade.register_port_type` 在 v1 中只写本地 `port_types`；P4 起同时 `_stage("port_type", spec)`，宿主才能收到。原有本地字典保留用于兼容。

## 3. v2 声明式规格

`netlab/plugin_api/v2/__init__.py` 新增 frozen dataclass：

- `DomainSpec(id, label, description="", quantities=(), version="1.0")`
- `PortTypeSpec(name, label, domain="", unit="", dimension="", description="", physical_quantity="")`
- `ComponentSpec(kind, label, domain, description="", params=(), ports=(), equation_provider="")`
- `EquationProviderSpec(name, label, description="", modes=(), factory=None, version="1.0")`
- `SolverSpec(kind, label, description="", factory=None, linear=True)`

`PluginContextV2(PluginContext)` 提供五个注册方法，全部走 v1 的 `_register` → `PluginFacade._stage` 路径，因此 manifest 能力声明校验、staging 顺序和 sink 行为与 v1 一致。

## 4. 生命周期与隔离

`PluginManager.scan(load=True)` 的加载顺序：

1. 读取并校验 `plugin.json`（schema/id/version/plugin_api/netlab/entry/capabilities/dependencies/permissions）；
2. 按依赖拓扑排序；依赖必须已加载且版本满足；
3. `PermissionPolicy.validate(manifest.permissions)`；
4. import 插件模块，按 `plugin_api` 主版本创建 `PluginContext` 或 `PluginContextV2`；
5. 执行入口函数，遍历 `context.registrations`：能力必须在 manifest 声明中，再 `_install`；
6. 任一步异常：`_rollback_record` 逆序撤销已装能力并置 `error`，不留半装状态。

规则：

- **冲突**：同一注册表重复 key 拒绝（`ValidationError`），不会静默覆盖；`engine` 分支额外禁止替换 signal/circuit/vector 内置引擎。
- **显式启用**：插件状态存 `plugins_state.json`（`LOCKFILE_NAME`）；`REQUIRED_PLUGIN_IDS`（netlab.plotkit）不允许禁用。禁用/启用通过 `PluginManager` 的 scan/enable/disable 状态机。
- **异常隔离**：插件导入或注册失败只影响该插件的 record，宿主其他插件继续可用。
- **卸载**：`_unload_record` 按 capability 清理 compute/method/element/analysis/data_io/panel/template/visual/engine 与 P4 的 domain/component/port_type/equation_provider/solver；清理模块并清空 `record.registered`。

## 5. 外部插件示例：netlab.mechanical_demo

`extensions/examples/netlab.mechanical_demo/` 是最小外部机械域插件：

- `plugin.json`：`plugin_api: "2.0"`，capabilities = engine/domain/component/port_type/equation_provider/solver；
- `plugin.py`：`register(ctx: PluginContextV2)` 注册：
  - `EngineSpec(mode="mechanical_demo", factory=_MechanicalModel, node_kinds=("mass",), edge_kinds=("spring", "damper"), domain="mechanical", version="2.0")`；
  - `DomainSpec(id="mechanical")`；
  - `PortTypeSpec(name="force")` / `PortTypeSpec(name="velocity")`；
  - `ComponentSpec(kind="mass"/"spring"/"damper")`；
  - `EquationProviderSpec(name="mechanical.newton_euler")`；
  - `SolverSpec(kind="mechanical.explicit_euler", linear=False)`。

引擎走 Engine SPI v2 原生生命周期：`_MechanicalModel.compile()` 从 Scene 读取 mass/spring/damper 并校验参数，`create_runtime()` 返回独立 `_MechanicalRuntime`；运行时用半隐式 Euler 更新速度/位置，并提供 `probes()/snapshot()/restore()`。测试 `test_mechanical_demo_engine_compiles_and_runs` 用单个质量（m=2、force=4）走 `Scene.step(0.1)`，验证 v=0.2、x=0.02。它是“不改 Core 即可接入新领域”的最小可运行示例，不是完整机械求解器：`ComponentSpec` 不会自动进入 `CompiledModel._spec_lookup` 的解析路径，内置 circuit/signal 引擎行为不变。

## 6. 验收与测试

- `netlab/tests/test_plugin_api_v2.py`：v2 spec 冻结字段、`PluginContextV2` 五类注册、`PluginFacade.register_port_type` staging、加载/卸载 mechanical demo、原生引擎 compile→runtime→Scene.step 出结果。
- `netlab/tests/test_plugin_facade.py`、`test_plugin_manager.py`：v1 能力校验、staging、加载/回滚/卸载不回归。
- `netlab/tests/test_plugin_center.py` 与 `netlab/tests/test_plugin_block_mode_contract.py` 覆盖插件中心与块模式契约；P4 新增注册表沿用同一 manifest 校验。
