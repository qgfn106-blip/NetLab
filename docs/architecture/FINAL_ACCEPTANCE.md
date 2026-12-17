# 最终架构验收（A01–A18 收敛）

> 最后更新：2026-12-12
> 验收基线：`main` e525e2a，应用版本 3.20.2。
> 本文是本轮架构收敛的验收结论；架构事实见 [FINAL_ARCHITECTURE.md](FINAL_ARCHITECTURE.md)，自动门禁见 [AUTOMATED_CHECKS.md](AUTOMATED_CHECKS.md)。

## 1. 验收结论

**A01–A18 本轮收敛任务验收：A04、A05 部分通过，其余通过。** 主要边界是 A04 后台线程多应用隔离、A05 执行路径迁移与 A09：插件运行在受信任的进程内，当前提供 manifest/内容摘要权限闸门、运行时审计守卫和进程级资源限制，但**不提供操作系统级强制隔离**；第三方不可信插件不应直接运行。

核心结论：

1. 分层依赖唯一：`Model → ModelCompiler → CompiledModel(+equation_program) → Runtime → Engine/Backend`，`tools/check_architecture.py` 的 A1/A2/A3/A6/A7/A8 全为 0。
2. Equation IR 已进入 ModelCompiler 编译链，并可由 `Runtime(compiled)` 显式执行；`EquationComputeBackend` 已提供 `operating_point()`、`ac_sweep()`、12 类电路元件支持与基于 `DaeIntegrator` 的一次编译 DAE 步进。生产交互 Scene 与 SimulationService 仍按 `BUILTIN_BACKEND_PREFERENCE = engine` 使用 Engine；不支持的模型保留 Engine 回退，FEM 冻结未改动。
3. HTTP 入口改为 `create_app()` 工厂，每次调用拥有独立 `AppContainer`；project/analysis/blocks 路由通过请求作用域 `ScopedService/ScopedFem/ScopedWorkspace` 解析当前应用容器，同进程多应用路由绑定已隔离。
4. 工程格式 v8、RuntimeSnapshot v1 具备版本、校验和、指纹校验、原子写入与损坏拒绝。
5. 科学数值验证有独立参考实现与对拍，Equation 与 Engine 的节点电压最大差约 `3e-15`。
6. Windows x64 安装器、免安装目录、SHA256 校验、GitHub Release 流水线均已交付。

## 2. 逐项验收

