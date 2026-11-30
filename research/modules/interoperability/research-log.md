# 调研日志（模块 C：数据表示与跨平台可编辑性）

## 第二轮调研（特征语义保持与跨平台可编辑性）

- **基线与环境**：与第一轮相同（`master` / `389d430667679d5fda3188956b023542aa4237f2`，无未提交变更）。**本轮仍为纯静态阅读，未运行任何命令**——本地无 FreeCAD（`which freecadcmd` 为空、无 `FreeCAD` Python 模块）、无 SolidWorks/Fusion 许可证；CADIR 论文（arxiv 2608.00891）网络不可达（WebFetch 被拒，与前轮一致）。
- **新增阅读**（服务于 P1–P5）：
  - `src/cpp/src/reactive/expr_graph.cpp`（`is_discrete_param_name` `#L274-L287`、`canonicalize_params` `#L326-L347`）——记录层「哪些参数永不承载表达式」的第一道闸门，`count`/`degree`/`multiplicities`/`*_indices`/`periodic` 在内。
  - `translator/freecad_translator/runtime/expressions.py`（全文）——FreeCAD 三级表达式保真：`setExpression` 动态绑定（`_apply_op_expression_bindings` `#L77-L84`）vs `_resolve_param_value` 脚本期求值（`#L542-L577`）vs 字面量；`_apply_detail_feature_bindings` `#L527-L539`。
  - `translator/freecad_translator/runtime/selections.py`（全文）——`_selected_indices_from_nodes` `#L780-L806` 的 GSM 几何签名重解析、碎片边合并（`_fragmented_edge_indices`）、合并边选择器（`_merged_selector_group_candidate`）。
  - `translator/freecad_translator/emitters/sketches.py`（全文）——草图 `add_*`/`constrain_*` 走 `_register_ir_node`（IR-only），仅 `make_wire/face_from_sketch` 走 `_make_sketch_promotion_object`。
  - `recording/serializer.py#L2031-L2159`——`_resolve_feature_selection` 的五级回退（节点引用 → QL selector → topo_id refs → 索引 → 几何提示）。
- **关键新结论**：
  1. IR-01 是「记录层展开 + `count` 离散表达式资格」两层叠加，不是单层问题（P1）。
  2. FreeCAD 参数可编辑性分三级（动态/冻结/字面量），`_OP_EXPRESSION_BINDINGS` 只覆盖部分 op（P2 对照表）。
  3. 圆角/倒角的选择不是纯索引——有 GSM 几何重解析，边界风险在「真正拓扑变化」而非「重编号」（P4，修正第一轮 F3 的表述）。
  4. 若干 canonical 实体操作（scale/offset/transform/draft/inset/taper/multisection/extrude-until/boolean-list/cut-list）与 B-spline 编辑、workplane、sketch-edit、explode 在三个后端均 `UNSUPPORTED`（P2 对照表）。
- **产出**：`problems/` 下 P1–P5 五个问题文档 + `problems/README.md` 统一索引。
- **证据分层**：沿用第一轮四类分层；P3 明确「脚本语法检查 ≠ 重建成功」的验证缺口。

## 基线与环境

- **源码基线**：Git `master` / `389d430667679d5fda3188956b023542aa4237f2`（`ci(release): accept a .postN tag`）。开始时 `git rev-parse HEAD` 一致、`git status --short --branch` 为 `## master...origin/master`，无未提交变更、未拉取/切换分支、未修改源仓库。
- **位置**：源码 `../../../SimpleCADAPI/`，本知识库 `research/modules/interoperability/` 与仓库并列；源码引用用相对链接。
- **运行环境**：Windows 11；已装 `simplecadapi 2.3.0.post1`（`E:/CAD/.venv`）。**本轮未运行任何命令**——纯静态阅读，与第一轮法兰盘实跑、第三阶段三个小验证不同。

## 证据层级

区分四类：**官方注释/docstring**、**源码事实**（类/函数/行号）、**测试阅读**（设计与预期行为，非执行结果）、**推测**（标为线索，见 findings.md）。不把上游历史/README 数字当作本版行为。

