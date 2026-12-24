# Netlab 插件包开发指南

> 面向插件作者。插件是受信任的进程内 Python 代码，不是安全沙箱；权限声明和 `run_sandboxed` 只提供受控边界与资源隔离。
> 文中的相对路径均以 `NetlabHome` 仓库根目录为基准。

## 1. 目录结构

每个插件一个子目录：

```text
extensions/plugins/<反向域名 id>/
├── plugin.json
└── plugin.py
```

目录名必须与 `plugin.json` 的 `id` 完全一致。默认插件根目录为 `extensions/plugins/`；源码树没有 `extensions/` 时才回退到 `netlab/_bundled/extensions/plugins/`。设置 `NETLAB_PLUGIN_DIR` 可以覆盖插件根目录，设置 `NETLAB_PLUGIN_DATA_DIR` 可以覆盖插件数据根目录。

插件私有文件放在 `<data_root>/<plugin_id>/`，不要在安装目录写运行期数据；用 `ctx.data_path("文件名")` 取得安全路径。数据目录不参与插件内容摘要，运行期写日志、配置、数据库不会使插件授权失效。

## 2. 最小插件

`plugin.json`：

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

`plugin.py`：

```python
from netlab.plugin_api.v1 import ComputeSpec, ParamSpec, PluginContext


def register(ctx: PluginContext) -> None:
    def build(params):
        gain = float(params.get("gain", 2.0))

        def compute(values):
            return {"out": float(values.get("in", 0.0)) * gain}

        return compute

    ctx.register_compute(ComputeSpec(
        kind="double",
        label="Double",
        group="示例",
        description="输入乘以增益",
        params=(ParamSpec("gain", "增益", type="float", default=2.0),),
        factory=build,
    ))
```

`entry` 的格式是 `模块:函数`。加载时平台导入模块并调用该函数，传入 `PluginContext`（v1）或 `PluginContextV2`（v2）。

## 3. `plugin.json` 全字段

| 字段 | 必填 | 说明 |
| --- | --- | --- |
| `schema` | 是 | 固定为 `netlab-plugin/1` |
| `id` | 是 | 反向域名风格（如 `com.example.double`），必须匹配目录名 |
| `name` | 否 | 展示名；缺省为 `id` |
| `version` | 是 | 语义化版本 `MAJOR.MINOR[.PATCH][-pre][+build]` |
| `plugin_api` | 是 | `1.MINOR` 或 `2.MINOR`；主版本决定使用的门面 |
| `netlab` | 否 | 宿主版本范围（semver range）；缺省视为兼容所有版本并产生警告 |
| `entry` | 是 | `模块:函数` |
| `author` / `description` | 否 | 展示信息 |
| `capabilities` | 是 | 非空数组，只能取本文第 4 节的 14 项能力 |
| `permissions` | 否 | 权限声明；加载前由 `PermissionPolicy` 校验，未登记/未授予会拒绝加载 |
| `dependencies` | 否 | `{"<plugin_id>": "<semver range>"}`；加载时按依赖拓扑排序 |
| `configuration` / `config_schema` | 否 | JSON Schema 子集，插件中心据此生成配置表单；配置保存到插件数据目录 |

`plugin.json` 最大 200 KB。`id`、`version`、`plugin_api`、`entry`、`capabilities` 必须通过格式校验；缺失 manifest 会显示为 `missing_manifest`，格式错误会显示为 `invalid`，这两类插件不会被加载；加载期异常才会由 `PluginManager` 记录为 `error`。

## 4. 能力与注册 API

14 项能力按 API 版本分布如下：

| 能力 | 注册方法 | Spec | API |
| --- | --- | --- | --- |
| `compute` | `ctx.register_compute` | `ComputeSpec` | v1 |
| `method` | `ctx.register_method` | `MethodSpec` | v1 |
| `element` | `ctx.register_element` | `ElementSpec` | v1 |
| `analysis` | `ctx.register_analysis` | `AnalysisSpec` | v1 |
| `data_io` | `ctx.register_data_io` | `DataFormatSpec` | v1 |
| `panel` | `ctx.register_panel` | `PanelSpec` | v1 |
| `template` | `ctx.register_template` | `TemplateSpec` | v1 |
| `engine` | `ctx.register_engine` | `EngineSpec` | v1 |
| `visual` | `ctx.register_visual` | `VisualSpec` | v1 |
| `domain` | `ctx.register_domain` | `DomainSpec` | v2 |
| `component` | `ctx.register_component` | `ComponentSpec` | v2 |
| `port_type` | `ctx.register_port_type` | `PortTypeSpec` | v2 |
| `equation_provider` | `ctx.register_equation_provider` | `EquationProviderSpec` | v2 |
| `solver` | `ctx.register_solver` | `SolverSpec` | v2 |

