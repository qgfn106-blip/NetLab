# Netlab 插件中心（Plugin Center）

> 插件中心是插件生命周期的管理与诊断界面；其中不执行插件代码的“预检”由只读扫描器完成。

## 1. 目标与边界

插件中心负责：

- 发现插件目录并只读校验 `plugin.json`；
- 按依赖关系加载、卸载、启用、禁用、重载和删除插件；
- 展示权限声明、配置表单、诊断信息和插件日志；
- 通过 `/api/plugins/center` 提供稳定的 HTTP 接口。

它不负责：

- 替代 Python 进程级安全边界；插件仍是受信任的进程内代码；
- 替代 `PluginFacade` 的能力声明校验；
- 自动修改插件源码或安装目录。

## 2. 入口

- UI：**插件 → 插件中心…**（模块库工具栏也有「插件管理」入口）。前端源码位于 `frontend/app/plugin_center.ts`。
- HTTP：`netlab/server_plugin_center/__init__.py`，前缀 `/api/plugins/center`。路由必须先于旧 `/api/plugins` 挂载，否则 `/api/plugins/{plugin_id}` 会吞掉 `/api/plugins/center`。
- 旧 `/api/plugins*` 接口仍保留兼容；新脚本和插件应使用 `/api/plugins/center*`。

## 3. 目录与数据

插件根目录：

```text
NETLAB_PLUGIN_DIR
  > NetlabHome/extensions/plugins
  > NetlabHome/netlab/_bundled/extensions/plugins
```

数据根目录：

```text
NETLAB_PLUGIN_DATA_DIR
  > NetlabHome/extensions/plugin_data
  > ~/.netlab/plugin_data
```

每个插件的数据目录为 `<data_root>/<plugin_id>/`；配置文件为 `<data_root>/<plugin_id>/config.json`，属于插件数据，不属于安装目录。`PluginManager` 的禁用状态持久化在插件根目录的 `plugins_state.json`。

## 4. 状态模型

运行态记录 `PluginRecord.status` 只有五个值：

| 状态 | 含义 |
| --- | --- |
| `discovered` | 已发现且 manifest 基本有效，尚未加载 |
| `loaded` | 入口已执行，能力已安装 |
| `disabled` | 已禁用并写入 `plugins_state.json` |
| `error` | manifest 校验失败、加载异常或初始化回滚 |
| `incompatible` | 当前宿主 `netlab` 版本不满足 manifest 的 `netlab` 范围 |

> `stale` 是独立的布尔字段，只表示记录已被下一次扫描的新记录取代；它不是 `status` 的取值，也不能当作第六种状态。

只读扫描器 `PluginScanner` 另有自己的发现状态：`ready`、`missing_manifest`、`invalid`、`duplicate`、`incompatible`。`PluginCenterService.scan()` 只在扫描器状态为 `ready` 时用 `PluginManager` 的记录状态覆盖展示状态；其余扫描器状态原样保留。因此列表中的 `status` 既可能是运行态五态，也可能是 `invalid`、`missing_manifest`、`duplicate` 等扫描器状态。

`PluginCenterService.scan()` 返回的 `summary` 统计：`total`、`loaded`、`ready`（含 `discovered`）、`disabled`、`error`、`incompatible`、`invalid`（含 `missing_manifest`）、`duplicate`。

## 5. 后端模块

| 模块 | 职责 |
| --- | --- |
| `netlab/plugins/manager.py:259` `PluginManager` | 扫描、依赖拓扑、权限闸门、加载/卸载、启停、状态持久化 |
| `netlab/plugins/plugin_permissions.py:72` `PermissionPolicy`（权限目录见同文件 `:13-53`） | 权限目录与加载前声明校验；不是 OS 沙箱 |
| `netlab/plugins/plugin_facade.py` `PluginFacade` | 能力声明检查、注册暂存、只读模型、参数白名单 |
| `netlab/plugin_center/scanner.py` `PluginScanner` | 只读扫描；不导入、不执行插件代码 |
| `netlab/plugin_center/service.py` `PluginCenterService` | 聚合 manager、scanner、依赖、配置、权限、诊断 |
| `netlab/plugin_center/dependencies.py` `DependencyResolver` | 缺失依赖、版本范围、重复 id、循环检测、拓扑排序 |
| `netlab/plugin_center/configuration.py` `ConfigurationManager` | 读取配置 schema、校验并保存 `config.json` |
| `netlab/plugin_center/diagnostics.py` `DiagnosticService` / `PluginLogStore` | 运行环境检查与 `netlab.plugin` 日志缓冲 |
| `netlab/server_plugin_center/__init__.py` | FastAPI 路由 `/api/plugins/center` |

## 6. 扫描、加载与依赖

