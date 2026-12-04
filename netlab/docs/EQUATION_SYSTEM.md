# Equation System（P3 方程系统）

> 状态：`Implemented`（P3 最小垂直切片，2026-12-04）。本文描述**当前实现**及其边界；未实现部分明确标注。
> 代码位置：`netlab/core/equation/`。测试：`netlab/tests/test_equation_ir.py`、`test_equation_circuit.py`、`test_equation_compiler.py`。
> 上游：[CORE_MODEL_V2.md](CORE_MODEL_V2.md) 的 Description/Compiled/Runtime 分层；下游：[MODEL_COMPILER.md](MODEL_COMPILER.md)。

## 1. 目标与边界

P3 方程系统把 `CompiledModel` 中的组件描述转换为**与求解器无关的线性方程 IR**，再完成结构分析、装配和数值求解。它解决的是“已编译模型如何变成可求解的方程”，不重新定义模型、Scene 或 Runtime。

当前实现覆盖：

| 领域 | 支持内容 | 方程形式 |
| --- | --- | --- |
| circuit | 电阻、电容、电压源、电流源、电感 | 改进节点分析（MNA），电容/电感用后向欧拉 |
| signal | 源节点、求和节点、增益节点/边 | 信号流线性方程 |

明确不在本切片：

- 二极管等非线性元件、Newton 迭代、代数环求解；
- 机械域核心 EquationProvider：P4 已提供 Domain/EquationProvider 插件注册协议与 `netlab.mechanical_demo` 示例，但 P3 编译器的 `default_providers()` 尚未消费插件注册表；
- DAE 高阶积分器、稀疏矩阵求解器、增量编译；
- 替换或改变现有 `netlab/core/compute/circuit` 引擎默认路径。`EquationCompiler` 是独立适配器，现有 Engine 默认求解流程不变。

## 2. 数据流与分层

```text
CompiledModel (netlab/core/model/compiled_model.py)
        │  nodes / edges / dof_layout / mode
        ▼
EquationProvider.build()          ← CircuitEquationProvider / SignalEquationProvider
        │  EquationProgram（变量、线性方程、约束、诊断）
        ▼
analyze_structure()               → SparseStructure + StructuralAnalysis
        ▼
assemble()                        → AssembledSystem（稠密矩阵 + RHS）
        ▼
NumericalBackend.solve()          → SolverResult
        ▼
CompiledEquationModel             （不可变编译产物，可缓存、可复现）
```

职责边界：

- `EquationProgram` 不引用 `Scene`、`Runtime`、`Engine`，可单独测试与序列化；
- Provider 只做“模型 → 方程”，不改模型、不执行求解；
- Backend 只做“矩阵 + RHS → 数值解”，不关心电路/信号语义；
- `EquationCompiler` 负责选择 Provider、缓存、诊断汇总和求解编排。

## 3. 方程 IR

所有 IR 对象都是 `@dataclass(frozen=True)`，容器使用 tuple，因此同一输入多次编译可逐字段比较并计算稳定指纹。

| 对象 | 字段 | 说明 |
| --- | --- | --- |
| `Variable` | `name, kind, unit, owner, description` | 一个求解自由度；`owner` 指向节点/边 id |
| `Term` | `variable, coefficient` | 线性项 `coefficient × variable` |
| `Equation` | `name, terms, rhs, kind, component` | 形如 `Σ(coefficient × variable) = rhs`；`kind` 为 `algebraic` / `differential` |
| `Constraint` | `name, kind, variables, description` | 预留的约束描述；当前 Provider 不生成约束 |
| `EquationDiagnostic` | `code, message, severity, component, variable, parameter, port, equation` | 可定位诊断；`severity` 默认 `error` |
| `EquationProgram` | `mode, variables, equations, constraints, diagnostics, metadata` | 一次 Provider 构建的完整产物；`to_dict()` / `fingerprint()` |
| `EquationContext` | `time, dt, state` | 求解上下文；`dt` 为空表示直流/静态，`state` 为上一时间步状态 |

`EquationProgram.fingerprint()` 使用 `netlab.core.model.instance_model.stable_fingerprint`，对规范化后的字典做稳定哈希；相同模型与相同上下文得到相同指纹。

### 3.1 变量命名约定

| 来源 | 变量名 | 说明 |
| --- | --- | --- |
| circuit 非地节点 | `V({node.id})` | 节点电压，直接复用 `CompiledModel.dof_layout` |
| 电压源/电感/VCVS/运放等支路 | `I({edge.id})` | 支路电流，按 `dof_layout` 的分组顺序生成 |
| signal 节点 | `node.name or node.id` | 信号变量，`owner_id` 为节点 id |

