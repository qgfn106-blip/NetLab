# NetLab 全面架构完善与应用内插件管理中心验收报告

> 日期：2026-11-30
> 分支：`feat/2026-11-30-arch-plugin-center`
> 基线：`origin/main` = `2e062c4bbfc290976e2a10aaa9bf7a64fefdd526`（2026-11-29，Merge PR #81 feat/2026-11-29-plugin-spi-v2）
> 工作树：`E:\Python\MyPython\ProjectPoint\ProjectPoint-worktrees\arch-plugin-20261130`
> 依据：《NetLab 全面架构完善与应用内插件管理中心建设任务书》
> 后续治理收尾（N-07、权限闸门、Runtime 快照持久化、浏览器 E2E）：见 [NETLAB_PLUGIN_GOVERNANCE_ACCEPTANCE_20261203.md](NETLAB_PLUGIN_GOVERNANCE_ACCEPTANCE_20261203.md)。

## 0. 状态图例

- **已实现通过**：代码已实现，有自动化测试与运行证据。
- **部分实现**：主体已实现，但仍有明确缺口或未接入默认路径。
- **仅接口**：只有 Protocol/类型声明，没有可执行行为。
- **未开始**：没有实现。
- **待授权**：涉及用户明确保留的决策，按任务书保持 `PENDING_USER_AUTHORIZATION`。
- **不成立**：审计对象在当前代码库不存在或已过时。

## 1. 总体结论

本轮完成了七项目标中的 6 项完整闭环、1 项部分闭环（目标 1 因 N-07 项目级注册表容器化未接入）：

| # | 目标 | 结论 |
|---|---|---|
| 1 | 修复已发现架构问题 | **部分实现**：N-01～N-06、N-08～N-12 已修复；N-07 为部分实现；N-13 不成立 |
| 2 | Model / CompiledModel / Runtime 真正职责分离 | **已实现通过**：九项证明全部有测试，见 §4 |
| 3 | Plugin SPI V2 生命周期完善 | **已实现通过**：v2 native lifecycle + v1 兼容 + 无副作用注册校验，见 §5 |
| 4 | 应用内建完整插件管理中心 | **已实现通过（权限执行除外）**：扫描/识别/加载/卸载/启用/禁用/配置/依赖/权限/状态/诊断全部有真实后端与 UI；权限执行待授权 |
| 5 | 插件中心为正式功能而非演示页 | **已实现通过**：主导航“插件→插件中心…”、模块库“插件管理”、真实 `/api/plugins/center` API、正式文档 `netlab/docs/PLUGIN_CENTER.md` |
| 6 | 修正与代码不一致的全部文档 | **已实现通过**：见 §8 文档清单与 `docs/audit/NETLAB_REMEDIATION_TRACKER.md` 追加批次说明 |
| 7 | 统一严格验收 | **已实现通过**：本报告 §4–§7 提供测试与运行证据，未通过/部分/待授权项均如实列出 |

**关键限制**：插件仍是受信任的进程内 Python 代码，不是 OS 沙箱；`PluginFacade` 已接入 `PluginContext`，在注册时校验能力声明并限制参数白名单，但不拦截文件/网络/子进程等 OS 级能力；最终权限安全边界属于用户保留决策，未获授权前不实施强制拦截。

## 2. 架构问题复核（N-01～N-13）

