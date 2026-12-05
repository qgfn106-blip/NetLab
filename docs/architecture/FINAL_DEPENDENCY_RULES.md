# NetLab 依赖规则（冻结版）

> 最后更新：2026-12-06
> 配套：`docs/architecture/FINAL_ARCHITECTURE.md`；机器门禁：`tools/check_architecture.py` + `docs/contracts/layers.yaml`。
> 规则按依赖“稳定度”排序：内层不得知道外层；跨层只允许经 Contracts/Ports。

## 1. 层与合法依赖

| 层 | 位置 | 允许依赖 | 禁止 |
| --- | --- | --- | --- |
| Domain | `netlab/core/domain` | 标准库、`core/common` | Compute、Runtime、Model.Scene、Application、Interfaces、Infrastructure、Plugins |
| Contracts | `netlab/core/contracts` | 标准库、`core/common` | 其他 core 子包 |
| Compiler | `netlab/core/compiler` | Domain、Contracts、Common、Compiler Providers | Runtime、Interfaces、Application、Server、Desktop |
| Compute | `netlab/core/compute` | Contracts、Domain、Common、数值工具 | Interfaces、Application、Server、Desktop、Plugins |
| Runtime | `netlab/core/runtime` | Contracts、`core/compiler/compiled_model`、Common | Model.Scene、Interfaces、Application、Server、Desktop |
| Application | `netlab/application` | Core 稳定接口、Infrastructure、Plugins（经端口） | Interfaces、Server、Desktop |
| Interfaces | `netlab/interfaces` | Application、Bootstrap | Core 私有实现 |
| Infrastructure | `netlab/infrastructure` | 实现 Application/Core 定义的 Ports | Interfaces、Server、Desktop |
| Plugins | `netlab/plugins` | `plugin_api`、Contracts | Server、Desktop、Interfaces、Core 私有实现 |
| Frontend | `frontend/` | HTTP API 契约 | Python 内部模块 |

固定方向（箭头表示“调用/依赖”）：

```text
Frontend → Interfaces → Application → Core（Domain / Compiler / Runtime / Compute）
Application → Infrastructure（通过 Ports）
Application → Plugins（通过 Plugin Host Port）
Compiler → Domain、Compiler Providers（Provider 在编译期可读取 Compute 的元件/方法目录）
CompiledModel → 独立、不可变，不 import Compute / Runtime
Runtime → CompiledModel、RuntimeState、Compute Backend 契约
Infrastructure ⇢ Application/Core Ports（实现，不反向）
Plugins → plugin_api / Contracts / RPC
```

## 2. 绝对禁止

1. Domain → Compute、Runtime、FastAPI、Scene、前端。
2. Compute → HTTP、Frontend、Application、Runtime。
3. Runtime → Scene、FastAPI、ProjectDocument、Frontend。
4. Solver → ProjectDocument、Scene。
5. Compiler → Runtime、Interfaces、Application。
6. Frontend → Python 内部模块（只能走 HTTP 契约）。
7. 插件 → Core 私有模块（只能走 `plugin_api`/Contracts）。
8. 任何层出现反向 import 形成的环。
9. `CompiledModel` 直接 import 具体 Compute 注册表/电路元件目录（必须经 Compiler Provider）。
10. Runtime 反向修改 ProjectDocument 或持有第二份权威 Model。

## 3. 兼容层规则

- `netlab/core/compatibility/` 只允许依赖被兼容的旧接口与新接口，不得成为业务逻辑层。
- `netlab/core/model/` 是 Scene/Block/Project/UI profile 与历史导入路径的兼容层；新代码不得向其新增实现。
- `netlab/core/model/compiled_model.py` 是过渡 shim；新代码禁止 import 它，只用 `netlab/core/compiler/compiled_model.py`。
- 每个兼容入口必须登记：原接口、新接口、迁移入口、弃用版本、删除条件、兼容测试（见 `docs/architecture/ARCHITECTURE_MIGRATION_MAP.md`）。
- 兼容模块不得被新架构模块作为实现依赖（只能被旧调用方使用）。

## 4. 自动检查

```bash
cd NetlabHome
python tools/check_architecture.py
python -m pytest netlab/tests/test_three_layer_architecture.py netlab/tests/test_engine_assembly.py netlab/tests/test_model_runtime_contract.py
```

- G1：`check_architecture.py` 的 A1（forbidden_edges）、A2（无新环）、A3（模块级可变全局白名单）、A6（冷启动隔离）、A7（Model 层导入隔离）。
- G2/G3：`test_three_layer_architecture.py` + `test_model_runtime_contract.py` 的不可变性、指纹、独立编译断言。
- G4：`test_runtime_snapshot_api.py`（Runtime 多实例、隔离、快照）。
- G10：FEM 冻结检查（`tools/check_fem_freeze.py`，见 `docs/architecture/FINAL_ACCEPTANCE.md`）。

任何新增例外必须同时更新 `docs/contracts/layers.yaml` 并写明 `reason` 与 `remove_by`，否则门禁不得放行。