Provider **不自行发明变量名**：变量集合从 `CompiledModel.dof_layout` 复制。这样方程解可直接回填 Runtime 的节点/支路状态，并保证不同编译器对同一模型产生相同的变量顺序。

## 4. 结构分析

`analyze_structure(program)` 生成：

- `SparseStructure(variables, rows, column_count, nnz, dependency_graph)`：`rows[i]` 是第 i 个方程的非零变量列索引（按变量表顺序）；`dependency_graph` 是 `(方程名, 依赖变量名元组)` 序列；
- `StructuralAnalysis(structure, diagnostics, variable_count, equation_count, degree_of_freedom)`。

检查规则：

| 诊断码 | 触发条件 |
| --- | --- |
| `duplicate_variable` | 变量表中同名变量重复 |
| `unknown_variable` | 方程引用了变量表中不存在的变量 |

`degree_of_freedom = variable_count - equation_count` 只是计数提示，不是完整自由度分析；欠定/超定最终仍由线性求解器暴露。当前不检查二部图最大匹配、代数环或奇异结构。

## 5. 装配与数值后端

`assemble(program, structure)` 把每个方程合并同类项，生成稠密 `AssembledSystem`：

- `matrix: tuple[tuple[float, ...], ...]`，行对应方程，列对应变量；
- `rhs: tuple[float, ...]`；
- `variables: tuple[str, ...]`；
- `structure: SparseStructure`。

`GaussianEliminationBackend.solve(system)` 使用部分主元高斯消元：

- 默认 `singularity_tolerance=1e-12`；
- 返回 `SolverResult(values, method="gaussian_elimination", residual)`；
- 主元小于阈值时抛 `EquationSolveError`（消息包含“奇异/病态”），不返回伪造解；
- 残差按 `max|A x - b|` 计算；`CompiledEquationModel.solve()` 默认残差阈值 `1e-9`。

数值边界：当前是稠密矩阵、双精度、无缩放、无迭代 refinement；电路规模上限受模型 `MAX_NODES=400` 约束，P3 不作为大规模稀疏求解器。

## 6. CircuitEquationProvider（MNA 切片）

### 6.1 变量与方程

- 每个非地节点一条 KCL 方程，变量为 `V(node.id)`；
- 电压源、电感等需要支路电流的元件，额外增加支路变量和一条支路方程；
- 地支路只在 KCL 中出现，不生成地节点变量；
- `!enabled` 边被跳过；端点缺失产生 `missing_endpoint`。

### 6.2 元件戳记

| 元件 | 参数 | 方程/戳记 |
| --- | --- | --- |
| 电阻 | `R > 0` | 电导 `g=1/R`；KCL 源端 `+g(Vs−Vt)`，目标端 `-g(Vs−Vt)` |
| 电容 | `C ≥ 0` | 直流（`dt` 为空）开路；瞬态 `g=C/dt`，等效电流 `g(Vs−Vt) − g·v_prev`，`v_prev` 取 `state["v:{edge.id}"]`，缺省用参数 `v0` |
| 电压源 | `wave, offset, amplitude, delay` | 增加支路电流 `I(edge.id)`；KCL 源端 `+I`、目标端 `-I`；支路方程 `V_s−V_t=waveform_value(params,t)` |
| 电流源 | 同上波形参数 | KCL 源端右端 `−value`、目标端右端 `+value`（正方向为 source→target） |
| 电感 | `L > 0` | 支路电流 `I`；瞬态 KVL `V_s−V_t−(L/dt)I=−(L/dt)·i_prev`，`i_prev` 取 `state["i:{edge.id}"]`，缺省用参数 `initial`；直流时 `V_s−V_t=0` |

参数非法（非数值、`R/L ≤ 0`、`C < 0`）产生 `invalid_parameter` 诊断；当前 Provider 继续使用默认值或跳过该元件，最终由 `CompiledEquationModel.solve()` 拒绝带错误的结果。

### 6.3 状态键约定

瞬态状态使用：

- `v:{edge.id}`：电容上一步电压（source 相对 target）；
- `i:{edge.id}`：电感上一步电流（source→target）。

调用方负责在每一步求解后写回状态；`EquationCompiler.solve_step(model, time, dt, state)` 只负责把状态传入本次编译，不持有跨步状态。这是有意的：Runtime 保存状态，方程编译器保持无状态。

## 7. SignalEquationProvider（信号流切片）