| 编号 | 审计结论 | 本轮处理 | 状态 | 证据 |
|---|---|---|---|---|
| N-01 | Snapshot 与 Scene Checkpoint 契约不一致，Scene checkpoint 泄漏活引擎对象 | 统一为可序列化契约：Scene checkpoint `scene-checkpoint/1.0`（含 mode/model_fingerprint/scene_fingerprint/state/checksum，不含 engine）；RuntimeSnapshot 与 plugin RuntimeSnapshot 增加 version/model_fingerprint/compiled_fingerprint/generation/checksum/scene_fingerprint | 已实现通过 | `netlab/core/model/scene.py:214`、`netlab/core/model/runtime.py:33`、`netlab/plugin_api/v1/__init__.py:183`；`test_scene_checkpoint_and_runtime_snapshot_share_serializable_contract` |
| N-02 | Runtime 隔离 | 已在上游 main 修复：Runtime 创建独立 Scene、克隆 block_instances、按 compiled.mode 创建引擎 | 已实现通过 | `netlab/core/model/runtime.py:117-154`；`test_runtime_instances_are_isolated_and_have_lifecycle` 等 |
| N-03 | `factory(None)` 注册期探测副作用 | 改为无副作用静态校验：类工厂或声明 `factory.model_type` 的工厂检查 compile/create_runtime；函数工厂推迟到首次真实装配并完整校验 | 已实现通过 | `netlab/core/model/engine_registry.py:30-48`；`test_v2_registration_never_instantiates_factory`、`test_v2_assembly_rejects_none_factory` |
| N-04 | 编译计划未被后端消费 | `create_engine(mode, scene, plan=compiled)`；SignalEngine/CircuitEngine 接受 plan 并按 `compiled.order` 装配，节点集合不一致抛 ComputeError | 已实现通过 | `netlab/core/model/engine_registry.py`、`netlab/core/model/scene_engines.py:_validated_plan_order`；`test_runtime_consumes_compiled_order_not_scene_insertion_order` |
| N-05 | 计算指纹混入表现层 position/size/appearance/route/waypoints | 增加 `to_fingerprint_fields()`，仅计算字段参与指纹；完整序列化保留表现层 | 已实现通过 | `netlab/core/model/instance_model.py`、`netlab/core/model/model.py:_fingerprint_payload`；`test_model_fingerprint_ignores_presentation_only_fields` |
| N-06 | 拓扑排序未区分延迟边/禁用边/物理闭环 | 拓扑依赖跳过禁用边与延迟边；邻接表仅收启用边；circuit 模式按声明序交给 MNA，不再误报物理环 | 已实现通过 | `netlab/core/model/compiled_model.py:_topological_order`；`test_compiled_order_ignores_delayed_and_disabled_edges`、`test_circuit_physical_loop_is_not_reported_as_topology_cycle` |
| N-07 | 注册表作用域 | 新增 `engine_registry_scope(inherit=False)` 上下文管理器，支持项目/测试隔离注册；主程序默认仍为进程级全局注册表 | **部分实现** | `netlab/core/model/engine_registry.py`；`test_engine_registry_scope.py`（3 passed） |
| N-08 | PluginFacade 权限边界 | 新增 `netlab/core/model/plugin_facade.py`：能力声明校验、编译摘要只读、探针/参数白名单写入；已接入 `PluginManager._load_record` 注入的 `PluginContext`，注册时立即拦截未声明能力；OS 级文件/网络/子进程权限仍待授权 | **已实现通过（门面）；OS 级权限待授权** | `netlab/tests/test_plugin_facade.py`（5 passed）、`test_plugin_manager.py::test_plugin_context_enforces_manifest_capabilities`；`netlab/docs/CORE_INTERFACE_CONTRACTS.md` 实现现状注记 |
| N-09 | 版本解析过松 | 新增严格 `netlab/core/semver.py`：完整 SemVer、prerelease 比较、严格范围；拒绝 `||`、`~=`、通配符、尾随垃圾 | 已实现通过 | `test_semver.py`；`test_plugin_manager.py` 回归 |
| N-10 | AST 导入约束 | 扩展 `test_b3_import_boundaries.py`，覆盖 `ast.Import`/`ImportFrom`，校验核心层模块顶层无 compute 导入 | 已实现通过 | `netlab/tests/test_b3_import_boundaries.py` |
| N-11 | 文档过期 | 更新 `NETLAB_REMEDIATION_TRACKER.md`、`ARCHITECTURE.md`、`CODE_GUIDE.md`、`UI_SPEC.md`、`EXTENSIBILITY_ARCHITECTURE.md`、`PLUGIN_GUIDE.md`、`CORE_INTERFACE_CONTRACTS.md`、`CHANGELOG.md`；新增 `PLUGIN_CENTER.md` | 已实现通过 | 见 §8 |
| N-12 | MyProject 样例可复现 | 测试改用 `netlab/tests/fixtures/projects` 已提交夹具，移除对工作区 `MyProject/` 的硬编码依赖 | 已实现通过 | `test_grid_*.py`、`test_pll_template.py`、`test_project.py`、`test_ordering_eval.py` |
| N-13 | PR #63 等陈旧分支 | 当前仓库不存在含 63 的 ref；`git log --all --grep '#63|PR 63|pr/63'` 无输出；当前 27 个分支，清理策略见 §9 | 不成立 / 待清理 | 审计证据；删除分支涉及远端协作面，默认不自动删除 |