- **扫描**：`PluginCenterService.scan(load=False)` 先调用 `PluginManager.scan(load=False)` 建立/刷新记录，再调用 `PluginScanner.scan()` 获取目录视图；`load=True` 时按依赖拓扑加载可加载插件。扫描阶段不会导入插件模块。
- **加载**：`PluginCenterService.load(plugin_id)` 对已加载插件直接返回摘要；对 `disabled` 插件先重新启用；对 `incompatible` / `error` 抛 `ValidationError`；其余情况递归加载依赖，检测循环，缺少依赖或依赖版本不满足时拒绝。
- **卸载**：`unload` 撤销注册并移除模块；**删除**通过 `DELETE /{plugin_id}` 执行，默认拒绝有依赖者的删除，`cascade=true` 才级联，目录移入插件根目录的 `.trash`。
- **启停**：`enable` / `disable` 修改持久化禁用集合；`netlab.plotkit` 是必需插件，不能禁用或卸载。
- **重载**：`reload` 先卸载再加载，保留插件数据目录和配置。

依赖声明格式为 `{"<plugin_id>": "<semver range>"}`；解析器会报告缺失、禁用、版本不满足、重复 id 和循环依赖。

## 7. HTTP API

所有接口以 `/api/plugins/center` 为前缀：

| 方法与路径 | 用途 |
| --- | --- |
| `GET /api/plugins/center` | 总览与统计 |
| `POST /api/plugins/center/scan` | 扫描；请求体 `{"load": false}` 时只读发现，`true` 时扫描并加载 |
| `GET /api/plugins/center/diagnostics` | 全局诊断 |
| `GET /api/plugins/center/logs?plugin_id=&limit=200` | 日志；`limit` 默认 200，范围 1–1000 |
| `GET /api/plugins/center/{plugin_id}` | 插件详情 |
| `POST /api/plugins/center/{plugin_id}/load` | 加载 |
| `POST /api/plugins/center/{plugin_id}/unload` | 卸载 |
| `POST /api/plugins/center/{plugin_id}/enable` | 请求体 `{"enabled": true/false}` |
| `POST /api/plugins/center/{plugin_id}/reload` | 重载 |
| `DELETE /api/plugins/center/{plugin_id}?cascade=false` | 删除；有依赖者需 `cascade=true` |
| `GET /api/plugins/center/{plugin_id}/config` | 读取配置 schema 与当前值 |
| `PUT /api/plugins/center/{plugin_id}/config` | 请求体 `{"values": {...}}`，校验后保存 |
| `GET /api/plugins/center/{plugin_id}/diagnostics` | 单插件诊断 |

## 8. 详情视图与诊断

插件详情聚合展示：manifest 基本信息、运行状态与 `stale`、已注册能力、依赖与反向依赖、权限声明、配置表单、诊断结果和日志。日志来自 `logging.getLogger("netlab.plugin")` 的记录，`PluginLogStore` 默认保留 500 条；详细日志同时便于定位入口执行失败和初始化回滚。

## 9. 配置、权限与安全

- 配置 schema 从原始 manifest 的 `configuration` 或 `config_schema` 读取，支持 JSON Schema 子集：`object/properties/required/default/type/enum/minimum/maximum/minLength/maxLength/pattern/items/additionalProperties`；保存前校验，写入 `<data_root>/<plugin_id>/config.json`。
- `PermissionPolicy` 在插件代码导入前校验 `manifest.permissions`；未登记或未授予权限拒绝加载。权限目录覆盖 `filesystem:plugin_data/read/write`、`network:none/outbound`、`subprocess:none/spawn`、`clipboard:read/write`、`recorder`、`analysis`。
- 权限闸门不拦截 `open()`、`socket()`、`subprocess`；需要资源隔离时使用插件上下文的 `run_sandboxed`，它限制 CPU/内存/进程/打开文件数，但不是文件系统或网络 ACL。

## 10. 测试

`netlab/tests/test_plugin_center.py` 当前包含 **22 个测试**，覆盖空目录扫描、多个插件、缺失/非法 manifest、重复 id、API 与 netlab 版本不兼容、依赖缺失/冲突/循环、加载回滚、启停/卸载、级联删除、权限闸门和配置等。HTTP 路由测试位于 `netlab/tests/test_plugin_center_api.py`。

从仓库根目录运行：

```bash
python -m pytest netlab/tests/test_plugin_center.py netlab/tests/test_plugin_center_api.py -q
```

## 11. 相关文档

- [EXTENSIBILITY_ARCHITECTURE.md](EXTENSIBILITY_ARCHITECTURE.md)：扩展分层、manifest 与加载生命周期；
- [PLUGIN_GUIDE.md](PLUGIN_GUIDE.md)：插件作者指南与注册 API；
- [CODE_GUIDE.md](CODE_GUIDE.md)：插件模块与调用链的代码位置。
