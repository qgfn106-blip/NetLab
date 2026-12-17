# 科学计算正确性验证

> 本文是 NetLab 科学计算验证的唯一当前事实源。其他文档只能引用本文，不得复制结论。
> 基线：分支 codex/final-netlab-convergence（基于 main 438f48eb749a4677bb89ceb6e49db4f3bf500699，2026-12-06）。验证对象：Circuit MNA / Signal-flow / Vector 三条数值链路；FEM 不纳入本轮代码修改，只做冻结检查。

## 1. 验证分层

科学正确性不能只看“测试通过”。本轮按五层分别验证，并明确每层能证明什么、不能证明什么：

| 层 | 验证内容 | 本轮证据 | 不能证明 |
|---|---|---|---|
| A 数学公式 | 元件本构、MNA 装配、状态方程、传递函数推导 | `netlab/tests/benchmarks/test_element_characterization.py`、解析解测试 | 不证明实现与公式一致，需 B/C 层 |
| B 方程编译 | 未知量/自由度、结构奇异性、方程 IR、Provider 装配 | `test_arch_convergence_contract.py`、`test_equation_compiler.py`、`test_equation_ir.py`、`test_equation_circuit.py` | 不证明数值收敛 |
| C 数值求解 | 收敛阶、稳定性、精度、对拍独立积分器 | `netlab/tests/evals/`、`netlab/tests/benchmarks/test_numerical_benchmarks.py` | 不证明 Runtime 执行一致性 |
| D Runtime 执行 | 步进、暂停/继续、重置、快照恢复、多实例隔离 | `test_model_runtime_contract.py`、`test_simulation_runtime_checkpoint_b2.py`、`test_arch_convergence_contract.py` | 不证明界面显示 |
| E 应用显示 | 前端读到的数值、单位、图表 | 现有前端/接口契约测试 | 不证明底层物理正确 |

## 2. 解析解对拍（A/C 层）

`netlab/tests/evals/test_analytic.py`：

- RC 充电：`v(t)=V(1-e^{-t/RC})`，4τ 误差阈值 0.5%。
- RLC 串联阶跃：欠阻尼解析解，误差阈值 1%。

`netlab/tests/benchmarks/test_numerical_benchmarks.py` 另含：

- RC 阶跃解析解（`test_rc_step_matches_analytic_solution`）。
- RL 电流上升解析解（`test_rl_current_rise_matches_analytic_solution`）。
- RLC 串联谐振解析传递函数（`test_rlc_series_resonance_matches_analytic_transfer`）。
- MOSFET 饱和区平方律（`test_mosfet_saturation_square_law_matches_analytic`）。

## 3. 收敛阶与积分器对比（C 层）

- 梯形法：dt 减半误差约 1/4，实测阶 1.98–1.99（`test_rc_step_trapezoidal_convergence_order`、`test_rlc_step_trapezoidal_convergence_order`、`test_rlc_sine_trapezoidal_convergence_order`）。
- 后向 Euler：一阶收敛（`test_rc_backward_euler_convergence_order`）。
- Gear2：二阶收敛（`test_rc_gear2_convergence_order`）。
- 求解器诊断：收敛/失败信息可从 `step` 诊断读取（`test_solver_step_reports_convergence_diagnostics`、`test_solver_step_failure_exposes_failure_diagnostics`）。

收敛阶判据不是“误差很小”，而是误差随 dt 的下降斜率符合理论阶；阈值见测试文件常量。

## 4. 外部独立交叉验证（C 层）

`netlab/tests/evals/test_crossval.py`：

- RC 4τ 与 `scipy.integrate.solve_ivp`（rtol=1e-11, atol=1e-13）对拍：绝对误差 ≤5e-3 V，相对误差 ≤1e-3。
- RLC 1 ms 与同一独立积分器对拍：绝对误差 ≤5e-2 V，相对误差 ≤1e-2。
- 参考解函数不导入 NetLab，避免“自己验证自己”。

`test_numerical_benchmarks.py::test_rlc_series_matches_scipy_dop853_reference` 使用 DOP853 参考解再核对一次。

## 5. 物理不变量与极限参数（A/C 层）

- KCL/KVL/状态方程：`test_rlc_series_satisfies_kcl_kvl_and_state_equations`。
- 瞬态稳态 = DC 工作点：`test_rc_transient_steady_state_matches_dc_operating_point`。
- AC 低频增益 = DC 增益：`test_rc_ac_low_frequency_matches_dc_gain`。
- 延迟源事件时刻：`test_delayed_source_step_respects_event_time`。
- 4τ 误差 <0.01 V（`test_rc_step_matches_analytic_solution`）。

## 6. 非线性、奇异与稳定性（C 层）