| 编号 | 验收内容 | 结论 | 证据 |
|---|---|---|---|
| A01 | Runtime 独立于 Scene 运行 | 通过 | `netlab/core/runtime/runtime.py`、`test_runtime_state_boundary.py` |
| A02 | Model 不可变、可指纹、唯一实现 | 通过 | `netlab/core/model/model.py`、`test_three_layer_architecture.py` |
| A03 | CompiledModel 为唯一静态编译产物 | 通过 | `netlab/core/compiler/compiled_model.py`、`test_three_layer_architecture.py` |
| A04 | HTTP `create_app()` 工厂与每应用 AppContainer | 部分通过 | 请求内路由已按容器隔离；无请求上下文的 `ScopedService/ScopedFem` 仍回退最后初始化的默认容器，后台线程多应用隔离未完成。证据：`netlab/interfaces/http/app.py`、`netlab/interfaces/service_scope.py`、`test_http_app_factory.py`、`test_extension_transactions.py` |
| A05 | Equation IR 成为 Signal/Circuit 默认执行路径 | 部分通过 | `netlab/core/compiler/equations/`、`netlab/core/compute/assembly.py`、`netlab/core/model/engine_registry.py`、`test_equation_ir_runtime.py`、`test_equation_circuit.py` |
| A06 | ApplicationServices / 插件作用域隔离 | 通过 | `netlab/application/services/`、`test_application_services.py`、`test_plugin_scope_isolation.py` |
| A07 | 插件管理器不再暴露生产私有字段 | 通过 | `PluginManager.lock_path`、`plugin_center/diagnostics.py` |
| A08 | 插件依赖解析校验状态/版本/环 | 通过 | `plugin_center/dependencies.py`、`test_plugin_dependency_resolution.py` |
| A09 | 插件运行时审计守卫与权限校验 | 通过（非 OS 隔离） | `netlab/plugins/security.py`、`test_plugin_security.py` |
| A10 | 插件 API 版本政策 v2 正式 / v1 弃用 | 通过 | `plugin_center/service.py:plugin_api_compatibility`、`test_plugin_center.py` |
| A11 | 插件中心安全页与 API 兼容展示 | 通过 | `frontend/app/plugin_center.ts`、`frontend/e2e/plugin_center.mjs` |
| A12 | 工程格式 v8 迁移链 | 通过 | `netlab/core/model/project.py`、`test_project_migration*.py` |
| A13 | RuntimeSnapshot 版本/校验/异常恢复 | 通过 | `netlab/core/runtime/runtime.py`、`test_runtime_snapshot_resilience.py` |
| A14 | 科学数值独立参考与对拍 | 通过 | `netlab/tests/test_scientific_validation.py`、`docs/validation/SCIENTIFIC_VALIDATION.md` |
| A15 | 架构门禁新增 A8 动态导入检查 | 通过 | `tools/check_architecture.py`、`test_architecture_gate.py` |
| A16 | 前端 10 条 E2E 全量通过 | 通过（2026-12-06 归档；本地产物已清理，本轮未重跑） | `frontend/e2e/` |
| A17 | Windows x64 PyInstaller + Inno Setup 安装器 | 通过 | `netlab.spec`、`tools/packaging/netlab.iss`、GitHub Release 资产 `NetLab-Setup-3.20.2-win-x64.exe` |
| A18 | GitHub Release 自动构建与发布 | 通过 | `.github/workflows/release.yml`、`docs/release/RELEASE_NOTES_v3.20.2.md` |

## 3. 关键测试证据

- `python tools/check_architecture.py`：A1=0、A2 Python total=0/new=0、A2 TS=0、A3=0、A6=[]、A7=[]、A8=0。
- `python -m pytest netlab/tests/test_scientific_validation.py -q`：19 passed（参数化 3 档）。
- `python -m pytest netlab/tests/test_http_app_factory.py netlab/tests/test_help_search.py netlab/tests/test_netlab.py netlab/tests/test_plotkit_frontend_auth.py netlab/tests/test_application_services.py -q`：63 passed。
- 插件测试组（`test_plugin_*.py`）：82 passed。
- 项目/快照测试组（`test_project_*.py`、`test_runtime_snapshot*.py`）：87 passed。
- 前端：`node --test tests/*.test.mjs` 99/99（本轮通过）；`npm run e2e` 10/10 flows（2026-12-06 归档，本轮未重跑）。
- Windows 发布资产：安装器 `NetLab-Setup-3.20.2-win-x64.exe` 51,790,271 bytes（SHA-256 `fd74446a5b1bef9097bde52cf39b0f1ccb60e65ef8ffa336c86b08f167812e0b`），免安装包 `NetLab-3.20.2-win-x64-portable.zip` 75,981,516 bytes；下载后静默安装、`--selftest` 与卸载 smoke 均通过。以上为 GitHub Release 资产；本地 `dist/installer` 可能是旧构建，校验以 Release 资产为准。

## 4. 保留边界与后续建议

1. **A09 插件隔离边界**：当前为受信任进程内模型，不得对外宣称“强制沙箱”。若未来需要承载不可信第三方插件，应增加独立进程/容器执行和跨进程能力 RPC。
2. **安装器签名**：当前未做代码签名，Windows SmartScreen 可能提示；正式分发前建议购买 EV/OV 证书签名。
3. **干净机验证**：本机已做安装/卸载 smoke；建议在无 WebView2 的干净 Windows 10/11 虚拟机补一次升级与卸载回归。
4. **FEM 冻结**：本轮未修改 FEM 计算代码，`tools/check_fem_freeze.py` 通过。
