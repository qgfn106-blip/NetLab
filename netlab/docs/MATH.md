# Netlab 数学原理总览

> 最后更新：2026-12-06
> 本页是数学文档的入口与地图，不复制求解器与元件的长篇推导。三个专题是公式与算法的单一事实源；代码锚点以类名/函数名定位；行号随源码重构漂移时不在此逐行维护。

> **范围声明**：本页覆盖节点连接网络、信号流、电路 MNA、数值求解与信号/电路分析。FEM 场求解与并网逆变器控制链的专题推导不在本页展开，分别见 [`../../docs/validation/SCIENTIFIC_VALIDATION.md`](../../docs/validation/SCIENTIFIC_VALIDATION.md) 与对应代码/试验文档。

## 0. 符号表

| 符号 | 含义 |
| --- | --- |
| `V, E` | 节点集合与有向连接集合 |
| `s(e), t(e)` | 连接 `e` 的源节点与目标节点 |
| `D` | 节点记录域：字段名到标量/数组的映射 |
| `S_v, S_e` | 节点与连接的跨步状态 |
| `Θ_v, Θ_e` | 节点与连接参数 |
| `f_v` | 节点更新算子 |
| `g_e` | 连接/方法传递算子 |
| `Δt` | 单步时间增量 |
| `z⁻¹` | 单步延迟算子 |
| `A x = b` | 电路 MNA 线性化系统 |
| `E ẋ = A x + B u` | 描述符状态空间形式 |
| `W(jω)` | 信号流网络的复数频响矩阵 |
| `y = (I-W(jω))⁻¹ b` | 复数网络频响方程 |

## 1. 全局地图

Netlab 把系统建模为“节点 + 有向连接”的离散网络：

```mermaid
flowchart TB
    Model["Model: V, E, ports, state"] --> Compile["ModelCompiler：拓扑 / SCC / 延迟切分 / 方程 IR"]
    Compile --> Compiled["CompiledModel：不可变计划"]
    Compiled --> Runtime["Runtime：一步事务 / 状态 / 记录"]
    Runtime --> Signal["信号流：f_v 与 g_e"]
    Runtime --> Circuit["电路：元件 stamp 到 A x = b"]
    Signal --> Record["Recorder / probes"]
    Circuit --> Record
    Record --> Analysis["时域 / 周期 / 相图 / 频响 / 描述符分析"]
```

对应到最终分层，数学职责分为四段：

| 段 | 数学内容 | 代码位置 |
| --- | --- | --- |
| Domain | 物理对象与拓扑：节点、连接、端口、块、参数字段；不含 UI | `netlab/core/domain/model.py`、`core/domain/blockdefs.py` |
| Compiler | 拓扑序、SCC 收缩、延迟切分、自由度布局、方程 IR、装配计划 | `netlab/core/compiler/compiler.py`、`core/compiler/equations/` |
| Runtime | 一步事务：状态推进、代数环处理、记录、快照/回滚 | `netlab/core/runtime/runtime.py`、`core/runtime/state.py` |
| Compute | 纯数值：信号方法、MNA/Newton/积分、频响、指标 | `netlab/core/compute/` |

## 2. 三个专题

| 专题 | 内容 | 主要实现锚点 |
| --- | --- | --- |
| [架构数学](math/ARCHITECTURE_MATH.md) | 网络形式化、状态/参数、求值顺序、SCC、事务、MNA、Newton、离散积分、复杂度 | `netlab/core/domain/model.py`、`core/compiler/compiler.py`、`core/runtime/runtime.py`、`core/compute/circuit/solver.py` |
| [元件数学](math/ELEMENT_MATH.md) | 12 种信号流方法与电路元件 `prepare/stamp/update` 方程 | `netlab/core/compute/methods.py`、`core/compute/circuit/elements.py` |
| [分析数学](math/ANALYSIS_MATH.md) | 采样、指标、周期、频谱、相图、传递函数、Bode、M0–M4 描述符分析 | `netlab/core/compute/analysis.py`、`transfer.py`、`circuit/descriptor_analysis.py` |

## 3. 两种计算模式

| 模式 | 基本未知量 | 主要计算 | 拓扑/状态特点 |
| --- | --- | --- | --- |
| 信号流 | 节点记录 `D` | 连接方法传递数据，节点计算并更新记录 | 非延迟边按拓扑序；延迟边读取上一拍 |
| 电路 | 非地节点电压与支路电流 | 元件盖章，Newton 迭代线性化后求 MNA | 电容/电感保留历史状态，步失败回滚 |
| 复数分析 | 节点复数相量 | 逐频求解 `(I-W(jω))y=b` 或复数 MNA | 与瞬态共用模型与端口，但未知量在频域 |

