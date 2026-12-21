# RHINE LAB · NETLAB

> 最后更新：2026-12-06

> **节点拓扑、非线性动态、二维矢量，放在同一个可操作的本地仿真台。**
> 纯本地运行：一个 Python 进程 + 一个浏览器页面，不依赖任何云服务或外网资源。

![信号流与实时曲线](docs/assets/signal-flow.png)

[交互式架构图](docs/architecture/assets/netlab-layers.html) · [静态 SVG](docs/architecture/assets/netlab-layers.svg) · 当前架构事实源：[docs/architecture/FINAL_ARCHITECTURE.md](docs/architecture/FINAL_ARCHITECTURE.md)

---

## 这是什么

Netlab 是一个面向电子、动态系统与电力电子的交互式仿真工作台。它把不同的计算内核放进同一套界面与数据模型里：

| 工作区 / 能力 | 计算内核 | 适合表达 |
| --- | --- | --- |
| **信号流 / 矢量** | 有向图，节点持有数据字典，连接是纯函数 | 信号链、滤波器、状态空间、非线性振子、相图 |
| **电路** | 节点电压法（MNA）+ Newton 迭代 | R/L/C、二极管、BJT/MOSFET、运放、比较器、逻辑门、555、变压器…… |
| **复数分析层（R39）** | 复数图 `(I-W(jω))y=b` / 复数 MNA | 频响、Bode、精确 `e^{-jωT}` 延迟、RC/RLC 网络、MIMO 相位 |
| **插件扩展（R40）** | 插件 API v1/v2 + 插件中心 + 独立引擎模式 | 自定义节点/连接/元件/分析算法/数据格式/面板/视觉/模板 |
| **运行态快照** | Runtime 快照 `netlab-runtime-snapshot-file/1` | 保存/恢复仿真时钟、运行态与场景状态，用于复现与交接 |

所有工作区共享：网格化画布、实时曲线、回放时间轴、工程文件（`*.netlab`，当前 `version: 8`）、插件与扩展机制。

## 下载与安装

