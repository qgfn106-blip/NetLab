# Netlab 扩展架构（Plugin API v1/v2）

> 读者：插件作者、平台维护者、集成方。
> 本文描述当前 `NetlabHome` 仓库的实现边界；具体签名以代码为准。

## 1. 定位与信任边界

Netlab 的扩展体系分成三层：

1. **稳定门面**：`netlab/plugin_api/v1` 与 `netlab/plugin_api/v2`。插件只依赖这里导出的声明式对象和 `PluginContext`。
2. **运行时子系统**：`netlab/plugins/` 负责扫描、依赖排序、权限闸门、加载/卸载、注册表、门面与资源沙箱。
3. **管理与 HTTP 层**：`netlab/plugin_center/` 提供只读扫描、依赖/配置/诊断服务；`netlab/server_plugin_center/` 暴露 `/api/plugins/center`。

插件是**受信任的进程内 Python 代码**，不是安全沙箱。平台能做的是：

- 在加载前按 `plugin.json` 的 `permissions` 执行声明式权限闸门；它不拦截 `open()`、`socket()`、`subprocess` 等 OS 调用；
- 通过 `PluginFacade` 限制门面 API 的注册能力和可写参数；
- 需要隔离重计算或辅助代码时，用 `ctx.run_sandboxed(...)` 启动独立进程，限制 CPU/内存/进程/文件数；它仍不是文件系统或网络强制隔离。

## 2. 分层与模块

| 层 | 位置 | 职责 |
| --- | --- | --- |
| 稳定 API v1 | `netlab/plugin_api/v1/__init__.py` | 声明式 Spec、`PluginContext`、9 个 `register_*` 方法 |
| 稳定 API v2 | `netlab/plugin_api/v2/__init__.py` | 原生求解引擎生命周期与 5 个新增注册能力；加性扩展 |
| 插件运行时 | `netlab/plugins/manager.py` | `PluginManager`：扫描、依赖、加载、卸载、启停、持久化 `plugins_state.json` |
| 受控门面 | `netlab/plugins/plugin_facade.py` | `PluginFacade`：能力声明校验、注册暂存、只读模型、参数白名单 |
| 宿主入口 | `netlab/plugins/host.py` | `PluginHost`：扫描/卸载/重载/启停的唯一应用入口 |
| RPC 白名单 | `netlab/plugins/rpc.py` | `PluginRPC`：按名称注册与调用，未注册能力拒绝 |
| 权限 | `netlab/plugins/plugin_permissions.py` | `PermissionPolicy`、`PERMISSION_CATALOG`、`PermissionReport` |
| 资源沙箱 | `netlab/core/model/plugin_sandbox.py` | `run_python_sandboxed`、`SandboxLimits`、`sandbox_diagnostics` |
| 插件中心服务 | `netlab/plugin_center/` | 只读扫描、依赖解析、配置、权限展示、诊断、日志 |
| HTTP 路由 | `netlab/server_plugin_center/__init__.py` | `/api/plugins/center`，须先于旧 `/api/plugins` 挂载 |

`netlab/plugins/facade.py`、`sandbox.py`、`permissions.py`、`dependencies.py` 是兼容入口；新代码应直接使用上表对应实现模块或 `netlab.plugin_api.v1`。

## 3. 插件目录与数据目录

插件根目录按以下顺序解析（`netlab/plugins/manager.py`）：

```text
NETLAB_PLUGIN_DIR
  > NetlabHome/extensions/plugins        # 存在时优先
  > NetlabHome/netlab/_bundled/extensions/plugins  # 源码树没有 extensions 时
```

数据根目录按以下顺序解析：

```text
NETLAB_PLUGIN_DATA_DIR
  > NetlabHome/extensions/plugin_data    # NetlabHome/extensions 存在时
  > ~/.netlab/plugin_data
```

每个插件的数据目录是 `<data_root>/<plugin_id>/`。`PluginManager(root=..., data_root=...)` 可在测试或嵌入式场景显式覆盖。

内容摘要排除策略：`<data_root>/<plugin_id>/` 是插件运行期数据目录（日志、配置、数据库等），
不属于插件代码，不参与 `plugin_content_digest` 的内容摘要；运行期写入不会使既有授权失效。
`PluginManager` 每次调用 `PluginSecurityPolicy.evaluate(..., data_root=...)` 时显式传入该目录。
未传 `data_root` 时不做排除；插件仍应把运行期文件写在数据目录，不得写入安装目录。