## 阅读范围

### C++ 表示层（`src/cpp/include/scad/`）

- `reactive/graph.hpp`：`InputBinding`、`OperationNode`、`OperationGraph`（`kGraphSchemaVersion="2.0"`、`to_value/from_value`、`same_node_content`、`upstream_closure`）。
- `reactive/expr.hpp`、`expr_graph.hpp`：`Var`/`Const`/`Expr`、`DimensionTolerance`、`Inference`、`ExpressionGraph`、`canonicalize_params`、`is_discrete_param_name`。
- `topo/delta.hpp`：`TopoEvent`/`TopoRef`/`SemanticRef`/`TopoEntry`/`TopoRoleEntry`/`TopoDelta`/`SemanticDelta`。
- `topo/shape.hpp`：`Shape` 句柄、`Kind`、tags/lineage/metadata、typed handles（Vertex/Edge/Wire/Face/Shell/Solid/Compound）。
- `product/{part,assembly,placement,constraint,product}.hpp`：`Part`（单 Solid + Body 外观 + connector）、`Assembly`（Component/PublicConnectorRef/constraint/grounded）、`Placement`、`Constraint`。

### 原生实现（`src/cpp/src/`）

- `ops/features/patterns.cpp`（`linear_pattern_rsolidlist`/`radial_pattern_rsolidlist`，重点 68–109：会话内展开 vs 会话外单条 `radial_pattern`，`mark_pattern_member` 打 `solid.pattern.*` 痕迹）。
- `bindings/python/bind_ops_features.cpp`（`radial_pattern_rsolidlist` 绑定 794–802）。
- `io/step_assembly.cpp`（头 70 行：XCAF/STEPCAF 导出）。

### Python 工件与持久层（`src/simplecadapi/`）

- `artifacts/feature_graph.py`（全文）：`FeatureGraphArtifact`、`SourceFileSnapshot`、`capture_feature_graph`、`encode/load`、`_semantic_index`。
- `artifacts/part_definition.py`、`assembly_definition.py`、`references.py`（`BlobRef`/`ConnectorInterface`/`PartRef`/`PartInstance`/`InterfaceHashes`/`MaterialRef`/`FileInputSnapshot`）。
- `artifacts/canonical.py`（`ArtifactLimits`、`canonical_bytes`、`content_hash`、路径/hash/id 校验）。
- `artifacts/topology_snapshot.py`（`geometry_fingerprint`/`topology_descriptor`/`capture_topology_snapshot`，重点 305–418）。
- `artifacts/geometry_interface.py`（全文：量化 `_q`、`geometry_interface_descriptor`、4 轮邻接精化、`geometry_interface_fingerprint`）。
- `artifacts/assembly_io.py`（`materialize_definition` 743–817）、`part_io.py`（`read_part_body` 102–108）。
- `product/packages.py`（全文：`.scadpkg` v3、blob 角色、`build/read/validate_product_package`）。
- `build/definition.py`（`finish_part_definition`/`finish_assembly_definition`/`_solved_snapshot`）。

### Model JSON 与重放（`recording/serializer.py`）

- 常量区（`MODEL_SCHEMA_VERSION`/`CANONICAL_CONTRACT_VERSION`/`CANONICAL_OP_SET` 590–801）。
- `_canonical_contract_payload`/`_validate_canonical_contract`（826–893）、`export/import_{graph,session,model}_json`（920–1314）、`replay_model_json`（1317）、`_execute_graph`（2878–2945）、`replay_feature_graph`/`replay_graph`（4873–4932）。

### 翻译器（`translator/`）

