# P2：参数表达式与草图约束的可编辑性

## 原始建模意图

用户用 `scad.var` 声明参数（直径、间距、角度、圆角半径等），用草图（`make_sketch_rsketch` + `add_*` + `constrain_*`）表达尺寸/几何约束，期望交付后在目标 CAD 里改参数、改草图尺寸，模型随之重算。

## 当前表示方式

参数表达式在图中完整保留：`OperationNode.param_exprs` 对**非离散**参数存 `{"expr_id": ...}`，`ExpressionGraph` 存 `Var/Const/Expr` 节点（含单位/公差）。但「可编辑性」取决于翻译层是否把表达式绑定到目标 CAD 的原生参数宿主。FreeCAD 存在**三级**保真度（[`runtime/expressions.py`](../../../../SimpleCADAPI/src/simplecadapi/translator/freecad_translator/runtime/expressions.py)）：

1. **动态绑定（可编辑）**：`_apply_op_expression_bindings` → `obj.setExpression(prop, <<spreadsheet>>.alias)`。仅覆盖 `_OP_EXPRESSION_BINDINGS`（[`codegen.py#L64-L152`](../../../../SimpleCADAPI/src/simplecadapi/translator/freecad_translator/codegen.py#L64-L152)）列出的 op/属性，以及圆角/倒角半径走 `_apply_detail_feature_bindings`。
2. **脚本期求值（冻结）**：`_resolve_param_value`/`_resolve_vec3_param` 在脚本运行时读一次 Spreadsheet 值，之后不随改参重算。所有「有表达式但未绑定」的参数落到此级。
3. **纯字面量**：离散参数（`is_discrete_param_name` 名单：`count`/`degree`/`multiplicities`/`*_indices`/`periodic`/…）与未绑定参数，只存 `params` 数字。

草图（`make_sketch_rsketch` + `add_*` + `constrain_*`）在 FreeCAD 是 `METADATA_ONLY`（[`capabilities.py#L193-L234`](../../../../SimpleCADAPI/src/simplecadapi/translator/freecad_translator/capabilities.py#L193-L234)），`SketchEmitterMixin`（[`emitters/sketches.py`](../../../../SimpleCADAPI/src/simplecadapi/translator/freecad_translator/emitters/sketches.py)）只把 `add_*`/`constrain_*` 注册为 IR 节点（`_register_ir_node`），不物化为 FreeCAD 对象；只有 `make_wire_from_sketch_rwire`/`make_face_from_sketch_rface` 走 `_make_sketch_promotion_object` 物化出结果线/面。

## 信息在哪个环节丢失/降级

- **F1（表达式覆盖不全）**：翻译层的 `_OP_EXPRESSION_BINDINGS` 只覆盖部分 op；`_OP_EXPRESSION_LIMITATIONS` 明确 `make_spline_redge` 的 B-spline 极/权表达式无稳定宿主。因此**未绑定的参数即使有表达式，也只能以脚本期求值或字面量进目标 CAD**，改参不重算。
- **F2（草图约束丢失）**：草图约束（尺寸/共点/相切/相等…）只保留为 IR 元数据，翻译后**没有 FreeCAD Sketcher 约束对象**，只剩结果几何。改草图尺寸的意图无法在 FreeCAD 重建。
- **F4（扭曲扫掠参数绑定丢失）**：`make_twisted_sweep_rsolid` 被 loft 模拟，「表达式在脚本运行时求值，而不是保持动态绑定」（[`emitters/features.py#L12-L17`](../../../../SimpleCADAPI/src/simplecadapi/translator/freecad_translator/emitters/features.py#L12-L17)）。
- **记录层离散参数**：`degree`/`multiplicities`（B-spline 次数/节点重数）被 `is_discrete_param_name` 排除在表达式之外——本质是整数，但这也意味着它们无法作为参数化对象（与 F1 的 spline 限制同源）。

## 源码与能力声明依据

- `is_discrete_param_name` + `canonicalize_params`：[`expr_graph.cpp#L274-L347`](../../../../SimpleCADAPI/src/cpp/src/reactive/expr_graph.cpp#L274-L347)。
- FreeCAD 表达式绑定表：[`codegen.py#L64-L162`](../../../../SimpleCADAPI/src/simplecadapi/translator/freecad_translator/codegen.py#L64-L162)；运行时绑定：[`runtime/expressions.py#L77-L84`](../../../../SimpleCADAPI/src/simplecadapi/translator/freecad_translator/runtime/expressions.py#L77-L84)（`_apply_op_expression_bindings`）、`#L527-L539`（`_apply_detail_feature_bindings`）。
- 草图 `METADATA_ONLY`：[`capabilities.py#L193-L234`](../../../../SimpleCADAPI/src/simplecadapi/translator/freecad_translator/capabilities.py#L193-L234)；草图 emitter：[`emitters/sketches.py#L50-L92`](../../../../SimpleCADAPI/src/simplecadapi/translator/freecad_translator/emitters/sketches.py#L50-L92)。
- 扭曲扫掠：`_OP_EXPRESSION_BINDINGS` 无 `twisted_sweep` 条目；[`emitters/features.py#L12-L17`](../../../../SimpleCADAPI/src/simplecadapi/translator/freecad_translator/emitters/features.py#L12-L17)。

## 特征类型 × 参数绑定 × 后端支持 对照表（源码事实）

| 特征 | FreeCAD 原生级别 | 动态绑定的参数 | 冻结/字面量 | SW / Fusion |
| --- | --- | --- | --- | --- |
| box / cylinder / cone / sphere | NATIVE | 长宽高 / 半径高 / 双半径高 / 半径 + placement | 其余 | 几何 EMULATED |
| helix | NATIVE | Pitch/Height/Radius/placement | 其余 | Fusion EMULATED（SW 无） |
| extrude / revolve | NATIVE | distance+direction / angle+axis+origin | 其余 | EMULATED |
| loft / sweep | NATIVE | ruled / is_frenet | Sections/Spine（对象引用） | EMULATED |
| cut / union / intersect | NATIVE | —（对象引用） | — | EMULATED |
| fillet / chamfer | NATIVE | radius / distance（`Edges[idx]`） | 边选择 | EMULATED |
| shell / mirror / translate / rotate | NATIVE | thickness / 平面+法线 / vector / origin+axis+angle | 其余 | EMULATED |
| twisted_sweep | EMULATED（loft） | **无**（冻结） | 全部冻结 | 未支持 |
| spline（极/权） | EMULATED（精确几何） | **无**（`_OP_EXPRESSION_LIMITATIONS`） | 极/权字面量 | SW EMULATED（几何）/ Fusion EMULATED |
| 草图 add_*/constrain_* | METADATA_ONLY | — | — | UNSUPPORTED |
| scale / offset / transform / draft / inset / taper / multisection / extrude-until / boolean-list / cut-list | **UNSUPPORTED** | — | — | UNSUPPORTED |
| B-spline 编辑（convert/set_poles/set_weights/insert_knot/elevate/rebuild） | **UNSUPPORTED** | — | — | UNSUPPORTED |
| workplane / sketch-edit / explode | **UNSUPPORTED** | — | — | UNSUPPORTED |

## 实际影响及验证状态

- **降级（已确认，源码 + 能力声明）**：改参可编辑性在 FreeCAD 只覆盖「绑定表内的参数」；草图尺寸约束不可编辑；扭曲扫掠/B-spline 极权参数冻结；若干高级实体操作无任何后端支持。
- **验证状态**：未真机运行。第三阶段仅做脚本语法检查；FreeCAD 表达式绑定、草图 promotion、冻结参数的「改参不重算」均未在 FreeCAD 内实测。→ 属「能力边界已静态确认，真机行为待验证」。

## 初步改善路径

- **F1**：扩充 `_OP_EXPRESSION_BINDINGS`（如 twisted_sweep 的 distance/twist_angle 映射到 loft 截面表达式；spline 极/权映射到 FreeCAD BSpline 参数宿主，或作为 `GRID_LIMITATIONS` 显式声明）。工作量集中在 `codegen.py` 与对应 emitter。
- **F2**：为 `make_sketch_rsketch` 及 `constrain_*` 增加 FreeCAD `Sketcher` 原生发射（Sketcher 几何 + 尺寸/几何约束），替换当前的 IR-only 路径；草图 promotion 保留结果几何作为回退。工作量大（需映射 20+ 约束类型到 FreeCAD Sketcher 约束）。
- **F4**：扭曲扫掠若目标 CAD 有等价特征（FreeCAD 无），保留为 EMULATED + 显式 `_mark_emulated_translation`；若需参数化，用 loft 截面表达式间接绑定。

## 涉及的数据结构和转换模块

- `reactive/expr_graph.cpp`（离散判定）、`recording/serializer.py`（`param_exprs` 生成）。
- `freecad_translator/{codegen.py, emitters/features.py, emitters/sketches.py, runtime/expressions.py, runtime/sketches.py}`。
- 三套 `capabilities.py`（更新 op 支持级别）。

## 实现难度及风险

- F1：中。风险低（纯映射表扩充），但需逐 op 验证 FreeCAD 属性名与表达式语义。
- F2：高。需覆盖 FreeCAD Sketcher 约束的 API 细节与求解语义（相等/相切/对称等），风险在「约束重建后几何是否闭合/一致」。
- F4：低–中。主要是「承认冻结 + 显式标注」或间接绑定。

## 评价指标与验收方法

1. **动态绑定覆盖率**：对每个 canonical op，用「改参 → 特征属性是否随 Spreadsheet 重算」的最小脚本验证；产出「可编辑参数 vs 冻结参数」对照表（本表为静态版，真机版需 FreeCAD 运行）。
2. **草图约束**：含尺寸/共点/相切约束的草图在 FreeCAD 中物化为 Sketcher 对象，改尺寸后几何跟随；与源 STEP 轮廓一致。
3. **冻结参数显式化**：所有冻结/字面量参数在生成脚本中带 `_mark_emulated_translation`/`GRAPH_LIMITATIONS` 标注，不静默降级。
