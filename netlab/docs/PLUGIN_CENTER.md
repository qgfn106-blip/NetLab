# Netlab 插件中心（Plugin Center）

> 最后更新：2026-12-03
> 状态：已实现（后端 `netlab.plugin_center` + `netlab.server_plugin_center`，前端 `frontend/app/plugin_center.ts`）
> 适用范围：桌面端与浏览器端的插件管理界面、HTTP API、扫描/校验/依赖/生命周期/配置/诊断实现说明。

插件中心是 Netlab 的正式应用功能，不是演示页。它替代旧版仅列出插件的简易弹窗，同时保留旧的 `/api/plugins` 接口供兼容调用。

## 1. 目标与边界

- 在一个界面内完成插件的**扫描、识别、加载、卸载、启用、禁用、重载、配置、依赖检查、权限展示、运行状态、日志与诊断**。
- 扫描阶段**只读**插件目录与 `plugin.json`，绝不 import 插件代码；只有执行“加载”/“扫描并加载”时才导入插件。
- 插件入口是**受信任的进程内 Python 代码**；能力声明由 `PluginFacade` 在 `PluginContext.register_*` 时强制校验，权限页展示声明与风险；manifest 权限在加载前由 `PermissionPolicy` 闸门校验。入口插件不做强制隔离；辅助重计算可调用 `ctx.run_sandboxed()` 走独立进程资源沙箱（见 §8）。
- 不提供在线市场、自动下载或自动 `pip install`。

## 2. 入口

- 顶部菜单：**插件 → 插件中心…**
- 模块库（Blocks）面板工具栏：**插件管理**
- 旧入口 `openPluginManager()` 保留为兼容包装，内部直接打开插件中心。

## 3. 目录与数据

| 用途 | 路径 |
| --- | --- |
| 插件包根目录 | `<仓库>/extensions/plugins/<plugin_id>/`（每个插件一个目录，目录名必须等于 manifest 的 `id`） |
| 插件私有数据 | `<仓库>/extensions/plugin_data/<plugin_id>/` |
| 插件配置 | `<仓库>/extensions/plugin_data/<plugin_id>/config.json` |
| 插件状态锁文件 | `<仓库>/extensions/plugin_data/plugins_state.json` |
| 删除插件时的暂存区 | `<插件根>/.trash/<目录名>-<时间戳>/` |

扫描会跳过隐藏目录、符号链接与没有 `plugin.json` 的目录，并把后者作为 `missing_manifest` 记录返回（便于用户发现损坏的插件包）。

## 4. 状态模型

扫描状态（`PluginScanner`）：

| 状态 | 含义 |
| --- | --- |
| `ready` | manifest 合法，可以加载 |
| `missing_manifest` | 目录存在但没有 `plugin.json` |
| `invalid` | manifest 缺失字段、JSON 损坏、目录名与 id 不一致、版本范围非法等 |
| `duplicate` | 多个目录声明同一个 `id` |
| `incompatible` | `plugin_api` 主版本或 `netlab` 版本范围与本机不兼容 |

运行状态（插件记录）：`discovered`（已发现未加载）、`loaded`、`disabled`、`error`、`incompatible`、`stale`（记录与目录内容不一致）。

## 5. 后端模块

```
netlab/plugin_center/
  scanner.py        # 只读扫描、manifest 校验、重复 id 检测
  manifest.py       # 在 PluginManifest.from_payload 之上的插件中心级校验
  dependencies.py   # 依赖图、拓扑顺序、缺失/版本冲突/循环检测
  configuration.py  # JSON Schema 子集校验与 config.json 持久化
  permissions.py    # 权限目录适配器（核心 PermissionPolicy 在 core/model/plugin_permissions.py）
  diagnostics.py    # 环境检查、插件检查、日志环形缓冲
  service.py        # PluginCenterService：聚合以上组件与 PluginManager
netlab/server_plugin_center/
  __init__.py       # /api/plugins/center HTTP 路由
```

`PluginManager`（`netlab/core/model/plugins.py`）仍是唯一负责实际导入/注册/卸载插件的组件；插件中心服务在其上提供只读扫描、依赖解析和展示层聚合。

## 6. HTTP API