`PluginFacade` 会检查能力是否已在 manifest 声明；未声明就调用 `register_*` 会立即得到 `PluginFacadeError`。注册先进入暂存区，只有入口函数完整执行成功后，`PluginManager` 才原子提交能力。

## 5. v1 与 v2 的导入规则

- v1 插件：`from netlab.plugin_api.v1 import ...`，只使用 v1 的 9 个注册方法；不要导入 `netlab.core.*`。
- v2 插件：`from netlab.plugin_api.v2 import ...`，使用 v2 的原生生命周期和 5 个新增注册方法。v2 会重新导出 v1 类型，但 v1 插件不能调用 v2 的注册方法。
- 无论 v1/v2，插件都应把平台提供的能力当作受控门面，不要依赖内部模块的实现细节。

### v2 原生求解引擎

当插件注册的 `EngineSpec.version` 主版本 `>= 2` 时，平台使用 v2 生命周期：`PluginModel.compile()` → `PluginCompiledModel` → `create_runtime()` → `PluginRuntime`。示例骨架：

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

`PluginCompiledModel` 需要定义 `mode`；`PluginRuntime` 必须提供 `engine` 和 `scene`。`snapshot()` / `restore()` 使用可序列化 dict，不要放活引擎对象。

## 6. 私有数据、权限与资源隔离

`PluginContext` 的关键成员：

- `plugin_id`、`plugin_dir`、`data_dir`、`manifest`；
- `data_path(relative)`：只接受相对路径，拒绝绝对路径与 `..` 逃逸；
- `run_sandboxed(source, *, timeout_s=5.0, memory_mb=256, cpu_seconds=5, max_processes=1, max_open_files=64)`：在独立进程执行辅助源码，返回 `SandboxResult`；超时或超出限制会终止子进程；
- `register_*`：所有注册必须通过门面，能力必须已在 manifest 声明。

权限声明写在 `plugin.json.permissions`。默认授予的低风险权限包括 `filesystem:plugin_data`、`network:none`、`subprocess:none`、`recorder`、`analysis`；`filesystem:read`、`filesystem:write`、`network:outbound`、`subprocess:spawn`、`clipboard:read`、`clipboard:write` 默认不授予。权限闸门不是 OS 沙箱；需要隔离计算时用 `run_sandboxed`。

## 7. 本地加载与调试

1. 将插件目录放到 `extensions/plugins/<id>/`，确认目录名和 `plugin.json` 的 `id` 一致。
2. 从仓库根目录启动桌面应用：

```bash
cd NetlabHome
python -m netlab.desktop
```

3. 打开 **插件 → 插件中心…**，先点「扫描」确认能发现插件，再点「扫描并加载」。列表和详情页可执行加载/卸载/启用/禁用/重载/删除。
4. 出现 `error` 时查看插件的诊断与日志标签页；入口日志使用 `netlab.plugin.<plugin_id>` logger。

常用检查：

```bash
python -m pytest netlab/tests/test_plugin_manager.py netlab/tests/test_plugin_facade.py -q
python -m pytest netlab/tests/test_plugin_center.py -q
```

如果扫描不到插件，依次检查：插件根目录是否被 `NETLAB_PLUGIN_DIR` 覆盖、`plugin.json` 是否小于 200 KB、`schema` 是否为 `netlab-plugin/1`、`id` 是否与目录名一致、宿主 `netlab` 版本是否满足 `netlab` 范围。

## 8. 官方 PlotKit 插件

`extensions/plugins/netlab.plotkit/` 是随仓库分发的面板插件：`plugin.json` 声明 `capabilities=["panel"]`，`plugin.py` 注册 `PanelSpec(id="plotkit")`，面板布局指向宿主挂载的 `/plotkit/`。它是硬前置插件 `netlab.plotkit`，不能被禁用或卸载。

## 9. 相关文档

- [EXTENSIBILITY_ARCHITECTURE.md](EXTENSIBILITY_ARCHITECTURE.md)：完整分层、manifest 校验、加载生命周期与 v2 协议；
- [PLUGIN_CENTER.md](PLUGIN_CENTER.md)：插件中心状态、HTTP API、配置与诊断；
- [CODE_GUIDE.md](CODE_GUIDE.md)：插件模块与调用链的代码位置。
