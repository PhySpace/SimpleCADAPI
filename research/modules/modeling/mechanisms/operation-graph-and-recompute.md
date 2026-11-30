# 机制：操作图、表达式图、原生重算与稳定引用

## 它解决什么

一次 notebook 运行既要能「重放」成操作图（供模型 JSON、稳定引用、产品定义），又要在改参数后「只重算受影响的操作」。本机制覆盖 reactive 层的四件事：操作图（OperationNode）、表达式/符号参数（Const/Var/Expr + 单位）、原生 `recompute`、稳定引用 `ElementRef`。

## 1. 操作图（`reactive/graph.*`、`reactive/record.cpp`）

- `OperationNode`（[`graph.hpp:48-80`](../../../SimpleCADAPI/src/cpp/include/scad/reactive/graph.hpp#L48-L80)）：`node_id`、`op`、`params`（canonical 数值）、`param_exprs`（符号位置写成 `{"expr_id"}`）、`inputs`（去重消费节点）、`bindings`（调用顺序，一节点可喂多槽）、`context`（workplane 快照）、`output_count`、`semantic_delta`/`topo_delta`、`tags`、`source`。**不参与身份**的还有 `expressions`/`symbolic`/`frame`。
- 身份判定 `same_node_content`（`graph.cpp:88-101`）：`node_id, op, params, param_exprs, context, output_count, tags, graph_id, source` + delta（经 `to_value`）+ 输入顺序。
- `OperationGraph`（`graph.hpp:113-174`）：`add_node` 校验输入归属、`adopt` 拉入外来节点及其上游闭包（shared_lineage 跨 cell）、`topological_order`/`kahn_order`。`upstream_closure`（`graph.cpp:103-131`）是确定性后序 DFS。
- 录制链：`Session::record` → `record_impl`（[`session.cpp:780-867`](../../../SimpleCADAPI/src/cpp/src/reactive/session.cpp#L780-L867)）：`canonicalize_params`（数值/符号分离，[`expr_graph.cpp:326-347`](../../../SimpleCADAPI/src/cpp/src/reactive/expr_graph.cpp#L326-L347)）→ 每个 `OpInput` 经 `lineage_of`（[`lineage.cpp:7-20`](../../../SimpleCADAPI/src/cpp/src/reactive/lineage.cpp#L7-L20)）或 `topo_ref_of` 定位 → 分配 node id → `frame_of` 快照坐标系 → `resolve_recorded_delta`/`canonical_delta` 把临时 `g_/n_` ref 重命名为节点自己的 id → `graph_.add_node` + 注册 + attach_outputs（给输出盖章 lineage）。

**操作图 vs cell 依赖图**：操作图是单个 session 内**CAD 操作**的 DAG（数据模型，不是 Python 执行器）；marimo cell 图是**代码 cell** 的变量级 DAG。两者在 cell/session 边界相遇——每个 cell 一个 session、node id 按 cell 命名空间化，cell 重跑替换自己的节点。

## 2. 表达式与符号参数（`reactive/expr.*`、`units.cpp`）

- `Const/Var/Expr`（[`expr.hpp`](../../../SimpleCADAPI/src/cpp/include/scad/reactive/expr.hpp)）：`Var` 带 name/default/comment/tolerance/unit/tolerance_unit/expr_id/ui（`expr.hpp:122-174`）；`Expr` 由 op + 操作数 id 派生 id；`Const` 拒绝非有限，id 由签名哈希。
- 量纲推断 `infer_expression`（[`expr.cpp:95-168`](../../../SimpleCADAPI/src/cpp/src/reactive/expr.cpp#L95-L168)）：add/sub 要求维度匹配、mul/div 乘除 `Dimension{length,angle}`、sin/cos/tan 要求 Angle、asin/acos/atan 要求无量纲并产出 Angle；单位声明与 legacy 无单位混用抛 `UnitValidationError`。
- `Unit`（[`units.cpp:139-159`](../../../SimpleCADAPI/src/cpp/src/reactive/units.cpp#L139-L159)）：mm/cm/m/inch/foot/deg/rad/% 内置表，canonical 是 mm/deg。`Var::eval_unchecked` 按 **name** 查绑定（CLI override 的机制）。
- 表达式身份 `expr_signature`（`expr.cpp:248-264`）与 Python SDK 哈希同一文本，保证 C++/Python 命名同一表达式。

## 3. 原生 `recompute`（`reactive/recompute.cpp`）

- 入口 `Session::recompute`（[`recompute.cpp:142-214`](../../../SimpleCADAPI/src/cpp/src/reactive/recompute.cpp#L142-L214)）：按图插入序（拓扑）遍历，跳过 Clean，输入 Failed/Blocked 则 Blocked。
- `evaluate_node_params`（`:37-51`）在编辑后的 `bindings_` 下重估每个 `(path, Scalar)`；memo key = SHA-256(node_id+op+params+上游输入 key)（[`session.cpp:921-941`](../../../SimpleCADAPI/src/cpp/src/reactive/session.cpp#L921-L941)），key 不变即 `unchanged`，见过则复用 LRU memo 输出。
- `run_executor`（`:71-89`）在 `RecorderSuspend` + 恢复 workplane 的 `CoordinateSystemScope` 下调用 `ExecutorRegistry` 的 C++ executor，校验返回 `output_count` 个 shape。**这是操作级 API，不是重跑 Python cell**——不重新录制、直接喂存量 params/inputs、复用 memo、跳过未变节点。

## 4. 稳定引用 `ElementRef`（`reactive/element_ref.cpp`）

- 锚点 = 实体出生地 `(node, slot, kind, topo_id)`；`resolve_by_history`（[`element_ref.cpp:138-344`](../../../SimpleCADAPI/src/cpp/src/reactive/element_ref.cpp#L138-L344)）沿上游闭包逐节点走 TopoDelta，匹配 `parent_refs`；identity 操作（selection/tag 重挂）按 topo_id 别名。
- 状态机：`ok`（唯一目标）/ `split`（一个变多个）/ `merged`（吸收 lineage 外实体）/ `lost`（原因 deleted/no_history/replaced/not_downstream/unknown_node/not_in_target/other_output）/ `anchor_ambiguous`（稳定层候选不唯一）。
- 稳定锚点：`stable_key_of`（`:453-462`）按 `(feature, op, occurrence-among-ancestors)` + `params_digest` tie-break 命名节点，插入无关操作不位移；`trace_to_birth` 回溯单父到创造者；`naming` 版本 `"scad-naming/1"` 盖在每个锚点上。
- 与 QL 的关系：`ql.ref(record)` 是**谓词**（[`ql/reference.cpp:46-52`](../../../SimpleCADAPI/src/cpp/src/ql/reference.cpp#L46-L52)），把 `ElementRef.to_dict()` 载荷交给 `ReferenceResolver` 解析；历史行走是 SDK resolver 的职责，无 resolver 时抛 `ValueError`。

## 与其它机制的关系

- TopoDelta 的产生见 [topology-tags-lineage](topology-tags-lineage.md)；tag view（`reactive/tag_view.cpp`）作为 topo 层 history-witness provider 让 `has_tag/list_tags/explain_tag` 与 `ql.tag` 读到「历史之上的视图」。
- 表达式的制造容差传播（worst_case/rss）是 Python 侧 [`params/tolerance.py`](../../../SimpleCADAPI/src/simplecadapi/params/tolerance.py)，在此表达式图之上运行。
- 序列化（操作图 JSON / shape 二进制）见 [serialization-mesh-digest](serialization-mesh-digest.md)。