- Windows x64 安装包：[NetLab-Setup-3.20.2-win-x64.exe](https://github.com/qgfn106-blip/NetLab/releases/download/v3.20.2/NetLab-Setup-3.20.2-win-x64.exe)（约 50 MiB；当前未签名，首次运行可能出现 SmartScreen 提示）。
- Release 附件同时提供 `SHA256SUMS` 与免安装目录压缩包（约 73 MiB）；源码运行与离线部署见 [INSTALL.md](INSTALL.md)。

## 主要能力

- **电路求解器**：梯形法 / 后向欧拉 / **Gear2（BDF2）** 三种积分方法；Newton-Raphson + gmin stepping + source stepping 自愈收敛；稀疏矩阵求解；**DC 工作点**（`.op`）与 **AC 小信号扫频 / Bode**（工作点线性化 + 复数 MNA）。
- **信号流与动态系统**：R34 s 域传递函数、R35 字段自动匹配、R36 非线性/非定常求解、R37 全局总传函与 A/B/C/D 导出、R38 相图与动态性能指标。
- **复数分析层（R39）**：`complex_support.py` 边界转换、`analysis.frequency_response()` 统一频响入口、复数 MNA、精确延迟。
- **插件扩展（R40）**：`netlab-plugin/1` manifest、独立插件包、`netlab.plugin_api.v1`/`v2`、应用内插件中心、权限闸门与诊断、自定义分析/数据格式/面板/视觉/模板、独立 `EngineProtocol` 引擎模式。
- **插件安全边界**：插件运行在受信任的进程内；manifest 权限闸门 + 运行时审计守卫可拦截未授权的文件/网络/子进程/ctypes 调用，`PluginContext.run_sandboxed()` 提供进程级资源限制（超时、内存、CPU、进程数、文件数）。以上不构成操作系统级强制隔离，第三方不可信插件不应直接运行。
- **运行态快照**：`GET /api/runtime/snapshot` 导出、`POST /api/runtime/snapshot/restore` 恢复；前端“仿真”菜单支持保存/载入快照文件。
- **元件库**：电阻、电容、电感、独立/受控源、二极管、稳压管、LED、开关、NPN/PNP、NMOS/PMOS、运放、比较器、D 触发器、逻辑门、555、LDO、计数器/移位寄存器、ADC/DAC、变压器与耦合电感。
- **交互**：实时曲线、波形回放与时间轴拖拽、采样间隔、预计算窗口、工程保存/加载、画布模板与全局扩展。
- **简单画布与可调节 UI**：`netlab-ui/1` profile、simple/professional 双模式、颜色令牌、布局参数、视图内设计均已接入；颜色编辑器离线 vendored iro.js 5.5.2 色轮，保留原生颜色输入回退。
- **离线优先**：静态资源全部随包分发，无 CDN、无外部字体、无遥测。

## 示例应用

`MyProject/`（本地示例目录：已被 `.gitignore` 排除、不随仓库分发）用于放置可直接打开的运行示例（信号流、电路与跨域组合）；仓库内同名工程作为测试夹具存于 `netlab/tests/fixtures/projects/`，可复制到 `MyProject/` 后打开。例如并网逆变器控制链示例：平均模型 `grid_inverter_avg.netlab`（三相电网 + `abc_dq` + LCL `state_space`）、`pll_template.netlab`（SRF-PLL）、`grid_inverter_current.netlab`（dq 电流环 + 双 PI + 前馈解耦）、`grid_inverter_switch.netlab`（六开关三相桥趋势验证）。

![非线性滑模控制网络](docs/assets/nonlinear-control.png)

## 快速开始

需要 **Python 3.11+**（Windows / macOS / Linux 均可）。

```bash
python -m pip install -r netlab/requirements.txt
python -m netlab.run
```

浏览器会自动打开 <http://127.0.0.1:8010/>。Windows 也可以双击 `netlab/start.bat`。

常用参数：

```bash
python -m netlab.run --port 8020 --no-browser
```

桌面窗口版（可选，需要 pywebview + WebView2）：

```bash
python -m pip install -r netlab/requirements-desktop.txt
python -m netlab.desktop
```

更完整的安装方式（含**完全离线安装**、局域网共享、防火墙设置）见 [INSTALL.md](INSTALL.md)。

## 目录结构

```text
.
├─ frontend/                 前端（HTML/CSS/TypeScript，经 esbuild 构建）
│  ├─ index.html
│  ├─ style.css
│  ├─ app/                  编辑器、分析、工作台、图表等前端模块
│  ├─ app.js                构建产物
│  └─ desktop-shim.js       桌面壳注入
├─ netlab/                   后端包（分层：interfaces → application → core）
│  ├─ bootstrap/             组合根：应用服务、桌面/CLI 入口（HTTP app 桥接待接入）
│  ├─ interfaces/            HTTP / 桌面 / CLI 适配层
│  ├─ application/           用例服务：project / simulation / analysis / results / plugin
│  ├─ core/
│  │  ├─ contracts/          跨层稳定契约（Model / Compiler / Runtime / Compute / Solver）
│  │  ├─ domain/             领域模型（Model、记录、拓扑、端口、BlockDef）
│  │  ├─ compiler/           编译期：ModelCompiler、CompiledModel、方程编译器、Provider
│  │  ├─ runtime/            运行态权威：Runtime、RuntimeState、快照
│  │  ├─ compute/            数值后端：信号流、电路 MNA、分析、FEM、传输函数
│  │  ├─ model/              兼容层（Scene/Block/Project/UI profile 与历史导入路径）
│  │  ├─ common/             通用工具（canonical、clock、limits、profiling）
│  │  └─ compatibility/      Scene 适配等兼容代码
│  ├─ plugins/               插件管理器、门面、宿主、RPC、权限、资源沙箱
│  ├─ plugin_api/            稳定插件 API v1 / v2
│  ├─ plugin_center/         应用内插件中心
│  ├─ infrastructure/        文件系统、持久化等基础设施
│  ├─ server.py、server_*.py HTTP 入口与路由（逐步迁移至 interfaces/http）
│  ├─ run.py / desktop/      浏览器启动与桌面窗口
│  ├─ tests/                 后端测试与夹具
│  └─ docs/                  CODE_GUIDE、MATH、插件与扩展文档
├─ docs/                     架构、验收、验证、审计与发行文档
│  └─ architecture/assets/   Archify 生成的交互式架构图与静态 SVG
├─ extensions/               内置/用户插件目录
├─ tools/                    架构门禁、健康检查、冻结检查、性能脚本
└─ tests/ 等                 仓库级测试与辅助文件
```

## 文档

- [ARCHITECTURE.md](ARCHITECTURE.md) —— 分层、场景数据模型、求解器、插件层与前端数据流（含[分层图](docs/architecture/assets/netlab-layers.svg)）
- [netlab/docs/CODE_GUIDE.md](netlab/docs/CODE_GUIDE.md) —— 目录地图、模块职责、关键符号与调用链
- [netlab/docs/MATH.md](netlab/docs/MATH.md) —— 数学原理导航：网络架构、信号流与电路元件、仿真分析三份专题
- [netlab/docs/EXTENSIBILITY_ARCHITECTURE.md](netlab/docs/EXTENSIBILITY_ARCHITECTURE.md) —— 插件 API v1/v2、工程格式 v8、UI profile、EngineProtocol
- [netlab/docs/PLUGIN_GUIDE.md](netlab/docs/PLUGIN_GUIDE.md) —— 插件包开发与本地加载
- [netlab/docs/PLUGIN_CENTER.md](netlab/docs/PLUGIN_CENTER.md) —— 应用内插件中心：扫描、加载、依赖、权限、配置与诊断
- [OPERATION.md](OPERATION.md) —— 界面速览、快捷键、建图/建电路、曲线与回放、工程文件
- [INSTALL.md](INSTALL.md) —— 安装、离线部署、局域网访问、故障排查

## 扩展与插件

- 插件包放在 `extensions/plugins/<plugin-id>/`，每个包包含 `plugin.json`、Python 入口与可选说明；仓库内已随附内置插件 `netlab.plotkit`。
- 插件从 `netlab.plugin_api.v1` 或 `v2` 导入稳定接口；现有 `signal`/`circuit`/`vector` 内核不可替换，但可以注册新的引擎 mode。
- 插件能力：节点计算、连接函数、电路元件、分析算法、数据导入导出、面板、视觉、模板、独立引擎。
- 插件中心提供扫描、加载、依赖检查、manifest 权限闸门、运行时审计守卫、配置与诊断；辅助重计算可选进程级资源限制。受信任进程模型不是 OS 强制沙箱，第三方不可信插件不应直接运行。
- 完整规范见 [EXTENSIBILITY_ARCHITECTURE.md](netlab/docs/EXTENSIBILITY_ARCHITECTURE.md)，上手示例见 [PLUGIN_GUIDE.md](netlab/docs/PLUGIN_GUIDE.md)，应用内管理见 [PLUGIN_CENTER.md](netlab/docs/PLUGIN_CENTER.md)。

<!-- BEGIN LAST 20 UPDATES -->

## 最近更新（自动记录最近 20 次）

| 日期 | 更新内容 |
|---|---|
| 2026-12-21 | feat(frontend): 原理图第二轮反馈：classic 框符号、mirror 引脚、studio 实时编辑 |
| 2026-12-19 | fix(frontend): restore classic schematic geometry, live export preview editing |
| 2026-12-18 | feat(schematic): GB 原理图符号渲染、正交布线与导出预览（M1–M3） (#102) |
| 2026-12-18 | fix(frontend): review fixes for classic node disc and preview race; record review |
| 2026-12-18 | feat(schematic-export): live export dialog, aligned GB pins, margin/scale (M3) |
| 2026-12-18 | feat(frontend): GB schematic nodes, ground symbol and orthogonal wire routing (M2) |
| 2026-12-18 | feat(frontend): draw circuit devices from gb.json symbols (M1) |
| 2026-12-18 | test(solver): 覆盖表达式 AST 求值/微分与序列化 |
| 2026-12-17 | test(solver): 添加 Phase 3 求解器影子报告 |
| 2026-12-17 | feat(solver): 完成求解器架构 Phase 3 统一求解链路 |
| 2026-12-12 | test(packaging): 使用 PEP 517 构建 wheel |
| 2026-12-12 | test(solver): 补充 D-5 影子报告 |
| 2026-12-12 | docs: 更新 README 最近更新条目 |
| 2026-12-12 | fix(r05): 收敛技术复审遗留缺陷 |
| 2026-12-06 | docs(release): correct published Windows asset sizes |
| 2026-12-06 | fix(release): parse version robustly in portable packaging |
| 2026-12-06 | fix(ci): split plugin center UI helpers and refresh README changelog |
| 2026-12-06 | feat: complete A01-A18 architecture convergence and Windows release |
| 2026-12-06 | refactor(arch): execute supported models through equation IR by default (A05) |
| 2026-12-06 | refactor(arch): formalize equation IR, compute backend, runtime state boundary (A01-A03) |

<!-- END LAST 20 UPDATES -->

## 离线使用

Netlab 设计为**每人一份、本机运行**：服务默认只监听 `127.0.0.1`，你在自己电脑上打开 `http://127.0.0.1:8010/`，数据不出本机。

如果你的目标机器不能联网，请按 [INSTALL.md](INSTALL.md) 的“完全离线安装”章节准备 wheelhouse 与 PlotKit wheel；运行时不访问外网。

## 参考资料

### 架构与验收

- [docs/architecture/FINAL_ARCHITECTURE.md](docs/architecture/FINAL_ARCHITECTURE.md) —— 冻结的目标架构与唯一事实源
- [docs/architecture/FINAL_DEPENDENCY_RULES.md](docs/architecture/FINAL_DEPENDENCY_RULES.md) —— 层与合法依赖、绝对禁止项、兼容层规则
- [docs/architecture/DEPENDENCY_GRAPH.md](docs/architecture/DEPENDENCY_GRAPH.md) —— 依赖方向图与门禁结果
- [docs/architecture/ARCHITECTURE_MIGRATION_MAP.md](docs/architecture/ARCHITECTURE_MIGRATION_MAP.md) —— Batch 0–8 迁移状态与兼容退出条件
- [docs/architecture/FINAL_ACCEPTANCE.md](docs/architecture/FINAL_ACCEPTANCE.md) —— 最终验收清单、十问回答与未闭合项
- [docs/architecture/AUTOMATED_CHECKS.md](docs/architecture/AUTOMATED_CHECKS.md) —— G1–G11 自动检查命令与通过标准
- [docs/architecture/CLEANUP_RECORD.md](docs/architecture/CLEANUP_RECORD.md) —— 重复实现清理与历史循环拆解记录

### 数学

- [netlab/docs/MATH.md](netlab/docs/MATH.md) —— 数学总览与阅读路径
- [netlab/docs/math/ARCHITECTURE_MATH.md](netlab/docs/math/ARCHITECTURE_MATH.md) —— 网络形式化、节点/连接算子、SCC 与调度
- [netlab/docs/math/ELEMENT_MATH.md](netlab/docs/math/ELEMENT_MATH.md) —— 信号流方法与电路元件
- [netlab/docs/math/ANALYSIS_MATH.md](netlab/docs/math/ANALYSIS_MATH.md) —— 采样、指标、频谱、相图、传递函数与 M0–M4
- [netlab/docs/math/assets/math-pipeline.html](netlab/docs/math/assets/math-pipeline.html) —— 数学计算管线交互图

### 验证与发行

- [docs/validation/SCIENTIFIC_VALIDATION.md](docs/validation/SCIENTIFIC_VALIDATION.md) —— 五层科学验证与解析解/收敛阶/对拍
- [docs/validation/PERFORMANCE_BASELINE.md](docs/validation/PERFORMANCE_BASELINE.md) —— 核心路径性能基线
- [docs/validation/PLUGIN_COMPATIBILITY.md](docs/validation/PLUGIN_COMPATIBILITY.md) —— 插件 API 兼容性与真实安全边界
- [docs/BUILD_AND_PACKAGING.md](docs/BUILD_AND_PACKAGING.md) —— wheel、源码、Docker、桌面与离线发行
