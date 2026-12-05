# 架构收敛清理记录

> 最后更新：2026-12-05
>
> 对应目标：消除重复实现、职责交叉、双向依赖与过渡架构；每条记录包含旧位置、
> 新归属、处理方式与验证证据。

## 1. 已消除的重复实现与职责交叉

| 旧实现 | 新归属 | 处理 | 验证 |
| --- | --- | --- | --- |
| `netlab/core/model/compiled_model.py` 内含编译器、组件解析、变量布局 | `netlab/core/compiler/{compiled_model,compiler,contracts}.py` | 唯一实现迁入 compiler；旧文件改为 re-export shim | `test_arch_convergence_contract.py` 6 passed；CompiledModel 导入不加载 `netlab.core.compute` |
| `netlab/core/equation/*` 旧方程编译器（与 compiler 包并行） | `netlab/core/compiler/equations/*` | 实现迁入 compiler；旧包全部改为 shim；`ModelCompiler.compile()` 调用新 EquationCompiler | signal/circuit 的 `equation_program.provider` 分别为 `signal-flow`/`circuit-mna`；方程测试通过 |
| `netlab/core/model/runtime.py` 内创建内部 Scene | `netlab/core/runtime/{runtime,state}.py` | Runtime 改用 `RuntimeState.from_payload`，不再创建 Scene；旧路径 shim | `test_runtime_uses_runtime_state_not_scene`、Runtime 隔离测试通过 |
| `netlab/core/model/instance_model.py` 领域值对象 | `netlab/core/domain/instances.py` | Model/NodeDesc/EdgeDesc/FrozenMapping 迁入 domain；旧文件 shim | `Model.__module__` 指向 domain；三层架构测试通过 |
| `netlab/core/model/model.py` Model 定义 | `netlab/core/domain/model.py` | 实现迁入 domain；旧路径 shim；`Model.from_scene` 保持 duck-typed | 不可变性、指纹、UI 不影响数值指纹测试通过 |
| `netlab/core/model/plugins.py` 插件管理器 | `netlab/plugins/manager.py` | 892 行实现迁入 plugins；旧文件 shim；生产导入全部切换 | 插件相关 93 passed |
| `netlab/core/model/plugin_facade.py` / `plugin_permissions.py` | `netlab/plugins/plugin_facade.py` / `plugin_permissions.py` | 实现迁入 plugins；旧文件 shim | 插件门面/权限测试通过 |
| `netlab/core/model/blocks.py` 内 BlockDef/PortDef/BlockStore/常量 | `netlab/core/domain/blockdefs.py` | 纯定义迁入 domain；blocks 保留装配与 BlockRuntime | 42 block/circuit 测试通过；A2 环清零 |
| `netlab/core/model/project.py` 内 canonical_json | `netlab/core/common/canonical.py` | 抽公共纯函数；project 改 import | project/blocklib 环消除 |
| `netlab/core/model/blocklib.py` 内 atomic_write_text 与 project 依赖 | `netlab/core/model/blockio.py` | 抽独立原子写工具；blocklib 不再 import project | blocklib 测试通过；A2 环清零 |
| `netlab/core/model/scene_fingerprint` 分散在 scene_engines/runtime | `netlab/core/model/scene_fingerprint.py` | 统一场景结构指纹函数 | 快照指纹测试通过 |

## 2. 依赖环清理

2026-12-05 前 `tools/check_architecture.py` 登记 3 个历史环：

1. `netlab.core.compute.circuit_modules ↔ netlab.core.model.blocks`
2. `netlab.core.model.scene → netlab.core.compute.circuit_modules → netlab.core.model.blocks → netlab.core.model.scene`
3. `netlab.core.model.blocklib ↔ netlab.core.model.project`

处理方式：

- BlockDef/PortDef/常量/BlockStore/校验函数下沉 `core/domain/blockdefs.py`，
  `circuit_modules` 与 `blocks` 都只依赖 domain；
- `canonical_json` 下沉 `core/common/canonical.py`；`atomic_write_text` 下沉
  `core/model/blockio.py`，切断 blocklib→project；
- `engine_registry` 的 builtin 工厂改为运行期 importlib 获取 `scene_engines`；
  `blocks.BlockRuntime` 与 `scene_channels.runtime_state` 同样使用运行期 importlib，
  避免静态 import 形成 blocks↔scene 环；
- `docs/contracts/layers.yaml` 的 `a2_cycle_baseline` 清空为 `[]`。

验证：`python tools/check_architecture.py` → A2 Python `total=0, new=0`（历史基线环全部清零）。

## 3. 兼容层与删除条件

| 兼容文件 | 真实实现位置 | 退出条件 |
| --- | --- | --- |
| `netlab/core/model/compiled_model.py` | `netlab/core/compiler/compiled_model.py` | 外部引用全部迁到 `netlab.core.compiler`，且无旧测试 import `compile_model` |
| `netlab/core/model/model.py` | `netlab/core/domain/model.py` | 全仓旧导入清零 |
| `netlab/core/model/instance_model.py` | `netlab/core/domain/instances.py` | 全仓旧导入清零 |
| `netlab/core/model/runtime.py` | `netlab/core/runtime/runtime.py` | 全仓旧导入清零 |
| `netlab/core/equation/*` | `netlab/core/compiler/equations/*` | 全仓旧导入清零 |
| `netlab/core/model/records.py` | `netlab/core/domain/records.py` | 全仓旧导入清零 |
| `netlab/core/model/plugins.py` | `netlab/plugins/manager.py` | 外部插件与测试全部改用 `netlab.plugins` |
| `netlab/core/model/plugin_facade.py` / `plugin_permissions.py` | `netlab/plugins/*` | 同上 |
| `netlab/core/model/plugin_sandbox.py` | 仍为真实实现（测试 monkeypatch 兼容 carve-out） | `test_plugin_sandbox.py` 改为注入 runner 后迁移并删除 |

兼容层保留 `DeprecationWarning` 与旧调用签名，不改变数值行为；新代码禁止从旧路径导入。
