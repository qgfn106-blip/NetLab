# NetLab 插件治理收尾验收报告

> 日期：2026-12-03
> 分支：`feat/2026-12-03-plugin-governance`
> 基线：`origin/main` = `725f4be6a2780332e8a5bedc965154717443dda3`（PR #82 merge commit）
> 工作树：`E:\Python\MyPython\ProjectPoint\ProjectPoint-worktrees\arch-plugin-20261130`
> 前序报告：[NETLAB_ARCH_PLUGIN_CENTER_ACCEPTANCE_20261130.md](NETLAB_ARCH_PLUGIN_CENTER_ACCEPTANCE_20261130.md)

## 1. 背景与范围

2026-11-30 验收报告列出三项待收尾：N-07 项目级引擎注册表仅部分接入、插件权限边界待授权、Runtime 快照持久化待授权；另插件中心浏览器人工走查未执行。本轮按用户 2026-12-03 授权完成：

1. N-07：项目/服务级 `EngineRegistry` 接入 `PluginManager`、`Scene`、`NetworkContainer`、`Simulation` 与服务端默认容器。
2. 插件权限边界：实现 manifest 声明闸门；明确 OS 级能力不伪造沙箱。
3. Runtime 快照：独立文件格式 `netlab-runtime-snapshot-file/1` 的原子保存/加载。
4. 插件中心真实浏览器 E2E：Chromium/Edge 路径自动化操作与九标签断言。
5. 全量回归、文档同步与交付。

## 2. 总体结论

| # | 收尾项 | 结论 |
|---|---|---|
| 1 | N-07 项目级引擎注册表 | **已实现通过**：注册表实例可注入，插件引擎写入所属实例而非进程全局；服务端使用独立 `SERVICE_ENGINE_REGISTRY` |
| 2 | 插件权限边界 | **已实现通过（manifest 闸门）**：加载前拒绝未登记/未授予权限；OS 级文件/网络/子进程不做进程内沙箱，已在文档如实声明 |
| 3 | Runtime 快照持久化 | **已实现通过**：独立文件格式、原子写入、校验和不变量、磁盘往返测试 |
| 4 | 插件中心浏览器 E2E | **已实现通过**：真实浏览器流程通过（插件数 1、九标签） |
| 5 | 回归与文档 | **已实现通过**：全量 pytest、架构检查、前端 typecheck/build/e2e 与文档同步见 §7–§8 |

## 3. N-07：项目级引擎注册表

实现：

- `netlab/core/model/engine_registry.py` 新增 `EngineRegistry(specs, owners)`：`register` / `unregister` / `get` / `modes`；`default_engine_registry()` 返回进程级全局 dict 的视图。
- `create_engine(mode, scene, *, plan=None, registry=None)` 与 `assemble_engine(..., block_instances=None, registry=None)` 接受注册表；内置模式仍走内建分支，插件模式从注入实例取 `EngineSpec`。
- `Scene(mode, *, engine_registry=None)` 保存并传递注册表；`ensure_engine()` 调 `assemble_engine(..., registry=self.engine_registry)`。
- `PluginManager(root, ..., engine_registry=None)` 默认绑定进程级视图；`_install` 通过 `self.engine_registry.register` 写入，卸载/回滚通过 `self.engine_registry.unregister` 清理。
- `NetworkContainer(..., engine_registry=...)` 向 `add_network` / `set_network_mode` / `load_project` 创建的新仿真传递注册表；`Simulation.load_scene` 重建 Scene 时保留原注册表；`default_simulation(engine_registry=...)`。
- `netlab/server.py` 使用 `SERVICE_ENGINE_REGISTRY = EngineRegistry()` 与独立默认容器；`get_plugin_manager(engine_registry=...)` 的插件引擎不再落入全局注册表。

证据：`netlab/tests/test_engine_registry_scope.py` 10 个用例，覆盖 `EngineRegistry` 与进程注册表隔离、`engine_registry_scope()` 产出可注入实例、Scene 接受注入注册表、NetworkContainer 向新网络传播、`is_known_mode`/`allowed_kinds`/`engine_catalog`/`validate_project` 接受注入注册表；`netlab/tests/test_plugin_manager.py::test_plugin_manager_uses_injected_engine_registry`。

## 4. 插件权限边界

裁定：采用**最小只读边界**。

- 插件可读：编译摘要（mode/integration/solve_algebraic/order/counts/fingerprint，不含 state/generation）、探针、manifest 白名单参数（`writable_parameters`）。
- 插件不可：写 Presentation/UI、读 Runtime 状态、读完整 CompiledModel 明细、替换内建引擎。
- 加载闸门：`netlab/core/model/plugin_permissions.py` 的 `PERMISSION_CATALOG` / `PermissionPolicy` 在导入插件代码前校验 manifest 权限声明；未登记或未授予权限直接置 record `status=error`，不加载模块。
- 数据目录：`PluginContext.data_path(relative)` 拒绝绝对路径与 `..` 越界，只能落在插件自己的 data_dir。
- 边界声明：插件仍是受信任的进程内 Python 代码；manifest 闸门不是 OS 沙箱，不拦截插件直接 `open`/`socket`/`subprocess`。插件中心权限页与文档均明确此语义。