所有请求沿用`extra="forbid"`与统一错误体。静态路径均声明在 `/{plugin_id}` 之前，避免被详情路由吞掉。

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| GET | `/api/plugins/center` | 总览：根目录、主机版本、统计、依赖问题、环境 |
| POST | `/api/plugins/center/scan` | 扫描；请求体 `{"load": false}`，`load=true` 时按依赖顺序加载可加载插件 |
| GET | `/api/plugins/center/diagnostics` | 全量诊断报告 |
| GET | `/api/plugins/center/logs?plugin_id=&limit=200` | 插件日志（按时间过滤/截断） |
| GET | `/api/plugins/center/{plugin_id}` | 插件详情（九个区，见 §7） |
| POST | `/api/plugins/center/{plugin_id}/load` | 加载插件（递归加载依赖） |
| POST | `/api/plugins/center/{plugin_id}/unload` | 卸载插件（保留发现记录） |
| POST | `/api/plugins/center/{plugin_id}/enable` | 启用/禁用，请求体 `{"enabled": true\|false}` |
| POST | `/api/plugins/center/{plugin_id}/reload` | 重载插件 |
| DELETE | `/api/plugins/center/{plugin_id}?cascade=false` | 删除插件目录（移入 `.trash`）；有依赖者时须 `cascade=true` |
| GET | `/api/plugins/center/{plugin_id}/config` | 读取配置（schema、值、默认值、错误、路径） |
| PUT | `/api/plugins/center/{plugin_id}/config` | 保存配置，请求体 `{"values": {...}}` |
| GET | `/api/plugins/center/{plugin_id}/diagnostics` | 单插件诊断 |

## 7. 详情九个区

前端详情页与后端 `detail()` 返回一一对应：

1. **概览**：id、名称、版本、状态、作者、能力、路径、加载时间。
2. **Manifest**：原始 manifest 与警告。
3. **依赖**：声明、解析结果、依赖者、问题（缺失/版本冲突/循环）。
4. **权限**：声明项、风险等级、是否授予、说明。
5. **配置**：JSON Schema 表单、默认值、当前值、校验错误。
6. **运行状态**：注册项、加载时间、stale、必需插件标记。
7. **日志**：来自 `netlab.plugin` logger 的最近日志，按插件过滤。
8. **诊断**：环境、进程级资源沙箱后端、条目检查、锁文件、错误记录。
9. **文件**：插件目录下的文件清单（最多 500 条，跳过 `__pycache__` 与 `.pyc`）。

## 8. 配置、权限与安全

- 配置 schema 支持 JSON Schema 子集：`object/array/string/number/integer/boolean/null`，`properties/required/default/enum/min/max/minLength/maxLength/pattern/items/additionalProperties`。
- 配置保存在插件私有数据目录，不写入插件包；非法配置只报告错误，不覆盖原文件。
- 权限目录当前包含 `filesystem:plugin_data`、`filesystem:read/write`、`network:none/outbound`、`subprocess:none/spawn`、`clipboard:read/write`、`recorder`、`analysis`。加载前 `PermissionPolicy.validate()` 会拒绝未登记或未授予的权限，插件记录进入 `error`（PlotKit 使用已授予的 `recorder/analysis`）。
- 权限闸门只覆盖 manifest 声明，不是文件/网络强制访问控制：入口插件代码直接 `open`/`socket`/`subprocess` 仍可绕过。插件可选的重计算代码应走 `plugin_sandbox` 独立进程资源沙箱（Windows Job Object / POSIX rlimit）；完整文件/网络隔离仍需宿主/容器层。
- Runtime 快照支持 `runtime-snapshot/1.0` 的原子 JSON 文件保存/加载（`netlab-runtime-snapshot-file/1` 外壳，恢复时校验模型/编译/场景指纹）；桌面“仿真”菜单可导出/载入，HTTP 为 `GET /api/runtime/snapshot` 与 `POST /api/runtime/snapshot/restore`；不写工程文件。

## 9. 依赖解析

`DependencyResolver.resolve()` 返回：

- `order`：按依赖先后的加载顺序；
- `issues`：`missing_dependency`、`version_conflict`、`cycle`、`duplicate_id`、`required_plugin_missing`；
- `dependencies` / `dependents`：双向邻接；
- `cycles`：检测到的环。

依赖版本使用 `netlab/core/semver.py` 的严格语义化版本与范围解析（拒绝 `||`、`~=`、通配符等未支持语法）。

## 10. 扫描不执行代码

`PluginScanner.scan()` 只读取 `plugin.json`，不导入插件模块、不调用插件入口。因此：

- 空目录返回 `plugin_root_missing` 警告而不会崩溃；
- manifest 损坏只产生 `invalid` 记录，不影响其它插件；
- 只有用户触发加载后才会执行插件代码。

## 11. 测试

- `netlab/tests/test_plugin_center.py`：25 个用例，覆盖任务书 15.2 的 25 个插件管理场景。
- `netlab/tests/test_plugin_manager.py`：旧插件管理器回归。
- `netlab/tests/test_semver.py`：严格版本与范围。
- 前端：`frontend/tests/app_endpoints.test.mjs` 与 endpoint 快照保证新端点被类型检查覆盖。

## 12. 与旧接口的关系

旧的 `GET/POST /api/plugins*` 接口保留，用于兼容脚本与旧调用方；插件中心界面全部使用 `/api/plugins/center`。新功能应优先使用后者。