扫描只查看插件根目录的直接子目录，跳过点目录；每个子目录必须有 `plugin.json`，且目录名必须等于 manifest 的 `id`。

## 4. Manifest：`netlab-plugin/1`

最小示例：

```json
{
  "schema": "netlab-plugin/1",
  "id": "com.example.double",
  "name": "Double",
  "version": "1.0.0",
  "plugin_api": "1.0",
  "netlab": ">=3.20 <4.0",
  "entry": "plugin:register",
  "author": "Example",
  "description": "输入乘以增益",
  "capabilities": ["compute"],
  "permissions": ["filesystem:plugin_data"],
  "dependencies": {}
}
```

| 字段 | 必填 | 说明 |
| --- | --- | --- |
| `schema` | 是 | 固定为 `netlab-plugin/1` |
| `id` | 是 | 反向域名标识，如 `com.example.double`；必须等于目录名 |
| `name` | 否 | 展示名；缺省使用 `id` |
| `version` | 是 | 语义化版本，如 `1.0.0` |
| `plugin_api` | 是 | `1.MINOR` 或 `2.MINOR`；主版本只能是 1 或 2 |
| `netlab` | 否 | 宿主版本范围；缺省视为兼容所有版本并产生警告，建议显式声明 |
| `entry` | 是 | `模块:函数`，加载时调用该函数并传入 `PluginContext` / `PluginContextV2` |
| `author` / `description` | 否 | 展示信息 |
| `capabilities` | 是 | 非空数组，取值必须来自 14 项能力目录 |
| `permissions` | 否 | 权限声明；加载前由 `PermissionPolicy` 校验 |
| `dependencies` | 否 | `{"<plugin_id>": "<semver range>"}` |
| `configuration` / `config_schema` | 否 | JSON Schema 子集，用于插件中心生成配置表单 |

校验要点：`plugin.json` 必须是对象且不超过 `200_000` 字节；`id` 必须匹配反向域名正则；`version` 必须是合法 semver；`plugin_api` 必须是 `1.x` 或 `2.x`；能力未知、依赖不是对象、`entry` 不含 `:` 都会使扫描器把插件标记为 `invalid`。扫描器还会检查目录名与 `id` 一致、依赖版本范围合法；权限声明由 `PermissionPolicy` 在加载前校验。

14 项能力为：`compute`、`method`、`element`、`analysis`、`data_io`、`panel`、`template`、`engine`、`visual`、`domain`、`component`、`port_type`、`equation_provider`、`solver`。其中 `compute`、`method`、`element`、`analysis`、`data_io`、`panel`、`visual`、`template`、`engine` 由 v1 注册；`domain`、`component`、`port_type`、`equation_provider`、`solver` 只在 v2 中提供。

## 5. 加载生命周期

`PluginRecord.status` 有五个状态：

| 状态 | 含义 |
| --- | --- |
| `discovered` | 扫描到且 manifest 基本有效，尚未加载 |
| `loaded` | 入口已执行，能力已安装到注册表 |
| `disabled` | 被持久化到 `plugins_state.json` 的禁用列表 |
| `error` | manifest 无效、加载异常或初始化失败 |
| `incompatible` | 宿主 `netlab` 版本不满足 manifest 的 `netlab` 范围 |

`stale` 是独立布尔字段，只表示“本次扫描已被更新记录取代”，不是状态值。

加载顺序：

1. `scan()` 建立/刷新记录，先做 manifest 校验与宿主版本兼容判断；
2. 依赖插件按 `dependencies` 拓扑排序；缺失、禁用、版本不满足、循环依赖都会阻止加载；
3. `PluginManager._load_record()` 在导入插件代码之前执行 `PermissionPolicy.validate(manifest.permissions)`；
4. 导入 `entry` 指向的模块，调用入口函数并传入 `PluginContext`（v1）或 `PluginContextV2`（v2）；
5. 入口通过 `ctx.register_*` 暂存注册；`PluginFacade` 校验能力已在 manifest 声明；
6. 全部注册成功后由 manager 原子提交；任一步异常都会回滚已安装能力、移除模块并置为 `error`。

`netlab.plotkit` 是硬前置插件（`REQUIRED_PLUGIN_IDS`）：不可禁用、不可卸载；旧状态文件中的禁用记录会被清理。卸载非必需插件默认移入插件根目录下的 `.trash`，有依赖者时需要 `cascade`。

