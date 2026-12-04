# Model Compiler（模型编译器）

> 状态：`Implemented`（P2 三层模型 + P3 方程编译衔接，2026-12-04）。本文描述当前 `netlab/core/model/compiled_model.py` 与 `netlab/core/equation/compiler.py` 的实际行为，不把规划写成实现。
> 相关文档：[CORE_MODEL_V2.md](CORE_MODEL_V2.md)、[EQUATION_SYSTEM.md](EQUATION_SYSTEM.md)、[ARCHITECTURE_BOUNDARIES.md](ARCHITECTURE_BOUNDARIES.md)。

## 1. 两阶段编译

```text
Model（不可变描述）
   │  Model.compile()
   ▼
CompiledModel（结构编译产物：节点索引、邻接表、拓扑序、组件、DOF 布局、方程结构、装配计划、诊断）
   │  EquationCompiler.compile(CompiledModel)
   ▼
CompiledEquationModel（方程 IR、稀疏结构、装配系统、求解配置、执行计划、诊断）
```

两阶段职责分离：

- **Model Compiler**：只做模型结构层编译，不生成数值矩阵、不执行求解；
- **Equation Compiler**：消费 `CompiledModel`，生成并求解方程，不修改模型，不接管现有 Engine 默认路径。

这样做的原因：模型结构编译（拓扑、索引、DOF）与领域方程构建（MNA、信号流、机械方程）变化频率不同；把两者硬绑在一起会导致每次方程扩展都重写结构编译。

## 2. Model Compiler 输入

`Model`（`netlab/core/model/model.py:25`，`@dataclass(frozen=True)`）字段：

| 字段 | 说明 |
| --- | --- |
| `mode` | `"circuit"` / `"signal"` 等 |
| `integration` | 默认 `"trapezoidal"`，当前用于模型描述，方程切片默认后向欧拉 |
| `solve_algebraic` | 是否求解代数环 |
| `nodes` / `edges` | `NodeDesc` / `EdgeDesc` 元组 |
| `blocks` | `FrozenSequence` 的块实例描述 |
| `fingerprint` | 描述指纹 |
| `source_revision` | 来源 Scene revision |

`Model.from_scene(scene)` 通过 `scene.to_payload(include_state=False, authored_data=True, include_all_blocks=True)` 构造；`Model.from_payload(payload)` 校验 `nodes`/`edges`/`blocks` 类型。`Model.compile()` 调用 `compile_model(self)`。

## 3. Model Compiler 输出

`CompiledModel`（`netlab/core/model/compiled_model.py:289`，`@dataclass(frozen=True)`）关键字段：

| 字段 | 含义 |
| --- | --- |
| `nodes` / `edges` / `blocks` | 冻结后的描述快照（tuple） |
| `node_index` / `edge_index` | id → 位置映射（FrozenMapping） |
| `adjacency` | 只含启用边的邻接表 |
| `order` | 拓扑序（circuit 不判环；signal 有环时退回声明序并给 warning） |
| `components` | `ComponentDescriptor(entity,id,kind,executor,label,params_digest,inputs,outputs)` |
| `dof_layout` | 变量布局：circuit 的 `V(node.id)` / `I(edge.id)`，signal 的节点变量 |
| `equation_structure` | `method`（`modified_nodal_analysis` / `signal_flow`）、节点/支路方程计数、变量数 |
| `assembly_plan` | `validate_topology → build_node_components → build_edge_methods → build_dof_layout → initialize_runtime_state` |
| `compiler_version` | `model-compiler/1.0.0` |
| `model_fingerprint` | 模型指纹 |
| `diagnostics` | 编译诊断（FrozenSequence） |
| `fingerprint` | 编译产物指纹 |

`CompiledModel` 还提供 `manifest()`、`execution_payload()`、`create_runtime(scene, initial_state, block_instances, solver_options)`、`cache_key`、`has_errors`。`create_runtime` 在 `has_errors` 时拒绝建 Runtime。

### 3.1 组件与变量

`ComponentDescriptor` 的 `executor` 按以下顺序解析：`circuit` 节点 → `node`；元素 → `ELEMENT_SPECS`；其他 → 插件 compute/method spec。`variables` 由 `VariableDescriptor(name,kind,owner_id,owner_kind)` 组成：

- circuit：非地节点按 id 排序 `V(node.id)`；支路电流按“电感 → 电压源及 `BRIDGE_VSOURCE_KINDS` → VCVS → 运放/比较器”分组，再按边顺序生成 `I(edge.id)`；
- signal：按拓扑序生成 `node.name or node.id`。

### 3.2 指纹与确定性

`_fingerprint_payload` 排除节点 `position/size/appearance` 与边 `route/waypoints/anchors/layout/appearance`，即呈现信息不进入模型编译缓存键。节点/边 id、kind、params、连接关系、blocks 进入指纹。稳定指纹使用 `stable_fingerprint`（规范化 JSON + 哈希），同一逻辑模型不同进程得到相同指纹。

## 4. 编译流水线

`compile_model(model)` 的固定顺序：

