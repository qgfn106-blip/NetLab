# NetLab 依赖规则（冻结版）

> 配套文件：docs/architecture/FINAL_ARCHITECTURE.md；机器门禁：tools/check_architecture.py + docs/contracts/layers.yaml。
> 规则按依赖"稳定度"排序：内层不得知道外层；跨层只允许经 Contracts/Ports。

## 1. 层与合法依赖

| 层 | 位置 | 允许依赖 |
|---|---|---|
| Domain | netlab/core/domain | 标准库、contracts（model 子域） |
| Compiler | netlab/core/compiler | Domain、contracts、Compute Contracts、Equation IR 契约 |
| Compute | netlab/core/compute | contracts、numerical 数学工具；不依赖 Runtime/Application/Interfaces |
| Runtime | netlab/core/runtime | Compiler 产物、Compute Backend 契约、contracts/runtime |
| Application | netlab/application | Domain、Compiler、Runtime、Application Ports |
| Interfaces | netlab/interfaces | Application DTO/Use Cases；不得直接 import Domain 内部实现 |
| Infrastructure | netlab/infrastructure | 实现 Application/Core 定义的 Ports |
| Plugins | netlab/plugins | 仅稳定 Plugin API/Contracts，不得 import core 私有模块 |
| Frontend | frontend/ | 仅 HTTP API 契约 |

固定方向：

```text
Frontend → Interfaces → Application → (Domain, Runtime)
Domain → Compiler
Compiler → Compute Contracts
CompiledModel → Compute Backend → Numerical Solvers
Infrastructure ⇢ Application/Core Ports（实现，不反向）
Plugins → Contracts / RPC
```

## 2. 绝对禁止

1. Domain → Compute、Runtime、FastAPI、Scene、前端。
2. Compute → HTTP、Frontend、Application、Runtime。
3. Runtime → Scene、FastAPI、ProjectDocument、Frontend。
4. Solver → ProjectDocument、Scene。
5. Compiler → Runtime、Interfaces。
6. Frontend → Python 内部模块（只能走 HTTP 契约）。
7. 插件 → core 私有模块（只能走 plugin_api/contracts）。
8. 任何层出现反向 import 形成的环。
9. CompiledModel 直接 import 具体 Compute 注册表/电路元件目录（必须经 Compiler Provider）。
10. Runtime 反向修改 ProjectDocument 或持有第二份权威 Model。

## 3. 兼容层规则

- netlab/compatibility/ 只允许依赖被兼容的旧接口与新接口，不得成为业务逻辑层。
- netlab/core/model/compiled_model.py 是过渡 shim；新代码禁止 import 它，只用 netlab/core/compiler/compiled_model.py。
- 每个兼容入口必须登记：原接口、新接口、迁移入口、弃用版本、删除条件、兼容测试。
- 兼容模块不得被新架构模块作为实现依赖（只能被旧调用方使用）。

## 4. 自动检查

```bash
cd NetlabHome
python tools/check_architecture.py
python -m pytest netlab/tests/test_three_layer_architecture.py netlab/tests/test_engine_assembly.py
```

门禁对应关系：
- G1：check_architecture.py 的 A1（forbidden_edges）、A2（无新环）、A3（模块级可变全局白名单）、A6（冷启动隔离）、A7（model 层导入隔离）。
- G2/G3：test_three_layer_architecture.py + test_model_runtime_contract.py 的不可变性、指纹、独立编译断言。
- G4：Runtime 多实例/隔离/快照测试。
- G10：FEM 冻结检查（tools/check_fem_freeze.py，见验收文档）。

任何新增例外必须同时更新 docs/contracts/layers.yaml 并写明 reason 与 remove_by，否则门禁不得放行。