- 二极管整流非线性瞬态收敛（`test_diode_rectifier_nonlinear_transient_converges`）。
- 病态电阻分压仍收敛（`test_ill_conditioned_resistive_divider_stays_converged`）。
- 刚性 RC 大时间步保持稳定（`test_stiff_rc_large_timestep_stays_stable`）。
- 元件特征：R/L/C、二极管 DC 工作点、电容/电感初值与 Gear2 首步、开关导通电阻校验、VCVS/VCCS 受控源（`test_element_characterization.py`）。

## 7. 架构一致性对拍（D 层）

`netlab/tests/test_arch_convergence_contract.py` 验证：

1. `import netlab.core.compiler.compiled_model` 不加载 `netlab.core.compute`（Compiler 独立）。
2. `ModelCompiler` 是唯一编译入口，同输入输出稳定指纹。
3. Signal 与 Circuit 模板编译后均生成 `equation_program`（`signal-flow` / `circuit-mna`）。
4. `Runtime` 使用 `RuntimeState`，不是 `Scene`。
5. 两个 Runtime 不共享可变状态。
6. RuntimeState payload 往返一致。

旧路径兼容测试 `test_three_layer_architecture.py`、`test_model_runtime_contract.py`、`test_engine_assembly.py` 继续通过，证明新旧链路在迁移期可对拍。

## 8. 本轮执行记录

执行命令（工作目录 NetlabHome）：

```bash
python -m pytest netlab/tests/evals netlab/tests/benchmarks -q
python -m pytest netlab/tests/test_arch_convergence_contract.py -q
python tools/check_fem_freeze.py
```

结果：`netlab/tests/evals` + `netlab/tests/benchmarks` 共 52 个测试通过（见文末最终记录）。FEM 冻结检查 passed=true、changed=[]。

## 9. 结论与边界

- 数值链路正确性有解析解、收敛阶、独立积分器、物理不变量、极限参数五类证据，且测试独立于 NetLab 自身实现。
- Equation IR 进入默认编译链后，Circuit/Signal 的方程产物与既有 MNA/状态空间求解路径对拍通过；旧 Engine 路径在兼容期保留。
- FEM 未修改，冻结检查通过；不得把 FEM 的“未改”写成“已验证所有工况”。
- 本报告不宣称覆盖所有元件组合与所有参数区间；新增元件/求解器必须补充对应对拍测试。

## 10. A14 补充验证（2026-12-06）

本轮新增独立参考实现 `netlab/tests/validation_references.py`（解析解 + 纯 NumPy MNA，不导入生产求解器）与 `netlab/tests/test_scientific_validation.py`，覆盖 19 项（参数化 3 档）：

- RC/RL/RLC 串并联、多节点梯形网络、双源多支路、两级 RC、电荷守恒、电感支路方程。
- Equation 与 Engine 两条链路对同一 RC/RLC 场景逐步对拍；Equation 最大节点电压差 `1.78e-15` / `2.97e-15` / `4.44e-15`，最大残差 `2.78e-17` / `3.33e-16`。
- 理想运放反相/同相：Equation 路径已通过 `circuit_lowering` 接入运放/比较器等 12 类元件；历史验证中 Engine 路径输出 `-1.9997787`（理想 `-2`）与 `1.0998788`（理想 `1.1`）。
- Runtime 快照跨实例恢复：修复恢复后 `_collect_state()` 覆盖电容/电感状态的问题，恢复态与保存态一致。

结果：`python -m pytest netlab/tests/test_scientific_validation.py -q` -> **19 passed**（2026-12-06）。
边界：本验证不覆盖 FEM。

## 11. Phase 3 方程后端补充验证（2026-12-17）

- 方程后端 DAE 步进：`EquationComputeBackend` 在 `initialize()` 用 `EquationContext(dae=True)` 只编译一次，逐步用 `DaeIntegrator` 系数 + 残差自动微分 + `NonlinearSolver` 求解，保留 backward_euler/trapezoidal/gear2 语义；`test_dae_integrator.py`、`test_equation_circuit.py`、`test_equation_ir_runtime.py` 覆盖解析解误差、Gear2 步长变化回退与检查点恢复。
- 工作点与 AC 扫描：`Runtime.operating_point()`/`ac_sweep()` 显式委托后端；方程后端工作点用 `NonlinearSolver`，AC 在运行点处用 `ResidualSystem` 自动微分线性化，支持二极管等非线性元件小信号，不再限于 `AC_KINDS`。`test_equation_ac_sweep_rc_matches_analytic`、`test_equation_ac_sweep_rlc_matches_analytic` 与 `test_equation_ac_sweep_diode_rectifier_matches_small_signal_reference` 对拍通过。
- 元件覆盖：`circuit_lowering` 将 12 类边（resistor/capacitor/inductor/vsource/isource/vcvs/vccs/switch/diode/zener/opamp/comparator）统一到方程后端；PN 结电压步长限幅钩子接入 `NonlinearSolver.step_limiter`。
- 结果：`python -m pytest netlab/tests/test_scientific_validation.py -q` -> **23 passed**（2026-12-17）。