- 源节点（`data["voltage"]` 存在，或 `kind in {"manual","source"}`）：`SIG(node)=value`；
- 有入边的节点：`SIG(node) − Σ(gain_node × gain_edge × SIG(source)) = 0`；
- 无入边且非源节点：`SIG(node)=0`（零初值）；
- 缺少变量/源节点产生 `missing_signal_variable`。

该 Provider 服务于最小垂直切片与对拍，不替代现有 signal Engine 的完整语义。

## 8. EquationCompiler 与缓存

`EquationCompiler(providers=None, max_cache_entries=64)`：

1. 按 `model.mode` 选择第一个 `supports(model)` 的 Provider（默认 circuit 优先、signal 次之）；
2. 计算 `cache_key`（语义模型指纹 `model_fingerprint` + 模型编译器版本 + Provider 名称 + 上下文指纹 + 求解配置），命中则直接返回同一 `CompiledEquationModel`；
3. 未命中时 `provider.build(model, context)` 得到 `EquationProgram`；
4. `analyze_structure`、`assemble`，构造并缓存不可变 `CompiledEquationModel`。

`CompiledEquationModel` 暴露：

| 成员 | 说明 |
| --- | --- |
| `provider` / `model_fingerprint` / `mode` | 产物来源 |
| `program` / `structure` / `system` | IR、稀疏结构（含 `dependency_graph`）、装配系统 |
| `dependency_graph` | 方程名 → 依赖变量名 的只读映射 |
| `solver_config` / `execution_plan` | 求解配置与执行计划 |
| `diagnostics` / `errors` / `has_errors` | 诊断 |
| `cache_key` / `context_fingerprint` | 缓存键与上下文指纹 |
| `manifest()` | 可序列化清单（含 IR、结构、诊断） |
| `solve()` / `is_stale_for(model)` | 求解、缓存失效判断 |

缓存键由语义模型指纹、模型编译器版本、Provider 名称、上下文指纹与求解配置构成；相同模型、相同上下文命中同一对象，命中时不再调用 Provider 构建。模型指纹变化（任何进入模型指纹的节点/边/参数变化）会使旧产物 `is_stale_for(model) == True`；`EquationCompiler` 不会把旧产物静默交给新模型。仅布局/外观编辑（节点 position/size/appearance、边 route/waypoints/anchors/layout/appearance）不进入 `model_fingerprint`，不会触发方程重建。缓存是进程内 FIFO 顺序淘汰（按插入顺序），不落盘。

## 9. 诊断目录

| code | 级别 | 定位 |
| --- | --- | --- |
| `duplicate_variable` | error | `variable` |
| `unknown_variable` | error | `variable` |
| `missing_endpoint` | error | `component=edge.id` |
| `missing_branch_variable` | error | `component=edge.id` |
| `missing_signal_variable` | error | `component=node.id/edge.id` |
| `invalid_parameter` | error | `component`, `parameter` |
| `unsupported_edge_kind` | error | `component`, `parameter="kind"` |
| `singular_matrix` | error（求解时） | `EquationSolveError`，由 Backend 抛出 |

## 10. 验收证据

- `test_equation_ir.py`：IR 可复现、结构行/列、装配与高斯求解、未知变量诊断；
- `test_equation_circuit.py`：signal_chain 输出 27；rc_step 直流工作点；40×0.1ms 后向欧拉瞬态与解析解误差 < 0.03V；奇异系统报错；未知元件诊断；
- `test_equation_compiler.py`：跨编译器可复现；缓存命中且命中时不重复调用 Provider 构建；仅布局变化复用缓存；模型参数变化使旧缓存失效；上下文变化生成不同 cache_key；清空缓存。

运行命令：

```bash
python -m pytest netlab/tests/test_equation_ir.py netlab/tests/test_equation_circuit.py netlab/tests/test_equation_compiler.py -q
```

## 11. 扩展点

新增领域只需实现 `EquationProvider` Protocol：

```python
class EquationProvider(Protocol):
    name: str
    def supports(self, model: CompiledModel) -> bool: ...
    def build(self, model: CompiledModel, context: EquationContext | None = None) -> EquationProgram: ...
```

Provider 必须沿用 `dof_layout` 的变量命名、返回不可变 `EquationProgram`、把无法处理的输入变成带组件/变量/参数定位的诊断。P4 已提供 Domain/EquationProvider 注册协议与 `netlab.mechanical_demo` 外部插件示例（见 `PLUGIN_ARCHITECTURE_V2.md`）；当前 `default_providers()` 尚未自动消费插件注册表，插件 Provider 接入编译流程是后续工作。