## 3. Plugin SPI V2 生命周期验收

- **v2 协议**：`netlab/plugin_api/v2/__init__.py` 提供 `PluginModel.compile()`、`PluginModel.create_runtime()`、`PluginCompiledModel`、`PluginRuntime`（engine/scene/step/stats/reset/zero_time/probes/snapshot/restore/dispose）。
- **v1 兼容**：`EngineSpec` 与 `_PluginCompiledModel`/`_PluginRuntime` 适配器保留，旧插件无需修改。
- **注册期无副作用**：N-03 修复后不再调用 `factory(None)`。
- **装配期完整校验**：`_assemble_native_plugin_engine` 对真实 Scene 创建后的工厂校验 compile/create_runtime。
- **测试**：`python -m pytest netlab/tests/test_engine_spi_v2_native_lifecycle.py -q` → 9 passed（含 `test_v2_registration_never_instantiates_factory`、`test_v2_assembly_rejects_none_factory`）。
- **限制**：v2 只做加性扩展；插件自定义 Block mode、Runtime 快照持久化格式与权限边界仍待用户裁定。

## 4. 15.1 Model / CompiledModel / Runtime 九项证明

| # | 证明项 | 证据 | 结论 |
|---|---|---|---|
| 1 | Model 不可变、可序列化、无 Runtime 状态 | `test_model_deeply_immutable_serializable_and_no_runtime_state` | 通过 |
| 2 | Model.from_scene 不携带 Runtime 状态/输入 | `test_model_from_scene_excludes_state_and_inputs` | 通过 |
| 3 | CompiledModel 是独立静态可复现产物 | `test_compiled_model_is_deterministic_static_artifact` | 通过 |
| 4 | Model 变化会改变 CompiledModel | `test_compiled_model_changes_when_model_changes` | 通过 |
| 5 | Model/Compiled 缓存键稳定 | `test_model_and_compiled_cache_keys_are_stable` | 通过 |
| 6 | 计算指纹排除表现层字段 | `test_model_fingerprint_ignores_presentation_only_fields` | 通过 |
| 7 | Runtime 实例隔离（独立 Scene/组件状态/块实例） | `test_runtime_instances_are_isolated_and_have_lifecycle`、`test_runtime_does_not_share_records_with_source_scene`、`test_runtime_instances_from_same_initial_state_are_state_isolated`、`test_runtime_copies_block_instances_for_state_isolation` | 通过 |
| 8 | Runtime 快照校验、版本与恢复 | `test_runtime_snapshot_checksum_and_version_are_verified`、`test_runtime_snapshot_rejects_incompatible_model`、`test_runtime_snapshot_restores_component_state_and_clock`、`test_scene_checkpoint_and_runtime_snapshot_share_serializable_contract` | 通过 |
| 9 | 编译计划被 Runtime/引擎真实消费且可执行 step | `test_runtime_consumes_compiled_order_not_scene_insertion_order`、`test_scene_assembly_exposes_three_distinct_layers_and_real_step`、`test_circuit_compile_and_runtime_execute` | 通过 |

运行：`python -m pytest netlab/tests/test_three_layer_architecture.py -q --tb=short` → 22 passed。

## 5. 15.2 插件管理中心 25 个场景

