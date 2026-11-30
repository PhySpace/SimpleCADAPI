# 参数表达式、设计意图与语义索引

## 它解决什么问题

「可编辑」不只是「能重放」，而是「改一个参数，下游依赖它的操作重算」。这需要把建模时的**符号参数**（`scad.var`）与其**依赖关系**（`flange_od` → 圆环外径 → 拉伸）连同每次操作一起记录下来，而不是只记录求值后的数字。否则交付给下游（翻译器、重放）时，改参就退化成改一堆魔法数。

## 表达式 DAG

`src/cpp/include/scad/reactive/expr.hpp`：

- 三节点：`Const`（常量）、`Var`（具名参数，带 `default_value`、`comment`、`tolerance`、`unit`、`tolerance_unit`、编辑器 `ParamUi`）、`Expr`（`op` + `args`，op 集见 `expr_op_arity`）。
- 节点不可变、共享，`expr_id` 内容派生（同样的表达式建两次得到同样的 id）。
- 维度推断在构造时算一次：`Inference{dimension, typed, legacy, constant}`；物理量纲不一致的表达式仍能构造，但 `eval`/`infer_dimension` 抛 `UnitValidationError`。
- `Var` 的 `default_value`/`tolerance` 保留在声明单位，`eval` 换算到规范 CAD 单位（长度 mm、角度 deg）。

`ExpressionGraph`（`expr_graph.hpp`）按 `expr_id` 注册；`canonicalize_params` 把一次操作的 `params` 拆成 `numeric`（全 float）与 `exprs`（符号位置放 `{"expr_id":...}`）两份视图——这正是 `OperationNode.params` / `OperationNode.param_exprs` 的来源。

## 设计意图的记录载体

除了参数表达式，设计意图还通过以下机制进入图：

- **tags / tag lineage**（`shape.hpp#L100-L152`）：`add_tag`/`apply_tag`（可 propagate）、`explain_tag`、`lineage_witnesses`。录制层安装 `HistoryWitnessProvider`，从操作增量把上游 tag 绑定投影到下游实体（见 `delta.hpp` 的 `TopoDelta`）。这是「跨改模找回『这个面是上次那个倒角』」的机制。
- **`TopoDelta` / `SemanticDelta`**：见 [operation-graph.md](operation-graph.md)。
- **`source`**：`OperationNode.source` 记 `callsite_id`、`assignment_targets`、源码文件位置；持久化时归一化为 `canonical_source_payload`。
- **`semantic_index`**（`feature_graph.py#L564-L640`）：把图拓扑序扫一遍，汇出六个注册表：
  - `geometry_registry` / `semantic_entity_registry`：每个语义 delta 的 `created` 实体 + 无语义 delta 节点的 `ShapeOutput`（`entity_id = f"{op}:{slot}"`）。
  - `sketch_profile_registry`：草图 op 节点（`make_point_rvertex`、`make_line_redge`、…、`make_face_from_sketch_rface`）的 params。
  - `semantic_delta_log` / `topology_delta_log`：按 node_id 顺序的增量。
  - `semantic_bindings`：`apply_tag_rselection` 节点的 `tag_binding`。

## 帧与工作平面

`FrameNode`/`FrameGraph` 记录坐标系/工作平面，作为 `OperationNode.context`（工作平面快照）与 `frame` 的载体；重放与翻译据此恢复 `context` 中的坐标系（`serializer.py` 的 `_context_workplane`/`_frame_ordered`，FreeCAD 翻译器的 `_curve_params_with_kernel_axes` 用 OCC `gp_Ax2` 补齐周期基）。

## 表达式的可编辑性边界（跨平台）

翻译器把表达式转成目标 CAD 的表达式机制时，覆盖率**不是 100%**，这直接决定「改参」在目标 CAD 中能保留多少：

- FreeCAD：`_OP_EXPRESSION_BINDINGS`（`freecad_translator/codegen.py#L64-L152`）只列了 box/cylinder/cone/sphere/extrude/revolve/loft/sweep/shell/mirror/translate/rotate/helix 等 op 的属性映射；fillet/chamfer 半径/距离走 `_apply_detail_feature_bindings`。`_OP_EXPRESSION_LIMITATIONS` 明确 `make_spline_redge` 的 B-spline 极/权表达式「没有稳定的 FreeCAD 表达式宿主」，不映射。
- 装配/耦合约束（gear/belt/rack_pinion）在 FreeCAD 声明 NATIVE，但 SolidWorks/Fusion 声明 `METADATA_ONLY`。
- 扭曲扫掠（`make_twisted_sweep_rsolid`）在 FreeCAD 用 loft 模拟，且「表达式在脚本运行时求值，而不是保持动态绑定」（`freecad_translator/emitters/features.py#L12-L17`）。

详见 [translators.md](translators.md) 与 [findings.md](../findings.md)。
