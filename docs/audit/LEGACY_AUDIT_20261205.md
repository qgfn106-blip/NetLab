# 遗留项 A01–A18 代码核查记录（2026-12-05）

> 基线：`main` e4272c703259272baa86d40be618704d8fec9880。本表只记录**当前代码事实**，不把规划或测试推断当成已解决。
> 状态：已解决 / 部分解决 / 确实存在 / 已过时 / 尚缺验证。

| 编号 | 结论 | 当前证据与剩余工作 |
|---|---|---|
| A01 | 部分解决 | `Scene.ensure_engine()` 仍能装配 Engine 并同步运行态；但 Runtime 已不再依赖 Scene。剩余：编辑端点仍可触发 Scene 装配，Scene 内部 `_engine` 兼容字段需在 HTTP 迁移后删除。P0。 |
| A02 | 已解决 | `Runtime.__init__` 使用 `RuntimeState.from_payload(compiled.execution_payload())`，不再创建 Scene；`test_runtime_uses_runtime_state_not_scene` 覆盖。 |
| A03 | 已解决 | `netlab/core/domain/model.py` 是 Model 真实实现（不可变、可指纹）；`netlab/core/compiler/compiled_model.py` 是唯一 CompiledModel；`Model.compile()` 委托 `ModelCompiler`。 |
| A04 | 已解决 | CompiledModel 无 `netlab.core.compute` 导入；组件/变量解析由 `core/compiler/providers/{circuit,signal,vector}.py` 承担；`test_compiled_model_import_does_not_load_compute` 覆盖。 |
| A05 | 部分解决 | `ModelCompiler.compile()` 已把 `EquationCompiler` 产物挂到 `CompiledModel.equation_program`；但 Runtime/Engine 仍按旧路径求解，equation_program 尚未成为执行入口。剩余：把 Signal/Circuit 默认执行切到统一 Equation IR（保留 FEM 冻结）。P0。 |
| A06 | 部分解决 | 新 Runtime 与 Application `SimulationService` 已存在；旧 `Simulation` 容器仍被 HTTP `server.py` 以 `default_simulation`/全局 `SIMULATION` 使用，但其 `Scene.ensure_engine()` 实际装配 `Runtime`，没有第二套执行引擎。剩余：HTTP 接口迁到 ApplicationServices，删除旧容器与全局单例。P1。 |
| A07 | 部分解决 | 架构门禁 A2 total=0/new=0，历史三个环已清零；`compute.computes`、`schematic_*` 已改从 `contracts.graph`/`domain.ports` 导入。剩余：`compute.analysis_metrics`、`compute.schematic_export_ir` 仍有 `model.project` 兼容导入，`compute.simulation` 仍导入 `model.scene`。P1。 |
| A08 | 部分解决 | Runtime 运行态按实例隔离；插件根目录/数据目录支持 `NETLAB_PLUGIN_DIR`、`NETLAB_PLUGIN_DATA_DIR` 与 wheel 内置路径。剩余：插件卸载资源回收、Project/Runtime 资源作用域自动审计未全覆盖。P1。 |
| A09 | 部分解决 | Plugin API v1/v2 保留；旧 `core.model.plugins` 等为兼容 shim，退出条件见 ARCHITECTURE_MIGRATION_MAP。剩余：未提供自动 v1→v2 适配器与版本化弃用执行。P1。 |
| A10 | 确实存在 | 插件 docstring 明确为受信任进程内 Python，`plugin_sandbox` 只做资源限制/进程运行，不提供 OS 级隔离；未在真实第三方进程边界执行测试前不得宣称强制隔离。P1。 |
| A11 | 尚缺验证 | `stamp_builder.py`/元件 `stamp` 已有，但并非所有元件类型都有统一 Stamp 自动化对拍；需补全量元件覆盖测试。P2。 |
| A12 | 部分解决 | Project v8 持久化、Runtime Snapshot v1、Compiled Cache 分层仓库已存在；Project 文档仍含 Scene 兼容 section，Project/Scene/Model 文档边界尚未完全拆开。P1。 |
| A13 | 部分解决 | RuntimeSnapshot 带 version/checksum/指纹校验、原子写入、损坏拒绝；缺少历史 snapshot 版本迁移链与异常恢复演练。P1。 |
| A14 | 部分解决 | `interfaces/http/schemas` 仍为占位，前端仍消费旧 server_* JSON；错误契约未统一为 DTO。P2。 |
| A15 | 已解决 | `python -m pip wheel . --no-deps --no-build-isolation` 产出 wheel；`netlab/static` 123 files、`netlab/_bundled/extensions/plugins/netlab.plotkit`、`netlab/docs` 均在 wheel；干净 venv healthcheck passed。PlotKit 外部来源已在 INSTALL/BUILD 文档说明。 |
| A16 | 已解决 | `docs/audit/PLANNING_STATUS_20261205.md` 已按 e4272c7 与当前测试/门禁重建；不再引用不存在的 status.json。 |
| A17 | 部分解决 | evals+benchmarks 52 passed；`docs/validation/SCIENTIFIC_VALIDATION.md` 记录解析解/收敛阶/scipy 对拍/物理不变量。剩余：G5 未纳入自动 CI 全量门禁，部分物理域缺独立参考解。P1。 |
| A18 | 尚缺验证 | `netlab.spec` 存在，PyInstaller 桌面打包未在当前环境执行；安装器/升级/卸载流程未验证。P2。 |

## 结论

明确已解决：A02、A03、A04、A15、A16。
部分解决：A01、A05、A06、A07、A08、A09、A12、A13、A14、A17。
确实存在：A10。
尚缺验证：A11、A18。