| # | 场景 | 自动化测试 | 状态 |
|---|---|---|---|
| 1 | 空目录 | `test_empty_directory_scan_is_safe` | 通过 |
| 2 | 多插件 | `test_multiple_plugins_listed` | 通过 |
| 3 | manifest 缺失 | `test_missing_manifest_reported` | 通过 |
| 4 | manifest 无效 | `test_invalid_manifest_reported_without_crash` | 通过 |
| 5 | 重复 ID | `test_duplicate_ids_reported` | 通过 |
| 6 | plugin_api 不兼容 | `test_incompatible_plugin_api_reported` | 通过 |
| 7 | NetLab 版本不兼容 | `test_incompatible_netlab_version_reported` | 通过 |
| 8 | 缺依赖 | `test_missing_dependency_reported_and_load_rejected` | 通过 |
| 9 | 依赖版本冲突 | `test_dependency_version_conflict_reported` | 通过 |
| 10 | 循环依赖 | `test_dependency_cycle_reported` | 通过 |
| 11 | 单插件加载 | `test_single_plugin_load_registers_and_marks_loaded` | 通过 |
| 12 | 依赖顺序加载 | `test_load_dependencies_in_order` | 通过 |
| 13 | 初始化失败回滚 | `test_initialization_failure_rolls_back_registration` | 通过 |
| 14 | 禁用 | `test_disable_unloads_and_leaves_no_registration` | 通过 |
| 15 | 卸载 | `test_unload_removes_registration` | 通过 |
| 16 | 阻止破坏性卸载 | `test_destructive_uninstall_blocked_without_cascade` | 通过 |
| 17 | 级联卸载 | `test_cascade_uninstall_moves_directories_to_trash` | 通过 |
| 18 | 无权限拒绝 | 权限目录与声明校验已实现；强制拒绝未实现（安全边界待授权） | **待授权** |
| 19 | 配置 Schema | `test_configuration_defaults_validation_and_persistence` | 通过 |
| 20 | 重载一致 | `test_reload_is_consistent` | 通过 |
| 21 | 无残留注册 | `test_disable_unloads_and_leaves_no_registration`、`test_unload_removes_registration` | 通过 |
| 22 | 项目隔离 | `test_plugin_data_directories_are_isolated` | 通过 |
| 23 | 异常不崩溃 | `test_invalid_manifest_reported_without_crash` | 通过 |
| 24 | UI 与后端一致 | 端点快照 + typecheck/build 通过；浏览器人工验收未执行 | **部分实现** |
| 25 | 扫描不执行代码 | `test_scan_does_not_execute_plugin_code` | 通过 |

补充 API 测试：`netlab/tests/test_plugin_center_api.py` 覆盖 overview / scan / load / detail / config GET+PUT / enable / disable / diagnostics / 删除到 `.trash` / 404，2 passed。

## 6. 15.3 UI 真实操作

插件中心前端 `frontend/app/plugin_center.ts`（799 行）提供：

- 顶部统计总览：总数 / 就绪 / 已加载 / 错误 / 禁用。
- 列表：搜索筛选、状态徽标、扫描、扫描并加载、加载、卸载、启用、禁用、重载、删除。
- 详情九标签：概览、Manifest、依赖、权限、配置、运行状态、日志、诊断、文件。
- 依赖图、权限表、配置表单（JSON Schema 子集）、诊断报告。
- 全部操作走 `/api/plugins/center` 真实后端；入口为顶部菜单“插件→插件中心…”与模块库“插件管理”。

验证：`tsc -p tsconfig.json --noEmit` exit 0；`node scripts/gen_theme_css.mjs && node scripts/build.mjs` exit 0；`node --test tests/*.test.mjs` → 96 passed；端点半快照重新生成并通过（102 paths / 112 method+path entries）。浏览器人工交互验收未执行，列为剩余验收项。

## 7. 15.4 回归

### 7.1 Python 全量

`python -m pytest netlab/tests -q --tb=short`：

- 最终全量：**1796 passed, 1 skipped, 8 warnings in 319.70s**（exit 0，2026-11-30，包含新增 `test_plugin_center_api.py` 与 `test_plugin_context_enforces_manifest_capabilities`）。
- 基线全量（新增插件中心测试前）：1793 passed, 1 skipped。
- 唯一 skip 为 `test_gui_smoke.py:130` 的 opt-in GUI smoke，按设计默认跳过；浏览器人工交互验收另见 §6 限制。

### 7.2 定向回归

- `test_three_layer_architecture.py`：22 passed。
- `test_compiled_graph.py` + `test_engine_spi_v2_native_lifecycle.py` + `test_plugin_center.py` + `test_semver.py` + `test_plugin_manager.py`：通过。
- `test_plugin_center_api.py`：2 passed。
- `test_engine_registry_scope.py` + `test_plugin_facade.py`：8 passed。
- `test_simulation_runtime_checkpoint_engine_tests.py`：4 passed（旧 engine 身份断言已改为新序列化契约）。
- 原 MyProject 缺失导致失败的 7 个文件改为 fixtures 后：26 passed, 1 warning。

