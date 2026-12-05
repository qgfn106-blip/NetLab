# 依赖图与分层可达关系

> 唯一架构事实源是 `docs/architecture/FINAL_ARCHITECTURE.md`；本文给出可核对的依赖视图。自动门禁见 `tools/check_architecture.py` 与 `docs/contracts/layers.yaml`。

## 1. 层间主依赖 DAG

```mermaid
flowchart TD
  FE[frontend] --> IF[netlab.interfaces]
  IF --> APP[netlab.application]
  APP --> CORE[netlab.core]
  APP --> INFRA[netlab.infrastructure]
  CORE --> CONTRACTS[netlab.core.contracts]
  CORE --> DOMAIN[netlab.core.domain]
  CORE --> COMPILER[netlab.core.compiler]
  CORE --> RUNTIME[netlab.core.runtime]
  COMPILER --> EQUATIONS[netlab.core.compiler.equations]
  COMPILER -.->|Provider 编译期读取元件/方法目录| COMPUTE[netlab.core.compute]
  RUNTIME --> COMPUTE
  PLUGINS[netlab.plugins] --> PLUGIN_API[netlab.plugin_api]
  PLUGINS -.->|稳定 Contracts / RPC| CONTRACTS
  INFRA --> CORE
  BOOT[netlab.bootstrap] --> IF
  BOOT --> APP
  BOOT --> INFRA
```

箭头的语义是“允许调用/导入”，不是“运行时必然加载”。`netlab.core.compiler.compiled_model` 不导入 `netlab.core.compute`；`ModelCompiler` 在编译阶段只通过 Provider 读取元件/方法目录，数值执行由 Runtime 交给 Compute Backend。

## 2. 关键规则

- Frontend 只经 HTTP/CLI/桌面接口访问后端，不导入 Python 内部模块。
- Interfaces 只调用 Application 用例，不直接操作 Domain 内部。
- Application 依赖 Domain/Compiler/Runtime 的稳定契约，不依赖具体 HTTP 框架。
- Domain 只描述物理/拓扑/参数/单位，不依赖 Compute、Runtime、Scene、FastAPI、文件系统。
- Compiler 依赖 Domain 与 Provider；CompiledModel 是静态不可变产物，不导入 Compute/Runtime/Scene。
- Runtime 只依赖 CompiledModel、RuntimeState、Compute Backend；不创建 Scene，不持有编辑文档。
- Compute 不依赖 HTTP/前端；Solver 不依赖 ProjectDocument。
- Infrastructure 实现 Application/Core 定义的外部端口，不被 Core 反向依赖。
- Plugins 只经 Plugin API、稳定 Contracts/RPC 访问核心；不得导入 core 私有实现。

## 3. 自动检查

`python tools/check_architecture.py` 检查：

- A1：`layers.yaml` 的 forbidden_edges。
- A2：Python import 环与 TypeScript 依赖环。
- A3：模块级可变全局白名单。
- A6：冷启动隔离（导入入口不加载无关实现）。
- A7：Model 层导入隔离。

本轮结果（2026-12-06）：A1 OK(0)、A2 Python OK(total=0,new=0)、A2 TS OK(0)、A3 OK(0)、A6 loaded=[]、A7 loaded=[]。

## 4. 兼容层

`netlab/core/model/*`、`netlab/core/equation/*`、`netlab/core/model/plugins.py` 等旧模块保留为 re-export shim；shim 不计入架构事实，只作为迁移期入口。退出条件见 `docs/architecture/ARCHITECTURE_MIGRATION_MAP.md`。
