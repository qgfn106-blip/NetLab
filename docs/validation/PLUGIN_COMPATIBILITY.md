# 插件兼容性报告

> 最后更新：2026-12-05
>
> 对应目标：旧 Plugin API v1/v2 保留兼容 + 迁移淘汰策略；插件统一生命周期、
> 依赖解析、权限声明、事务回滚与真实执行边界审计。

## 1. 结论

- **API v1 / v2 均保留**：`netlab.plugin_api.v1`、`netlab.plugin_api.v2` 包仍然存在，
  `v1` 的 `EngineSpec`/`step(dt)` 旧接口继续可用；`v2` 原生生命周期
  （`PluginModel.compile/create_runtime`、`PluginCompiledModel`、`PluginRuntime`）通过适配器接入。
- **统一生命周期已落位**：扫描 → Manifest 校验 → 依赖解析 → 加载/启用 → 运行 →
  禁用/卸载 → 重载；失败路径保留事务回滚。实现位于 `netlab/plugins/manager.py`
  （从 `core/model/plugins.py` 迁出），旧路径为兼容 re-export。
- **注册表与宿主边界**：`PluginRegistry`（summaries / capability_catalog / detail /
  required_issues）、`PluginHost`（scan/unload/reload/enable/disable/shutdown）、
  `PluginRPC`（白名单分发）、`PluginFacade` 与 `PermissionPolicy` 均从稳定入口导出。
- **真实安全边界**：插件仍是**受信任的进程内 Python 代码，不是安全沙箱**。
  资源沙箱 `PluginContext.run_sandboxed()` 只限制超时/内存/CPU/进程数/文件数；
  不提供文件系统或网络的强制隔离。未执行真实隔离测试前不得宣称"强制隔离"。
  进程外隔离 / OS 级文件网络权限仍属于 A10 未完成项（见最终验收报告）。
- **core Runtime 与 PluginRuntime 边界**：核心 `netlab/core/runtime/runtime.py` 只消费内建 CompiledModel，其 `Runtime.scene` 是纯数据 `RuntimeState`；Plugin API v2 的 `PluginRuntime` 由插件实现并持有自己的 Scene，经 `engine_registry._PluginRuntime` 适配，不经过 core Runtime。旧插件仍应使用 v1/v2 的 PluginRuntime 接口，不得把 core Runtime 的内部 state 当 Scene 使用。

## 2. 兼容测试证据

2026-12-05 运行全部插件相关测试：

```bash
python -m pytest netlab/tests/test_b201_plugin_root.py \
  netlab/tests/test_b203_plugin_load_rollback_scan.py \
  netlab/tests/test_p1_1_plugin_mode_loading.py \
  netlab/tests/test_plotkit_plugin.py \
  netlab/tests/test_plugin_api_v2.py \
  netlab/tests/test_plugin_block_mode_contract.py \
  netlab/tests/test_plugin_center.py \
  netlab/tests/test_plugin_center_api.py \
  netlab/tests/test_plugin_facade.py \
  netlab/tests/test_plugin_manager.py \
  netlab/tests/test_plugin_sandbox.py \
  netlab/tests/test_required_plugin_gate.py -q
```

结果：**93 passed, 1 warning**（约 9.8 s）。覆盖：

| 能力 | 测试文件 |
| --- | --- |
| 插件根目录与打包内置插件解析 | `test_b201_plugin_root.py` |
| 加载失败回滚、扫描 | `test_b203_plugin_load_rollback_scan.py` |
| 插件模式加载 | `test_p1_1_plugin_mode_loading.py` |
| PlotKit 必需插件与门禁 | `test_plotkit_plugin.py`、`test_required_plugin_gate.py` |
| API v2 原生生命周期 | `test_plugin_api_v2.py` |
| 块模式契约 | `test_plugin_block_mode_contract.py` |
| 插件中心 API 与权限/诊断 | `test_plugin_center.py`、`test_plugin_center_api.py` |
| 门面与权限闸门 | `test_plugin_facade.py` |
| 管理器生命周期 | `test_plugin_manager.py` |
| 资源沙箱超时/限制 | `test_plugin_sandbox.py` |

## 3. 兼容迁移清单

| 旧路径 | 新路径 | 迁移方式 | 退出条件 |
| --- | --- | --- | --- |
| `netlab.core.model.plugins` | `netlab.plugins.manager` | 旧模块 re-export；生产导入已切换 | 外部插件/测试全部改用 `netlab.plugins` 后删除 |
| `netlab.core.model.plugin_facade` | `netlab.plugins.plugin_facade` | 旧文件 6 行 shim | 同上 |
| `netlab.core.model.plugin_permissions` | `netlab.plugins.plugin_permissions` | 旧文件 shim | 同上 |
| `netlab.core.model.plugin_sandbox` | `netlab.plugins.sandbox` re-export | **保留真实实现于旧路径**，因现有测试 monkeypatch 内部函数；记录为兼容 carve-out | 测试改为注入 runner 后删除旧路径 |
| `netlab.plugin_api.v1/v2` | 不变 | 保持稳定门面；v1/v2 双版本 | v1 淘汰需另行发布弃用公告 |

> 说明：插件管理器迁移后，旧模块不是第二套实现，只是 re-export 兼容层；
> 新代码禁止从 `netlab.core.model.plugins` 导入（见 `docs/contracts/layers.yaml` 的 A3 白名单
> 已改为 `netlab.plugins.manager`）。

## 4. 已知限制与未验证项

1. **进程内信任模型**：第三方插件可在进程内执行任意 Python；Manifest 权限是声明与
   闸门，不是操作系统强制。第三方不可信插件的独立进程执行边界未实现（A10）。
2. **真实隔离测试**：没有在真实恶意插件上验证文件/网络拒绝；文档与测试只证明
   资源沙箱的超时、内存、CPU、进程数、文件数限制。
3. **旧路径删除**：`core/model/plugin_sandbox.py` 作为测试兼容 carve-out 保留，
   不是最终归属；退出条件已登记，未到期不删除。
