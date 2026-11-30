# PF-01：投影期 lineage 验证 + prefetch + 依赖摘要主导冷启动耗时

**分类**：尚待验证的性能问题。

## 现有实现

`run_notebook` 冷启动（无缓存）时，除了执行 cell 内的 OCCT 几何，还做：

- **投影期 lineage 验证**：`project_product` → `session.validate_graph_ownership`（[`_glue/session.py:194`](../../../../SimpleCADAPI/src/simplecadapi/_glue/session.py#L194)）深遍历值树，对每个子值解析其 `lineage`（graph/node id），并做拓扑引用归属校验；
- **prefetch 工作进程**：`use()` cell 执行前 `prefetch.start` 起工作进程预建子 notebook，`prefetch.wait` 等待（[`runtime/prefetch.py`](../../../../SimpleCADAPI/src/simplecadapi/runtime/prefetch.py)）；
- **依赖摘要**：`CellDigests.digest` + `names_tag` + `definition_digest`（[`runtime/names.py`](../../../../SimpleCADAPI/src/simplecadapi/runtime/names.py)）对每个 cell 的名字级依赖做 AST/哈希。

## 根因（待确认）

这些步骤都发生在「真正的几何建模」之外，属于运行时（投影/摘要/调度）的开销；其是否随模型规模线性/超线性增长未测量。

## 证据（cProfile 初步归因）

模型：`u_link_motor_mount`（2 部件装配，含 `use()` 子 notebook + 本地模块）。环境：Windows 11 / Python 3.13.9 / 安装版 2.3.0.post1。脚本：`E:/CAD/rt02-scratch/perf-case/{profile_cold,profile_nocache}.py`。

| 环节 | 累计耗时（cProfile，冷/无缓存两档接近） |
| --- | --- |
| `validate_graph_ownership`（投影 lineage 解析） | ~7.2 s |
| `prefetch.wait`（工作进程等待） | ~5.5–5.8 s |
| `digest` + `names_tag` + `definition_digest`（依赖摘要） | ~4.5 s |
| marimo cache 机制（setup/attempt/restore） | ~2.3 s |
| 实际 BRep pickle（单独测） | ~0.2 s（12.9 MB 装配） |
| 单独无缓存重建（几何） | ~6.2 s（进程内） |

## 验证结果

**初步**，未充分验证。两点必须说明：

1. cProfile 会显著放大纯 Python 开销（`validate_graph_ownership`、`names_tag` 都是纯 Python 递归），绝对秒数不可当基准，只能看相对占比。
2. 子进程端到端计时（`measure.py`）出现冷启动 27.9s vs 无缓存 7.8s 的 20s 差距，后经 cProfile 对照判断为**测量顺序带来的 OS 文件/加载缓存冷启动假象**，并非 cache 写入真有 20s 开销——cache=True 相对 cache=False 的实际增量约 2s。

故标「尚待验证」，不据此断言瓶颈。

## 触发场景

复杂/多部件装配的冷启动（首次打开、首次 `sca run`）。

## 改善思路（候选，未实施）

1. `validate_graph_ownership` 做节点级缓存/剪枝（避免对已验子图重复深遍历）。
2. `prefetch` 仅在部件数超过阈值时启用，或让并行收益覆盖进程起停开销。
3. 名字级依赖摘要（`names_tag`/`definition_digest`）做进程内缓存。

## 预期工作量

中（需先做无 profiler 的精确分段测量，确认各环节真实占比，再谈优化）。

## 课程相关性

中-高：图遍历/递归验证的复杂度、剖析方法学（避免被 profiler/测量顺序误导），是图形学工程与性能分析的通用主题。

## 验收指标

在无 profiler 的分段计时下，大装配冷启动中 lineage/digest 占比有据可查地下降，且几何结果与缓存命中行为不变。
