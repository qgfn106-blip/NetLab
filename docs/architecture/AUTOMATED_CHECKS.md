# NetLab 自动检查与验收门禁

> 当前事实源：docs/architecture/FINAL_ARCHITECTURE.md。本文只记录可重复执行的检查、命令与最近一次证据；不把“规划完成”当作“实现完成”。

## 1. 一键门禁

| 门禁 | 命令 | 通过标准 | 最近证据 |
|---|---|---|---|
| G1 依赖方向 / 无环 | `python tools/check_architecture.py` | A1=0、A2 Python new=0、A2 TS=0、A3=0、A6=[]、A7=[] | 当前工作树全部通过；a2_cycle_baseline 已清空 |
| G2 Model 不可变 / 指纹 | `python -m pytest netlab/tests/test_three_layer_architecture.py netlab/tests/test_p2a_instance_model.py netlab/tests/test_canvas_model.py` | 深层不可变、无运行态、UI 布局不影响数值指纹 | 套件通过；G2 断言在 test_three_layer_architecture.py |
| G3 CompiledModel 独立 | `python -m pytest netlab/tests/test_arch_convergence_contract.py netlab/tests/test_core_v2_contract.py` | 导入 CompiledModel 不加载 compute；确定性指纹；非法模型拒绝 Runtime | 6 个 convergence tests + core v2 合同测试通过 |
| G4 Runtime 隔离 | `python -m pytest netlab/tests/test_arch_convergence_contract.py netlab/tests/test_model_runtime_contract.py netlab/tests/test_runtime_snapshot_api.py` | Runtime 使用 RuntimeState 不创建 Scene；多实例不共享运行态；dispose/重建/快照 | 套件通过；RuntimeState 隔离与快照断言在 test_arch_convergence_contract.py 与 test_runtime_snapshot_api.py |
| G5 Equation IR / Provider | `python -m pytest netlab/tests/test_equation_compiler.py netlab/tests/test_equation_ir.py netlab/tests/test_equation_circuit.py` | signal-flow/circuit-mna 可编译、结构/自由度/稀疏/奇异诊断 | 套件通过；EquationCompiler 已进入 ModelCompiler.compile 默认链 |
| G6 插件生命周期 | 12 个插件测试文件（manager/api/v2/center/sandbox/facade 等） | 依赖顺序/环/失败回滚/卸载保护/v1v2/崩溃恢复 | 93 passed, 1 warning in 9.78s |
| G7 持久化 | `python -m pytest netlab/tests/test_project.py netlab/tests/test_project_migration.py netlab/tests/test_snapshots.py netlab/tests/test_runtime_snapshot_api.py` | project v8 / snapshot file v1 兼容、损坏/指纹/原子写 | 全量 pytest 通过；版本常量见 core/model/project.py 与 core/runtime/runtime.py |
| G8 前端 API 契约 | `python -m pytest netlab/tests/test_frontend_api_contract.py netlab/tests/test_b7_frontend_shutdown_contract.py` | API 契约、关闭流程、DTO 形状 | 套件通过；浏览器端到端不在本机门禁内 |
| G9 发行 / 健康检查 | `python tools/healthcheck.py`；`python -m pip wheel . --no-deps --no-build-isolation -w dist` | 7 项健康检查 passed；wheel 可安装且静态资源/插件随包 | 干净 venv 安装 wheel 后 healthcheck passed=true；wheel 721 files |
| G10 FEM 冻结 | `python tools/check_fem_freeze.py` | changed=[]、passed=true | passed=true, changed=[] |
| G11 文档链接 / 锚点 | `python tools/check_docs_links.py` | broken=0；相对路径与 Markdown heading 锚点均可解析 | 当前工作树 broken=0 |

## 2. 架构门禁细节

`tools/check_architecture.py` 读取 `docs/contracts/layers.yaml`：

- A1：禁止的跨层 import（Domain 不依赖 Compute/Runtime/Scene；Compute 不依赖 HTTP/Application/Plugins；Core 不依赖 Interfaces/Application/Infrastructure）。
- A2：Python 与 TypeScript import 环；基线 `a2_cycle_baseline` 已清空，任何新环都失败。
- A3：模块级可变全局白名单。
- A6：冷启动隔离（导入 core 不加载 server/desktop/plotkit）。
- A7：model 层导入隔离。

## 3. 未纳入自动门禁的边界

1. **G5 数值等价**：Equation IR 的结构编译已自动验证，但旧 Engine 与新 Equation Backend 的逐点数值对拍尚无独立门禁；既有 evals/benchmarks 仅作为基线。
2. **G8 浏览器 E2E**：本机未运行 Playwright/浏览器流程；仅 API 契约与静态构建检查。
3. **G9 Docker/桌面安装器**：Docker 与 PyInstaller 桌面打包未在本机执行；wheel 已验证。
4. **G6 OS 级插件隔离**：插件仍是受信任的进程内代码；权限声明与资源限制是护栏，不宣称 OS 沙箱强制隔离。

以上边界在 FINAL_ACCEPTANCE.md 的十问结论中如实计入，不得用“全绿”掩盖。