1. 校验重复节点 id、重复边 id、缺失端点，违反时生成 error 诊断；
2. 计算拓扑序：circuit 允许 MNA 环；signal 检测环并给 `cycle_detected` warning，顺序退回声明序；
3. 建立 `node_index` / `edge_index` / `adjacency`（仅启用边）；
4. 建立组件列表（节点组件 + 边组件）与变量布局 `dof_layout`；
5. 生成 `equation_structure` 与 `assembly_plan`；
6. 计算 `model_fingerprint` 与 `fingerprint`，冻结为 `CompiledModel`。

`EquationCompiler` 的流水线：

```text
resolve_variables → build_equations → build_sparse_structure → assemble_system → solve_linear
```

## 5. 缓存与失效规则

### 5.1 Model 缓存

`Model.cache_key` 与 `Model.fingerprint` 同义，由模型描述生成；`CompiledModel.cache_key == CompiledModel.fingerprint` 是编译产物完整清单的指纹（含表现层字段）。方程缓存按语义模型指纹 `CompiledModel.model_fingerprint`（即 `Model.fingerprint`）判等，不按 `CompiledModel.cache_key` 判等。模型任何影响结构的编辑都会改变 `model_fingerprint`；仅移动节点、改颜色/布局不会改变 `model_fingerprint`（呈现信息被排除）。

### 5.2 Equation 缓存

`EquationCompiler` 缓存键包含：

- `CompiledModel.model_fingerprint`（语义模型指纹，排除布局/外观）；
- `CompiledModel.compiler_version`；
- `EquationContext.fingerprint()`（`time`、`dt`、`state`）；
- Provider 名称；
- 求解配置（`solver_options` 规范化后的元组）。

缓存容量默认 64，按插入顺序淘汰最旧项（不是严格 LRU 访问序）。`CompiledEquationModel.is_stale_for(model)` 用 `model.model_fingerprint != self.model_fingerprint` 判断；**禁止**在模型已变化时静默复用旧方程产物。

### 5.3 增量编译边界

当前实现是模型级增量，而非子图级增量：

- 同一 `Model` 重复编译直接从 `EquationCompiler` 缓存返回，不重复调用 Provider 构建（见 `test_cache_hit_skips_provider_build`）。
- 仅调整节点 `position/size/appearance` 或边的 `route/waypoints/anchors/layout/appearance` 属于布局编辑，不进入模型指纹，因此 `CompiledModel.model_fingerprint` 不变，方程缓存继续命中（见 `test_layout_only_change_reuses_compiled_equations`）。
- 节点/边的类型、参数、拓扑、块或求解配置变化会生成新的 `model_fingerprint`，整模型重新构建；当前不维护子图/局部方程缓存，也不对编辑做差量修补。
- 模型级缓存的淘汰规则与容量见 §5.2；调用方可显式 `clear_cache()` 释放全部缓存。

### 5.4 失效测试

`netlab/tests/test_equation_compiler.py` 覆盖：

- 两个编译器对同一模型输出相同 `cache_key` 与 `program.fingerprint()`；
- 同模型同上下文缓存命中（返回同一对象），命中时不重复调用 Provider 构建；
- 仅移动/改色不改变 `model_fingerprint`，复用同一方程产物；
- 修改 `R` 后新旧 `cache_key` 不同、旧产物 `is_stale_for` 为真；
- 上下文变化产生新缓存键但模型指纹不变；
- `clear_cache()` 后缓存大小归零。

## 6. 诊断

Model Compiler 诊断至少覆盖：

| code | 触发 |
| --- | --- |
| `duplicate_node_id` | 节点 id 重复 |
| `duplicate_edge_id` | 边 id 重复 |
| `missing_endpoint` | 边端点不存在 |
| `cycle_detected` | signal 拓扑存在环（warning） |

Equation Compiler 诊断见 [EQUATION_SYSTEM.md §9](EQUATION_SYSTEM.md)。

诊断必须定位到组件/端口/方程/参数之一；当前 `EquationDiagnostic` 支持 `component`、`variable`、`parameter`、`port`、`equation` 五个定位字段（Provider 当前主要填充前三个，`port`/`equation` 供新增 Provider 与后续扩展使用）。

## 7. 与 Runtime 的边界

- `CompiledModel.create_runtime()` 创建独立 Runtime；Runtime 拥有可写节点状态、时间步和求解缓存；
- `CompiledEquationModel` 不创建也不持有 Runtime；瞬态状态由调用方通过 `EquationContext.state` 传入；
- 方程编译产物不得反向修改 `CompiledModel` 或 `Model`；
- 现有 `netlab/core/compute/circuit` 引擎路径保持默认行为不变，P3 通过独立适配器接入。

## 8. 当前限制与后续

- 不支持子图级增量编译：任何影响 `model_fingerprint` 的编辑都会按整模型重建（布局编辑不失效，见 §5.3）；
- 缓存只在进程内，不持久化到磁盘；
- Equation Provider 仅 circuit/signal 两个最小切片，非线性、机械域尚未接入；
- 稀疏结构只供诊断与装配索引，数值后端仍是稠密高斯消元；
- P4 已提供 Domain/EquationProvider/Solver 插件注册协议与 `netlab.mechanical_demo` 示例；`EquationCompiler` 当前仍只使用内置 `default_providers()`，尚未把插件注册表接入编译流程。
