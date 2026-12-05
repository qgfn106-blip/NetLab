# NetLab 规划现状核查（2026-12-05）

> 范围：公共仓库 `qgfn106-blip/NetLab`。基线：`origin/main` = `51ac7c09ec8a9d684e50846d6c422a21bbcbf7ef`（PR #88），版本 `3.20.2`。
>
> 结论：**阶段 0–12 已完成，阶段 13（P5）未开工**。当前没有阻塞主线交付的已知缺陷；剩余项是规划内的后续能力、架构治理和已暂停需求。

## 1. 当前基线

| 项目 | 当前值 | 证据 |
| --- | --- | --- |
| 主分支 | `51ac7c0`（2026-12-05） | PR #88 合并提交 |
| 版本 | `3.20.2` | `netlab/__init__.py:13` |
| 全量测试 | 1969 passed / 1 skipped | 2026-12-05 本地全量 |
| Core 分支覆盖率 | 83.86% | 门禁 81% |
| CI 必需检查 | build / docker / desktop-l2 / e2e-l1 / test 全绿 | PR #87、PR #88 |
| 远端分支 | 仅 `main` | 旧任务分支已清理 |
| 工程格式 | `netlab-project` version 8 | `core/model/project.py` |
| 运行态快照 | `netlab-runtime-snapshot-file/1` | `core/model/runtime.py` |
| 插件协议 | `netlab-plugin/1`；Plugin API v1 / v2 | `plugin_api/`、`core/model/plugins.py` |

## 2. 阶段状态

| 阶段 | 状态 | 说明 |
| --- | --- | --- |
| 0–4 | 完成 | 事实基线、P1-A-lite、P-B、节点卡片自由字段、设计冻结 |
| 5 | **部分完成** | P1-R1 Laplacian stamp 已统一（`circuit/stamps.py:81`，`descriptor.py:592`）；P1-R2 AC/Bode 路径已收敛到 `circuit/ac_backend.py`。完整元件 Stamp 统一尚未关闭，`netlab/docs/CORE_ARCHITECTURE_V2.md:51` 仍描述 `elements.py` 与 `descriptor.py` 双轨，代码中未出现 `ElementAdmittance` 统一模型。 |
| 6–9 | 完成 | 阶段 9 前端三模块拆分由 PR #71 落地；当前 `frontend/app/` 已按编辑器、分析、工作台、图表等职责继续细分。 |
| 10–12 | 完成 | PR #86：Core Model V2、方程编译器、Runtime 三层、Plugin API v2、插件中心与运行态持久化。 |
| 13 / P5 | **未开工** | Scientific Validation → 机械动力学 → 多物理场；尚无实现提交。 |

## 3. 当前未完成

| 项 | 状态 | 影响 / 下一步 |
| --- | --- | --- |
| **阶段 13 / P5**：科学验证、机械动力学、多物理场 | 未开工 | 需要单独立项与验收基线；不阻塞现有电路/信号流功能。 |
| **R25**：完整电路级内部结构 | 未完成 | 当前以宏模型/等效电路为主；完整内部节点与器件级结构仍需设计。 |
| **R19**：参考级图纸 | 暂停 | 用户已暂停；恢复前不排期。 |
| **R43 / M2**：数学加速放量 | 评审完成，默认 off / opt-in | 已有 M2 路径与评审，但未默认开启；需要放量验证与回退方案。 |
| **阶段 5 完整元件 Stamp 统一** | 结构治理项 | 当前 Laplacian 与 AC/Bode 已收敛；完整元件模型统一仍需单独设计，避免双轨漂移。 |
| **插件资源沙箱边界** | 已交付，能力有限 | `PluginContext.run_sandboxed()` 提供超时、内存、CPU、进程数、文件数限制；**不是文件/网络强制隔离**，入口插件仍需显式信任。 |
| **PlotKit P1–P5 Origin 重构** | 待审批，独立仓库 | 不影响 NetLab 主线；P0 契约冻结已完成，P1–P5 涉及搬运/删接口/改宿主，需单独审批。 |

## 4. 最近完成

- PR #86：阶段 10–12 Core Model V2、方程编译器与插件 V2。
- PR #87：LM-07 exact 回路增益、PR #63 关闭与旧分支清理、插件进程级资源沙箱、Runtime 快照 API/UI。
- PR #88：README 最近更新表刷新。
- 依赖锁定：`opentelemetry-api>=1.44,<1.46`，避免 FastAPI 0.165 telemetry 在 OTel 1.46 下崩溃；前端 e2e 安装改为复用 `netlab/requirements.txt`。
- D-5 求解器影子报告：`reports/shadow/1168443afe246181648026ad3330d0d8825cc0175786fbc63a100dc9453848ef.json`。
- 插件沙箱跨平台测试补齐，模块覆盖率提升到 96%，通过 changed-line 80% 门禁。

## 5. 文档校正

- `README.md`：更新日期、能力表、目录结构、插件 v1/v2、插件中心、资源沙箱、运行态快照。
- `ARCHITECTURE.md`：更新日期、目录树、接口层与内核层边界、前端模块化、工程格式 version 8、运行态快照与插件中心/沙箱边界。
- 内部规划文档：同步当前基线、阶段状态、未完成清单与测试基线；历史快照保留在进度台账，不再作为当前事实源。

## 6. 维护规则

1. 当前事实以本文件与 `status.json` 为准；历史进度只作追溯。
2. 每次全量测试/覆盖率或主线合并后刷新基线，不手写过期数字。
3. 阶段 13 启动前先补 `SCIENTIFIC_VALIDATION.md` 的验收基线，再拆实现票。
4. 插件沙箱对外表述统一为“进程级资源沙箱”，不得写成文件/网络隔离。
