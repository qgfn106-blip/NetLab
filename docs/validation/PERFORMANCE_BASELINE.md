# 性能基线（架构收敛前后）

> 目的：确认架构收敛没有把核心链路拖慢一个数量级，并为后续优化提供可重复的测量方法。本文数据是开发机上的参考基线，不是发布性能承诺。

## 1. 测量方法

工具：`tools/benchmark_core.py`（本轮新增）。

- 模板：`rc_step`（Circuit MNA，6 个组件）与 `signal_chain`（Signal-flow，7 个组件）。
- 编译：`Model.from_payload(...).compile()`，每样本连续 20 次取 CPU 时间中位数。
- Runtime 创建：`compiled.create_runtime()`，每样本连续 100 次取 CPU 时间中位数。
- 步进：`runtime.initialize()` 后连续 20000 步，`time.process_time()` 折算为每步平均微秒。
- 测量机：Windows，Python 3.13.9，共享开发环境；同一脚本在 main worktree（e4272c7）与当前分支各运行一次。

## 2. 结果

| 项目 | 分支（架构收敛后） | main（e4272c7） |
|---|---|---|
| rc_step 编译中位数 | 1.56 ms | 1.56 ms |
| signal_chain 编译中位数 | 2.34 ms | 1.56 ms |
| rc_step Runtime 创建 | 0.47 ms | 0.47 ms |
| signal_chain Runtime 创建 | 0.47–0.78 ms | 0.47 ms |
| rc_step 步进 | 249 µs/step | 292 µs/step |
| signal_chain 步进 | 80 µs/step | 87 µs/step |

## 3. 解读

- 步进是运行态主路径；两项模板在当前测量中都没有变慢，rc_step 与 signal_chain 分别约低 15% 和 8%。共享开发机的绝对数值有 ±20–30% 波动，不能把该差值当成固定收益。
- 编译是冷路径（创建/加载工程时触发），当前差异在测量分辨率内（process_time 在 Windows 的 15.6 ms 粒度导致批处理值阶梯化）；架构增量（Equation IR 编译）没有造成数量级变化。
- Runtime 创建是毫秒级以下，且每个 Runtime 只创建一次；不构成交互瓶颈。
- 上述结果与 `test_numerical_benchmarks.py` 的收敛/精度测试相互独立：性能测量不改变数值算法，也不作为数值正确性的替代证据。

## 4. 复现

```bash
# 当前分支
cd NetlabHome
python tools/benchmark_core.py --repeat 7 --steps 20000

# main 基线（另建 worktree）
git worktree add ../NetlabBenchMain e4272c703259272baa86d40be618704d8fec9880
cd ../NetlabBenchMain
python tools/benchmark_core.py --repeat 7 --steps 20000
```

## 5. 注意

- 本报告只覆盖核心编译/运行态步进；不含前端渲染、HTTP 序列化、插件加载和 FEM。
- 任何性能优化不得改变数值结果；优化前后必须跑 `netlab/tests/evals` 与 `netlab/tests/benchmarks` 对拍。