证据：`test_plugin_manifest_permission_gate_rejects_ungranted`、`test_plugin_context_data_path_stays_inside_data_dir`、`test_permissions_are_declared_and_manifest_gate_enforced`；设计记录见 `ENGINE_SPI_V2.md` §7、`ARCHITECTURE_BOUNDARIES.md` §6。

## 5. Runtime 快照持久化

- 新增 `SNAPSHOT_FILE_FORMAT = "netlab-runtime-snapshot-file/1"`。
- `RuntimeSnapshot.save(path)`：以 `{"format": ..., "snapshot": self.to_payload()}` 写入临时文件并 `os.replace` 原子替换，返回 `Path`。
- `RuntimeSnapshot.load(path)`：读取文件并校验 `version/checksum/fingerprints`；兼容直接读取裸 payload。
- `Runtime.save_snapshot(path)` / `Runtime.restore_from_file(path)` 作为对外入口。
- 工程保存仍只含 Description，不把 Runtime 状态写进 `.netlab` schema；快照文件独立导出/导入。

证据：`test_three_layer_architecture.py` 中磁盘快照往返用例；设计记录见 `ENGINE_LIFECYCLE.md` §5、`MIGRATION_AND_COMPATIBILITY.md` §3。

## 6. 插件中心浏览器 E2E

- 新增 `frontend/e2e/plugin_center.mjs`：启动后端，打开菜单「插件→插件中心…」，关闭引导层，断言标题、至少一个插件项、九个标签、权限页包含权限清单与 manifest 闸门文案、依赖详情与诊断区，关闭弹窗。
- 实跑结果：`OK: plugin center browser flow passed (plugins=1, tabs=9)`。
- 运行产物（截图/trace）为本地临时证据，已清理，不提交。

## 7. 验证证据

### 7.1 后端

- 全量 pytest：`1807 passed, 1 skipped, 8 warnings`（`PYTHONPATH=. python -m pytest netlab/tests -q --tb=short`；skip 为 opt-in GUI smoke）。
- 定向回归：engine_registry_scope + plugin_manager + plugin_center + plugin_center_api + three_layer_architecture = 64 passed, 1 warning。
- 架构检查：`python tools/check_architecture.py --json /tmp/arch_governance_final4.json` → A1 0、A2 新增 0（存量 3）、A3 0、A6/A7 loaded=[]。

### 7.2 前端

- `npm run typecheck` 通过。
- `npm run build` 通过。
- 全量 `node e2e/*.mjs` 链（含新增 plugin_center）通过；新增流程单独实跑通过。

## 8. 文档同步

- `netlab/docs/ENGINE_SPI_V2.md`：§7 最小只读边界与 §8 状态。
- `netlab/docs/ENGINE_LIFECYCLE.md`、`MIGRATION_AND_COMPATIBILITY.md`：快照文件与工程 schema 分离。
- `netlab/docs/ARCHITECTURE_BOUNDARIES.md`、`CORE_MODEL_V2.md`、`CORE_OBJECT_RELATIONSHIP.md`、`MINIMAL_DATA_MODEL_EXAMPLE.md`：开放问题转为已裁定。
- `netlab/docs/ARCHITECTURE.md`、`CODE_GUIDE.md`、`EXTENSIBILITY_ARCHITECTURE.md`、`PLUGIN_CENTER.md`、`PLUGIN_GUIDE.md`：EngineRegistry、权限闸门、快照文件与 E2E 说明。
- `README.md` 与 `CHANGELOG.md`：更新最近更新与 Unreleased。

## 9. 仍存在的限制与未纳入项

1. **文件/网络级 OS 隔离未实现**：manifest 权限闸门只防止“悄悄声明高风险能力”，不阻止入口插件代码直接调用 OS API。已新增 `plugin_sandbox` 进程级资源沙箱（Windows Job Object / POSIX rlimit），供插件辅助重计算使用；完整文件/网络强制隔离仍需宿主/容器层。
2. **Runtime 快照 UI 已补**：Python API、文件格式、`GET /api/runtime/snapshot` / `POST /api/runtime/snapshot/restore` 与桌面“仿真”菜单的导出/载入入口均已落地。
3. **浏览器 E2E 依赖本机 Edge/Chromium**：CI 由既有前端 e2e 工作流决定是否安装浏览器；本地已通过。

## 10. 回滚

- 全部改动为新增 API/可选参数，未变更 `.netlab` 工程 schema；回滚本分支提交即可恢复全局注册表与声明式权限展示。
- 快照文件为独立格式，删除该功能不影响既有工程打开与运行。
