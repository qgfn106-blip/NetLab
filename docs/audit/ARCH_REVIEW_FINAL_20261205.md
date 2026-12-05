# NetLab 架构收敛独立复审记录

> 日期：2026-12-05
> 复审对象：refactor/arch-convergence-20261205（对比 main=e4272c703259272baa86d40be618704d8fec9880）
> 复审方式：独立代理静态审查 + 本地验证；复审仅针对本轮架构收敛改动，不替代 LEGACY_AUDIT 的 A01–A18 全量核查。

## 1. 结论

- **P0：无。**
- **P1 级问题 3 项，其中 1 项为真实发行缺陷并已修复；2 项经调用链复核为接口范围判断偏差，不构成本轮代码回归。**
- **P2 级问题 3 项，1 项已修复，其余作为已登记兼容行为保留。**
- 复审不把“核心分层通过门禁”等同于“全部最终完成”；A05/A06/A10/A18/G5/G8 仍未闭合，结论与 `FINAL_ACCEPTANCE.md` 一致。

## 2. 问题与处置

| 编号 | 复审发现 | 复核结论 | 处置 |
|---|---|---|---|
| P1-1 | Runtime.scene 由 Scene 变为 RuntimeState（netlab/core/runtime/runtime.py），缺少 ensure_engine/capture_checkpoint/restore_checkpoint/rollback_last_step/load_payload；plugin_api/v2 依赖这些 Scene 接口 | **接口范围判断偏差，非回归。** core Runtime 只消费内建 CompiledModel；Plugin API v2 的 PluginRuntime 由插件实现并持有自己的 Scene，经 engine_registry._PluginRuntime 适配，不经过 core Runtime | 在 PLUGIN_COMPATIBILITY.md 明确 core Runtime / PluginRuntime 边界；不向 RuntimeState 注入 Scene 方法 |
| P1-2 | Runtime 直接 create_engine，绕过 Scene.ensure_engine / EngineAssembly，插件引擎生命周期可能被跳过 | **非回归。** 内建装配路径 EngineAssembly → compiled.create_runtime → Runtime.__init__ 仍调用同一 create_engine；插件模式走 EngineRegistry 的插件分支，由插件自建 PluginRuntime，不进入 core Runtime | 保留；引擎生命周期测试与插件 93 项测试通过 |
| P1-3 | sdist 未包含根 frontend/extensions，setup.py 对缺失目录静默跳过，sdist 构建的 wheel 可能缺 netlab/static 与内置插件 | **真实发行缺陷** | 新增 MANIFEST.in；setup.py 的 _copy_runtime_tree 在源目录缺失时抛 RuntimeError；已从 sdist 重建 wheel 验证 721 files、static 123、index.html、_bundled netlab.plotkit 均存在 |
| P2-1 | RuntimeState.to_payload 静默忽略 authored_data 参数 | **兼容行为**：RuntimeState 只承载运行态，不承诺还原编辑初值；需要 authored data 的场景仍走 ProjectDocument/Scene | 保留并在代码 docstring 标注 |
| P2-2 | netlab/core/model/scene.py 的 BlockRuntime 注解未导入 | **已修复**：future annotations 掩盖了 NameError 风险，但类型不可解析 | 改为 dict[str, Any] 注解 |
| P2-3 | ModelCompiler 吞掉 EquationCompiler 异常，只返回 {'error': ...} | **有意降级**：保留旧执行链可运行，同时把错误放在 equation_program 供诊断；不声称方程编译成功 | 保留；SCIENTIFIC_VALIDATION/AUTOMATED_CHECKS 记录边界 |

## 3. 验证证据

```bash
# 架构依赖门禁
python tools/check_architecture.py
# A1 OK(0)、A2 Python OK(total=0,new=0)、A2 TS OK(0)、A3 OK(0)、A6 loaded=[]、A7 loaded=[]

# FEM 冻结
python tools/check_fem_freeze.py
# passed=true, changed=[]

# sdist → wheel 发行验证（复审 P1-3）
python -m build --sdist
python -m pip wheel dist-sdist/netlab-3.20.2.tar.gz --no-deps --no-build-isolation -w /tmp/netlab-sdist-wheel
# wheel 含 netlab/static/index.html、netlab/static 123 files、netlab/_bundled/extensions/plugins/netlab.plotkit/plugin.json
```

## 4. 残留边界

复审确认以下项目仍需后续批次或独立验证，不能因本轮合并而视为完成：

- A05：Equation IR 已进入 ModelCompiler 编译链，但 Runtime 默认执行仍走旧 Engine；EquationProgram 执行接入未完成。
- A06：HTTP server.py 的旧 Simulation/default_simulation 入口仍在，应用服务迁移未覆盖全部路由。
- A10：插件仍是受信任进程内 Python，无 OS 级文件/网络隔离。
- A18：桌面安装器/升级未在干净环境验证。
- G5：独立数值对拍基线仍有限（SCIENTIFIC_VALIDATION 已记录覆盖范围）。
- G8：浏览器 E2E 未执行。
