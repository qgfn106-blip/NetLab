# NetLab 规划现状核查（2026-12-05，架构收敛后重写）

> 范围：公共仓库 `qgfn106-blip/NetLab`。事实基线：`origin/main` = `e4272c703259272baa86d40be618704d8fec9880`（2026-12-05，PR #92 后），版本 `3.20.2`。
> 本文件只描述**当前可验证事实**；架构唯一事实源为 [docs/architecture/FINAL_ARCHITECTURE.md](../architecture/FINAL_ARCHITECTURE.md)。历史规划不得覆盖本文件。

## 1. 当前基线

| 项目 | 当前值 | 证据 |
| --- | --- | --- |
| 主分支 | `e4272c7`（2026-12-05） | `git rev-parse origin/main` |
| 版本 | `3.20.2` | `netlab/__init__.py` |
| 全量测试基线 | 1972 passed / 1 skipped（e4272c7）；收敛分支 1982 passed / 1 skipped（391.50s） | 2026-12-05 本地全量 pytest |
| 工程格式 | `netlab-project` version 8 | `netlab/core/model/project.py` |
| 运行态快照 | `netlab-runtime-snapshot-file/1` | `netlab/core/runtime/runtime.py` |
| 插件协议 | `netlab-plugin/1`；Plugin API v1 / v2 | `netlab/plugin_api/`、`netlab/plugins/manager.py` |
| 架构门禁 | A1/A2/A3/A6/A7 全通过；A2 Python total=0/new=0，历史 3 个基线环已清零 | `python tools/check_architecture.py` |
| FEM 冻结 | 受冻结路径相对 main 无 diff | `python tools/check_fem_freeze.py` |
| 健康检查 | Python 包/PlotKit/前端/HTTP/计算/插件/Runtime 全通过 | `python tools/healthcheck.py` |

## 2. 架构收敛阶段（Batch 0–8）

| 批次 | 状态 | 说明 |
| --- | --- | --- |
| Batch 0 事实基线 + 架构冻结 | 完成 | FINAL_ARCHITECTURE / FINAL_DEPENDENCY_RULES / ARCHITECTURE_MIGRATION_MAP 已建立 |
| Batch 1 发布工程与依赖收敛 | 完成 | wheel build hook、package-data、健康检查已加；`netlab-3.20.2-py3-none-any.whl` 在干净 venv 安装后 healthcheck `passed=true` |
| Batch 2 Domain/Model 收敛 | 核心完成 | Model/NodeDesc/EdgeDesc/records 已迁 `netlab/core/domain`；Project/Scene 兼容层保留 |
| Batch 3 CompiledModel/Compiler 统一 | 完成 | 唯一 ModelCompiler/CompiledModel；CompiledModel 不导入 Compute；Provider 化 circuit/signal/vector |
| Batch 4 Runtime/Compute 解耦 | 核心完成 | Runtime 使用 RuntimeState，不创建 Scene；多实例隔离、快照、恢复测试通过 |
| Batch 5 EquationCompiler/数值链路统一 | 部分完成 | Equation IR 已进入 compile 链并生成 signal-flow/circuit-mna 程序；数值执行仍由专业 Engine/Backend 承担，新旧对拍待补 |
| Batch 6 插件系统收敛 | 核心完成 | 管理器/宿主/注册表/权限/门面已迁 `netlab/plugins`；进程级资源沙箱不是文件/网络强制隔离 |
| Batch 7 Application/Interfaces/Frontend 收敛 | 部分完成 | Application Services/Commands/Queries/Ports、Infrastructure、Interfaces、bootstrap 已建立；HTTP 路由与 frontend 目录重组未完成 |
| Batch 8 最终清理 + 统一验收 | 完成（交付物） | 架构门禁/FEM 冻结/健康检查/全量测试/科学验证/性能/发行验收已落盘；正式冻结判定与遗留见 [FINAL_ACCEPTANCE](../architecture/FINAL_ACCEPTANCE.md) |

## 3. 当前未完成

| 项 | 状态 | 影响 / 下一步 |
| --- | --- | --- |
| **阶段 13 / P5**：科学验证、机械动力学、多物理场 | 未开工 | 需要单独立项与验收基线；不阻塞现有电路/信号流功能 |
| **R25**：完整电路级内部结构 | 未完成 | 当前以宏模型/等效电路为主 |
| **R19**：参考级图纸 | 暂停 | 用户已暂停；恢复前不排期 |
| **R43 / M2**：数学加速放量 | opt-in | 已有路径与评审，未默认开启 |
| **完整元件 Stamp 统一** | 结构治理项 | Laplacian 与 AC/Bode 已收敛；完整元件模型统一仍需单独设计 |
| **插件资源沙箱边界** | 能力有限 | 提供超时/内存/CPU/进程数/文件数限制；不是文件/网络强制隔离，入口插件仍受信任 |
| **PlotKit P1–P5 Origin 重构** | 待审批，独立仓库 | 不影响 NetLab 主线 |
| **HTTP 路由迁入 interfaces/http/routers** | 部分完成 | server_* 仍是实际路由实现，接口层仅建立索引/入口 |
| **frontend 按 app/api/features/shared 重组** | 未完成 | 当前仍为既有 app/ 模块布局，构建产物可运行 |

## 4. 最近完成

- PR #86：阶段 10–12 Core Model V2、方程编译器、Runtime 三层、Plugin API v2、插件中心与运行态持久化。
- PR #89–#92：分析工作台 rad/s、图表外观、D-5 影子报告、README 更新。
- 本轮架构收敛：ModelCompiler/CompiledModel、Equation IR 编译链、RuntimeState、插件管理器、Application/Infrastructure/Interfaces、架构门禁与 FEM 冻结检查。

## 5. 维护规则

1. 当前事实以本文件与 `docs/architecture/FINAL_ARCHITECTURE.md` 为准；A01–A18 逐项状态见 [LEGACY_AUDIT_20261205.md](LEGACY_AUDIT_20261205.md)，历史进度只作追溯。
2. 每次全量测试/覆盖率或主线合并后刷新基线，不手写过期数字。
3. 不得引用不存在的 `status.json`。
4. 插件沙箱对外表述统一为“进程级资源沙箱”，不得写成文件/网络隔离。
5. FEM 受冻结路径修改必须经专门评审并更新 `tools/check_fem_freeze.py` 的基线说明。
