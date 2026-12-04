# Netlab 插件包指南（R40）

> 最后更新：2026-12-03（补充 manifest 权限闸门、PluginContext.data_path 与 Runtime 快照持久化）

每个插件一个子目录：`extensions/plugins/<反向域名 id>/`，目录名必须与
`plugin.json` 的 `id` 完全一致。

```json
{
  "schema": "netlab-plugin/1",
  "id": "com.example.double",
  "name": "Double",
  "version": "1.0.0",
  "plugin_api": "1.0",
  "netlab": ">=3.0 <4.0",
  "entry": "plugin:register",
  "capabilities": ["compute"]
}
```

`plugin.py` 使用稳定门面 `netlab.plugin_api.v1`：

```python
from netlab.plugin_api.v1 import ComputeSpec, PluginContext, ParamSpec


def register(ctx: PluginContext) -> None:
    ctx.register_compute(ComputeSpec(
        kind="double",
        label="Double",
        group="示例",
        description="输入乘以 2",
        params=(ParamSpec("gain", "增益", type="float", default=2.0),),
        factory=lambda params: (lambda ctx: {}),
    ))
```

约定：

- 插件入口是受信任的进程内 Python 代码，不是安全沙箱；重计算/辅助代码可调用 `ctx.run_sandboxed(...)` 在独立进程执行（资源隔离，不是文件/网络强制隔离）；
- 只能依赖 `netlab.plugin_api.v1`，不得导入 `netlab.core.*`；
- 插件私有数据放 `params`/`data`/`state`，不要改 Node/Edge 核心字段；私有文件路径用 `ctx.data_path("文件名")` 解析，禁止绝对路径与 `..` 逃逸；
- 工程只锁 `id + version`；缺插件时工程降级打开，节点标为未解析。
- `capabilities` 取值限定 `compute/method/element/analysis/data_io/panel/template/engine/visual`；`ctx.register_*` 时由 `PluginFacade` 校验声明，未声明能力立即拒绝。

## Manifest 字段（plugin.json）

| 字段 | 必填 | 说明 |
| --- | --- | --- |
| `schema` | 是 | 固定 `netlab-plugin/1` |
| `id` | 是 | 反向域名格式，必须等于目录名 |
| `name` / `version` | 是 | 显示名与语义化版本（`MAJOR.MINOR[.PATCH][-pre][+build]`） |
| `plugin_api` | 是 | `1.0` 或 `2.0`（主版本必须匹配） |
| `netlab` | 是 | 宿主版本范围，如 `>=3.0 <4.0`；严格语法，不支持 `\|\|`、`~=`、通配符 |
| `entry` | 是 | `模块:函数`，加载时调用该函数并传入 `PluginContext` |
| `capabilities` | 是 | 非空数组，取值见上 |
| `dependencies` | 否 | `{"<plugin_id>": "<version range>"}`；缺失/冲突/循环会在依赖页报告 |
| `permissions` | 否 | 权限声明；加载前由 `PermissionPolicy` 校验，未登记或未授予权限直接拒绝加载；不是 OS 沙箱 |
| `configuration` / `config_schema` | 否 | JSON Schema 子集，插件中心自动生成配置表单并持久化到私有数据目录 |
| `author` / `description` | 否 | 展示信息 |

## Plugin API v2：原生生命周期（可选）

当插件需要自己的求解引擎并希望完全掌控编译与运行时，使用 `netlab.plugin_api.v2`：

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

- 在 manifest 中声明 `plugin_api: "2.0"`，并在 `EngineSpec.factory` 中提供模型工厂；注册期只做**无副作用静态校验**，不会调用 `factory(None)`，函数工厂在首次真实装配时用真实 Scene 校验 `compile/create_runtime`。
- v1 `EngineSpec`（`build/step/reset/probes/stats`）仍受支持；v2 是加性扩展，不破坏 v1。
- `PluginRuntime.snapshot()/restore()` 必须返回/接受可序列化 dict；禁止把活引擎对象放进快照。

## 加载与启用（插件中心）

1. 把插件目录放到 `NetlabHome/extensions/plugins/<id>/`（目录名与 `plugin.json` 的 `id` 一致）。
2. 打开 UI **插件 → 插件中心…**（或模块库工具栏「插件管理」）。
3. 点击「扫描」只读发现插件；「扫描并加载」会按依赖顺序加载可加载插件。
4. 在列表或详情页执行加载/卸载/启用/禁用/重载/删除；删除会移入 `.trash`，有依赖者时需确认级联。
5. 配置、日志、诊断分别在插件详情的对应标签页；所有操作走 `/api/plugins/center` 系列接口（见 [PLUGIN_CENTER.md](PLUGIN_CENTER.md)）。

> 旧 `/api/plugins*` 接口仍保留兼容；新插件与脚本应使用 `/api/plugins/center*`。

## 官方 PlotKit 插件（D125）

`extensions/plugins/netlab.plotkit/` 是随仓库分发的面板插件：`plugin.json`
声明 `capabilities=["panel"]`，`plugin.py` 注册 `PanelSpec(id="plotkit")`，
面板布局指向宿主挂载的 `/plotkit/` iframe。PlotKit 的 Python 包是**外部依赖**
（`plotkit>=0.3,<0.4`，由 `netlab/plotkit_bridge.py` 经公开 API 单向加载）；
插件包只负责发现/启停与面板声明，`plotkit_bridge.mount()` 只在插件未被停用时挂载子应用。
C-4 收口后**没有**插件内副本或 `netlab/_vendor/plotkit` 回退路径。
验证：`python -m pytest netlab/tests/test_plotkit_plugin.py -q`。

详细规范和验收矩阵见 [EXTENSIBILITY_ARCHITECTURE.md](EXTENSIBILITY_ARCHITECTURE.md)，
决策见 [adr/0002-plugin-extension-architecture.md](adr/0002-plugin-extension-architecture.md)。