## 6. Plugin API v1：稳定门面

插件入口只能依赖 `netlab.plugin_api.v1`，不要导入 `netlab.core.*`；这是插件兼容性的核心约束。

```python
from netlab.plugin_api.v1 import ComputeSpec, ParamSpec, PluginContext


def register(ctx: PluginContext) -> None:
    ctx.register_compute(ComputeSpec(
        kind="double",
        label="Double",
        group="示例",
        description="输入乘以增益",
        params=(ParamSpec("gain", "增益", type="float", default=2.0),),
        factory=lambda params: lambda values: {"out": values.get("in", 0.0) * params["gain"]},
    ))
```

`PluginContext(plugin_id, plugin_dir, data_dir, *, manifest=None, logger=None, sink=None, facade=None)` 提供：

- `plugin_id` / `plugin_dir` / `data_dir` / `manifest`；
- `data_path(relative)`：把相对路径解析到插件数据目录，拒绝绝对路径和 `..` 逃逸；
- `run_sandboxed(source, *, timeout_s=5.0, memory_mb=256, cpu_seconds=5, max_processes=1, max_open_files=64)`：在独立进程执行辅助源码，返回 `SandboxResult`；超时或超限会终止子进程；
- `register_*`：注册声明式 Spec，未在 manifest 声明的能力会被 `PluginFacade` 拒绝。

v1 的 9 个注册方法：

| 能力 | 方法 | Spec |
| --- | --- | --- |
| `compute` | `register_compute` | `ComputeSpec` |
| `method` | `register_method` | `MethodSpec` |
| `element` | `register_element` | `ElementSpec` |
| `analysis` | `register_analysis` | `AnalysisSpec` |
| `data_io` | `register_data_io` | `DataFormatSpec` |
| `panel` | `register_panel` | `PanelSpec` |
| `visual` | `register_visual` | `VisualSpec` |
| `template` | `register_template` | `TemplateSpec` |
| `engine` | `register_engine` | `EngineSpec` |

## 7. 求解引擎扩展

### 7.1 v1 引擎：`build / step / reset / probes / stats`

`EngineSpec` 的关键字段为 `mode`、`label`、`description`、`factory`、`node_kinds`、`edge_kinds`、`domain`、`version`、`supported_port_types`、`plugin_id`、`metadata`、`kind`。`EngineProtocol` 要求：

```python
class EngineProtocol:
    def build(self, scene, store) -> None: ...
    def step(self, dt) -> None: ...
    def reset(self) -> None: ...
    def probes(self) -> dict: ...
    def stats(self) -> dict: ...
```

插件可以注册自定义求解引擎模式，但不能替换内置的 `signal` / `circuit` / `vector`。v1 的 `BlockDef.mode` 只接受这三种内置模式，不提供插件块模式。

### 7.2 v2 原生生命周期

当 `EngineSpec.version` 的 semver 主版本 `>= 2` 时，引擎走 v2 原生生命周期；主版本 `< 2` 或为空时仍使用 v1 适配器。顺序是 `PluginModel.compile()` → `PluginCompiledModel` → `create_runtime()` → `PluginRuntime`：

```python
from netlab.plugin_api.v2 import PluginCompiledModel, PluginModel, PluginRuntime


class MyCompiled(PluginCompiledModel):
    mode = "my-mode"


class MyRuntime(PluginRuntime):
    def step(self, dt, *, deadline=None): ...
    def stats(self): return {}
    def reset(self): ...
    def zero_time(self): ...
    def probes(self): return {}
    def snapshot(self): return {}
    def restore(self, snapshot): ...
    def dispose(self): ...


class MyModel(PluginModel):
    def compile(self) -> MyCompiled: ...
    def create_runtime(self, compiled, *, initial_state=None, block_instances=None, solver_options=None) -> MyRuntime: ...
```

`PluginCompiledModel` 必须定义 `mode`，且其 identity 不能等于模型；`PluginRuntime` 必须暴露 `engine` 和 `scene`，其 identity 也不能等于模型/编译对象。`Scene.ensure_engine` 使用 `runtime.engine`。

v2 还新增 5 个注册方法：`register_domain`（`DomainSpec`）、`register_component`（`ComponentSpec`）、`register_port_type`（`PortTypeSpec`）、`register_equation_provider`（`EquationProviderSpec`）、`register_solver`（`SolverSpec`）。v2 是加性扩展，不改变内置 `signal` / `circuit` / `vector` 的编译和运行路径。