- `base.py`、`types.py`（`SupportLevel`/`BackendCapabilities`/`TranslationTarget`/`TranslationArtifact`）、`package_units.py`（`read_product_package_translation_units`）、`product_graph.py`（`build_product_graph_view`）、`geometry_signature.py`（GSM 打分）。
- `freecad_translator/`：`capabilities.py`（能力矩阵）、`api.py`、`translator.py`（`_FreeCADCompiler`/`translate_product_package`/表达式→Spreadsheet）、`codegen.py`（`_OP_EXPRESSION_BINDINGS`/`_OP_EXPRESSION_LIMITATIONS`）、`semantic.py`（`build_freecad_semantic_plan`）、`emitters/{features,booleans,transforms}.py`。
- `solidworks_translator/`：`capabilities.py`、`versions.py`、`api.py`、`translator.py`（头 120 行：COM 自动化架构）。
- `fusion360_translator/`：`capabilities.py`、`api.py`、`translator.py`。

### STEP 导出

- `exporter/step.py`（全文：`_LIMITATIONS`、`export_product_package_to_step`、`ProductSTEPExportReport`）。

### 测试（阅读，未执行）

- 未完整阅读本轮相关测试（`test_freecad_translator.py`、`test_solidworks_translator.py`、`test_fusion360_translator.py`、`test_translator_backend_contract.py`）；其结论沿用第三阶段与公共文档（脚本通过 `compile`、真实运行时未测）。本轮未读这些文件的全文。

## 关键结论出处速查

| 结论 | 锚点 |
| --- | --- |
| 阵列会话内展开、会话外才单条记录 | [`patterns.cpp#L68-L109`](../../../SimpleCADAPI/src/cpp/src/ops/features/patterns.cpp#L68-L109) |
| 阵列成员痕迹（tag + geo.pattern） | [`patterns.cpp#L13-L21`](../../../SimpleCADAPI/src/cpp/src/ops/features/patterns.cpp#L13-L21) |
| 运行时几何来自缓存 B-Rep 而非重放 | [`assembly_io.py#L743-L817`](../../../SimpleCADAPI/src/simplecadapi/artifacts/assembly_io.py#L743-L817)、[`part_io.py#L102-L108`](../../../SimpleCADAPI/src/simplecadapi/artifacts/part_io.py#L102-L108) |
| FreeCAD 表达式绑定只覆盖部分 op | [`codegen.py#L64-L152`](../../../SimpleCADAPI/src/simplecadapi/translator/freecad_translator/codegen.py#L64-L152) |
| FreeCAD 草图约束 METADATA_ONLY | [`capabilities.py#L193-L234`](../../../SimpleCADAPI/src/simplecadapi/translator/freecad_translator/capabilities.py#L193-L234) |
| FreeCAD 圆角/倒角按边索引重选 | [`booleans.py#L132-L150`](../../../SimpleCADAPI/src/simplecadapi/translator/freecad_translator/emitters/booleans.py#L132-L150) |
| 扭曲扫掠丢失参数绑定 | [`features.py#L12-L17`](../../../SimpleCADAPI/src/simplecadapi/translator/freecad_translator/emitters/features.py#L12-L17) |
| 变换生成 App::Link 而非原生阵列 | [`transforms.py#L50-L123`](../../../SimpleCADAPI/src/simplecadapi/translator/freecad_translator/emitters/transforms.py#L50-L123) |
| STEP 不重建特征历史、语义编码为 JSON | [`step.py#L44-L47`](../../../SimpleCADAPI/src/simplecadapi/exporter/step.py#L44-L47) |
| SolidWorks 仅支持 2023/2025 | [`versions.py#L6-L22`](../../../SimpleCADAPI/src/simplecadapi/translator/solidworks_translator/versions.py#L6-L22) |
| 目标运行时未验证 | [`translator.py#L864`](../../../SimpleCADAPI/src/simplecadapi/translator/freecad_translator/translator.py#L864) |

## 未覆盖与下一轮

见 [open-questions.md](open-questions.md)。核心缺口：IR-01/IR-02 的最小对照（真实目标 CAD）、倒角/圆角边重选稳定性、表达式/草图约束可编辑覆盖率、重放几何与缓存 B-Rep 的一致性；`fusion360_translator/compiler.py` 与稳定引用设计文档的细节。