二者共享 `dt`、场景时钟和记录/分析边界，但不共享同一套未知量。不要把信号层的 `resistor` 方法等同于电路层的物理电阻元件。

## 4. 阅读路径

1. 先读 [架构数学](math/ARCHITECTURE_MATH.md)，建立 `N=(V,E,s,t,Port,delay)`、算子、SCC 与求解顺序。
2. 再读 [元件数学](math/ELEMENT_MATH.md)，查看每种连接方法和 MNA 元件的具体离散式。
3. 最后读 [分析数学](math/ANALYSIS_MATH.md)，把录制数据、频响与描述符结果接起来。
4. 需要代码导航时回到 [CODE_GUIDE.md](CODE_GUIDE.md)；需求与决策以项目所有者的私有资料为准（不在本仓库）。

## 5. 图示索引

正文以 Mermaid 为可编辑主图；以下为静态与交互阅读附件：

- **数学计算管线（交互式总览）**：[math-pipeline.html](math/assets/math-pipeline.html) · [math-pipeline.svg](math/assets/math-pipeline.svg)
- [网络结构](math/assets/network-structure.svg)
- [信号流一拍求值](math/assets/signal-evaluation.svg)
- [MNA 装配与 Newton](math/assets/mna-newton.svg)
- [分析数据流](math/assets/analysis-pipeline.svg)

Archify 工作流：`archify finalize <type> <candidate.json> <output.html>` 生成独立 HTML；`archify export-svg <type> <candidate.json> <output.svg|stem>` 导出静态 SVG。两张产物同源，修改图时只改 `candidate.json`，不要手改 HTML/SVG。

## 6. 关键公式速查

### 6.1 一步事务

对非延迟边按拓扑序计算 `v_i ← f_v(D_v, S_v, Θ_v, t)`，对每条边执行 `D_t ← g_e(D_s, D_t, S_e, Θ_e, Δt)`；延迟边读取上一拍缓存 `z⁻¹D_t`。所有写入先进入事务暂存，整步成功后提交，失败则丢弃。

### 6.2 信号流与电路

- 信号流：`y_e = g_e(u_s, u_t; θ_e)`，节点 `u_v = f_v({y_e}_{e→v}; θ_v)`。
- 电路：`A(x)x = b(x)`，`A = Σ_e stamp_e(x)`；Newton 求解 `J Δx = -F(x)`，`J = ∂F/∂x`。
- 瞬态积分：后向欧拉 `x_{n+1}=x_n+Δt f(x_{n+1})`；梯形 `x_{n+1}=x_n+Δt/2[f(x_n)+f(x_{n+1})]`；Gear2/BDF2 使用二阶历史。Equation provider/backend 的共享伴随模型实现在 `core/compute/integration.py`，未显式指定时默认 trapezoidal；科学对拍测试会显式传 `backward_euler` 以保持既有参考语义。

### 6.3 频响与描述符

- 信号流：`W_ij(jω)=g_ij(jω)`，`y=(I-W)⁻¹b`；延迟 `e^{-jωT}` 精确代入。
- 电路：复数 MNA `(G+jωC)x=b`；工作点线性化得到 `E ẋ = A x + B u`，极点解 `det(λE-A)=0`，零点解 Rosenbrock 系统矩阵。

## 7. 实现边界

- 信号连接方法注册在 `netlab/core/compute/methods.py`，统一接收源/目标只读视图、参数、跨步状态和 `dt`。
- 电路真实实现位于 `netlab/core/compute/circuit/`；`core/compute/nodal.py` 是兼容导出层，不是推导的主要代码位置。
- Runtime 的唯一入口是 `core/runtime/runtime.py:175 Runtime`；`core/compute/simulation.py:320 Simulation` 是旧容器兼容面，新代码应通过 `ApplicationServices` 创建 Runtime。
- M0–M4 描述符分析的 DC 工作点、频响、非线性线性化、极点/零点和阶跃数学已实现并有测试；后端 `POST /api/analysis/tf` 支持 `mode="circuit"`。前端电路场景会转入「电路分析工作台」（`frontend/app/analysis_workbench.ts`）；信号场景由 `frontend/app/analysis.ts` 的 `runAnalysisTransfer()` 发起 `analysisTfRequest`，电路场景不再走该信号旁路。详见[分析数学 §7.5](math/ANALYSIS_MATH.md)。
- 代码实现、测试结果与计划是三类不同事实。本文只描述可在源码中找到的实现；未执行的测试不在这里宣称通过。

## 8. 维护约定

1. 公式与代码锚点变更时，同步更新对应专题；本页只维护地图。
2. 新增 chart 必须用 Archify candidate 生成 HTML + SVG，并在此登记。
3. 文档中的相对路径必须可解析；提交前用仓库文档链接检查工具验证。