## 8. 权限、沙箱与门面

`PermissionPolicy` / `PERMISSION_CATALOG` 定义在 `netlab/plugins/plugin_permissions.py`。权限声明只是加载前置条件，不是 OS ACL：

| 权限 | 风险 | 默认授予 |
| --- | --- | --- |
| `filesystem:plugin_data` | low | 是 |
| `filesystem:read` | high | 否 |
| `filesystem:write` | high | 否 |
| `network:none` | none | 是 |
| `network:outbound` | high | 否 |
| `subprocess:none` | none | 是 |
| `subprocess:spawn` | high | 否 |
| `clipboard:read` | medium | 否 |
| `clipboard:write` | medium | 否 |
| `recorder` | medium | 是 |
| `analysis` | low | 是 |

未登记或未授予的权限会在导入插件代码前拒绝加载。`PluginFacade` 额外限制注册能力必须已在 manifest 声明；`PluginRPC` 只允许调用已注册的插件能力。

## 9. 插件中心

`PluginCenterService`（`netlab/plugin_center/service.py`）聚合 `PluginManager`、只读 `PluginScanner`、依赖解析、配置、权限展示和诊断/日志服务。

- `PluginScanner` 只读扫描，不导入、不执行插件代码，状态为 `ready` / `missing_manifest` / `invalid` / `duplicate` / `incompatible`；
- `PluginCenterService.scan(load=False)` 先用 `PluginManager` 扫描并加载（`load=True` 时），再用只读扫描器补充目录视图；扫描器状态为 `ready` 时按 manager 记录覆盖为运行态状态；
- `summary` 统计 `total`、`loaded`、`ready`（含 `discovered`）、`disabled`、`error`、`incompatible`、`invalid`（含 `missing_manifest`）、`duplicate`；
- HTTP 入口为 `netlab/server_plugin_center/__init__.py`，前缀 `/api/plugins/center`，必须先于旧 `/api/plugins` 挂载。

完整的操作、状态、配置、诊断和测试说明见 [PLUGIN_CENTER.md](PLUGIN_CENTER.md)。

## 10. 版本兼容

- 宿主版本由 `netlab.__version__` 提供（当前为 `3.20.2`）；插件用 `netlab` 字段声明 semver 范围；
- `plugin_api` 的主版本决定入口上下文：`1.x` 用 `PluginContext`，`2.x` 用 `PluginContextV2`；
- v1 插件只依赖 v1 门面；v2 插件只依赖 v2 门面，v2 会重新导出 v1 的类型但不会让 v1 插件获得 v2 注册能力；
- 引擎 v2 原生生命周期只在 `EngineSpec.version` 主版本 `>= 2` 时启用；否则使用 v1 适配器；
- 工程文件当前为 `PROJECT_VERSION = 8`，插件引用只锁 `id + version`；缺插件时工程降级打开、节点标记未解析，具体迁移规则见 [ARCHITECTURE_MIGRATION_MAP.md](../../docs/architecture/ARCHITECTURE_MIGRATION_MAP.md)。

## 11. 测试与验收

当前插件相关测试位于 `netlab/tests/`：

- `test_plugin_manager.py`、`test_plugin_facade.py`、`test_plugin_sandbox.py`：生命周期、门面、资源沙箱；
- `test_plugin_api_v2.py`、`test_plugin_block_mode_contract.py`：v2 原生生命周期与块模式约定；
- `test_plugin_center.py`（22 个测试）与 `test_plugin_center_api.py`：插件中心服务与 HTTP API；
- `test_plotkit_plugin.py`：官方 `netlab.plotkit` 插件。

从仓库根目录运行：

```bash
python -m pytest netlab/tests/test_plugin_manager.py netlab/tests/test_plugin_center.py -q
```

## 12. 相关文档

- [PLUGIN_GUIDE.md](PLUGIN_GUIDE.md)：插件作者指南与完整字段/注册表；
- [PLUGIN_CENTER.md](PLUGIN_CENTER.md)：插件中心操作、API 与测试；
- [CODE_GUIDE.md](CODE_GUIDE.md)：当前代码地图与插件模块的位置；
- [ARCHITECTURE.md](../../ARCHITECTURE.md)：总体架构与运行数据流。