### 7.3 架构检查

`python tools/check_architecture.py --json /tmp/arch_final.json`：

- A1 import 边界：0 violations
- A2 新增循环：0（存量 3 个循环未新增）
- A3 可变全局：0
- A6 / A7：exit 0，loaded=[]
- 结论：通过。

### 7.4 前端

- typecheck：exit 0
- build：exit 0（theme.generated.css 生成成功）
- 单测：96 passed

## 8. 交付物清单

| 交付物 | 位置 |
|---|---|
| 架构审查报告 | 本报告 §2 |
| 三层分离验收报告 | 本报告 §4 |
| SPI 生命周期验收报告 | 本报告 §3 |
| 插件中心设计实现说明 | `netlab/docs/PLUGIN_CENTER.md` |
| Manifest 与依赖规范 | `netlab/docs/PLUGIN_GUIDE.md`、`netlab/docs/EXTENSIBILITY_ARCHITECTURE.md` |
| 插件开发者指南 | `netlab/docs/PLUGIN_GUIDE.md` |
| 用户手册 | `netlab/docs/PLUGIN_CENTER.md`、`netlab/docs/UI_SPEC.md` |
| 总体架构文档 | `netlab/docs/ARCHITECTURE.md` |
| 待决策清单 | 本报告 §9 |
| 测试 / CI 汇总 | 本报告 §7 |

## 9. 待用户裁定与已知限制

1. **插件权限安全边界最终设计**：`PENDING_USER_AUTHORIZATION`。当前 `PluginManager` 使用受信任进程内 `PluginContext`；`PluginFacade` 已强制能力声明与参数白名单，但不拦截文件/网络/子进程等 OS 级能力；`netlab/plugin_center/permissions.py` 仅展示与告警。
2. **Runtime 快照持久化格式**：`PENDING_USER_AUTHORIZATION`。已实现 `scene-checkpoint/1.0` 与 `plugin-runtime-snapshot/1.0` 的可序列化格式与校验和，但磁盘持久化位置、保留策略、跨版本迁移未获授权。
3. **插件 API 兼容窗口/破坏性升级政策**：此前已裁定保留 v0–v7；v2 只做加性扩展。
4. **N-07 完整项目级注册表容器化**：`engine_registry_scope()` 已提供隔离机制，但主程序默认仍为进程级全局注册表；若要求每个项目自动隔离，需另行改造 Project 生命周期。
5. **N-07 项目级注册表容器化**：`engine_registry_scope` 已提供作用域 API，主程序默认仍为进程级全局注册表；接入项目容器需先确认项目生命周期。OS 级权限拦截仍需先完成第 1 项决策。
6. **N-13 分支清理**：未自动删除远端分支；建议按 PR 合并状态人工确认后删除，避免影响他人工作树。
7. **浏览器人工 UI 验收**：未在本环境执行真实浏览器点击；已用 typecheck/build/端点快照与后端 API 测试覆盖。

## 10. 回滚

- 本轮为独立分支 `feat/2026-11-30-arch-plugin-center`，未直接修改 `main`。
- 回滚：`git revert <merge-commit>` 或删除该分支；插件中心新代码均为新增模块，旧 `/api/plugins` 路由保持兼容，回滚不影响既有插件。
- 数据库/状态：插件状态文件 `extensions/plugins/plugins_state.json`；卸载目录移动到 `extensions/plugins/.trash/`，可手工恢复。

## 11. 变更范围

见 `git status --short` / PR 文件列表。核心新增：

- `netlab/core/semver.py`
- `netlab/core/model/plugin_facade.py`
- `netlab/plugin_center/`（configuration/permissions/manifest/scanner/dependencies/diagnostics/service）
- `netlab/server_plugin_center/`
- `frontend/app/plugin_center.ts`（构建产物 `plugin_center.js`）
- `netlab/tests/test_plugin_center.py`、`test_plugin_center_api.py`、`test_semver.py`、`test_plugin_facade.py`、`test_engine_registry_scope.py`
- `netlab/docs/PLUGIN_CENTER.md`
