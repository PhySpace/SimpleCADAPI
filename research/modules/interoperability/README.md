# 模块 C：CAD 数据表示与跨平台可编辑性 — 研究索引

**本目录**：`research/modules/interoperability/`，SimpleCADAPI 四模块分组调研中的模块 C。只维护本目录，不修改 `research/` 公共文档与其他会话的 `modules/agent/`、`modules/editor/`。

**源码基线**：Git `master` / `389d430667679d5fda3188956b023542aa4237f2`（`## master...origin/master`，无未提交变更）。源码位于同级 `../../../SimpleCADAPI/`，本目录通过相对链接指向它。

**模块边界**（依源码实际结构划定，非机械逐项）：
- 运行中 B-Rep 几何与拓扑表示（`scad::Shape` 句柄 + OCCT `TopoDS_Shape` + 语义状态）。
- CAD 操作图（`OperationGraph`/`OperationNode`）、表达式图（`ExpressionGraph`）、帧图（`FrameGraph`）、拓扑/语义增量（`TopoDelta`/`SemanticDelta`）。
- 建模操作、参数表达式、设计意图（tags/lineage/source）与拓扑历史的记录机制。
- 持久化定义与包：`PartDefinition` / `AssemblyDefinition`、`FeatureGraphArtifact`、拓扑快照、几何接口指纹、`.scadpkg` v3。
- Model JSON（canonical 2.0 seed）与重放。
- STEP AP242 导出（XCAF/STEPCAF）。
- FreeCAD / SolidWorks / Fusion 360 三个翻译器与能力模型。

## 一句话结论

SimpleCADAPI 为「可编辑模型」维护了**两条并行、内容寻址、互相校验的表示**：一条是**已求值的 B-Rep + 产品结构**（Part/Assembly + 缓存的 `.brep` + 拓扑快照，供 `materialize_definition` 与 STEP 导出直接使用），另一条是**可重放/可翻译的操作图 + 表达式图 + 源码快照**（供 `.scadpkg` 重放与三个 CAD 翻译器重建）。跨平台可编辑性取决于后一条表示「在目标 CAD 中能保留多少原生、可重算的特征与参数依赖」：FreeCAD 后端把大多数几何操作映射为原生 `Part::*` 特征并用 Spreadsheet 承载表达式，但**阵列/孔阵意图在录制时就被展开成逐副本平移/旋转**（IR-01）、**草图约束与装配约束被降级为元数据**；SolidWorks/Fusion 的几何操作整体是 `EMULATED`、产品语义是 `METADATA_ONLY`；STEP 导出明确不重建特征历史。这些边界正是 IR-01/IR-02 的根因。

## 文档地图

| 文档 | 回答的问题 |
| --- | --- |
| [architecture.md](architecture.md) | 模块由哪些层组成、每层职责、两条表示如何分流到重放/翻译/导出 |
| [mechanisms/operation-graph.md](mechanisms/operation-graph.md) | `OperationNode`/`OperationGraph` 的数据结构、节点类型、依赖与序列化 |
| [mechanisms/expressions-and-design-intent.md](mechanisms/expressions-and-design-intent.md) | 参数表达式、Var/Const/Expr、帧图、TopoDelta/SemanticDelta、semantic_index 如何记录设计意图 |
| [mechanisms/definitions-and-packages.md](mechanisms/definitions-and-packages.md) | PartDefinition/AssemblyDefinition、Feature Graph 工件、拓扑快照、几何接口指纹、`.scadpkg` v3 闭包 |
| [mechanisms/model-json-and-replay.md](mechanisms/model-json-and-replay.md) | Model JSON 结构、canonical contract、重放执行器、`replay_feature_graph` |
| [mechanisms/translators.md](mechanisms/translators.md) | 翻译器基类、能力模型（NATIVE/EMULATED/METADATA_ONLY）、三后端实现与表达式绑定 |
| [mechanisms/step-export.md](mechanisms/step-export.md) | STEP AP242 导出：XCAF/STEPCAF、产品结构、材质、元数据 JSON 属性、特征历史边界 |
| [cases/flange-radial-pattern.md](cases/flange-radial-pattern.md) | 孔阵意图在录制→图中展开的完整调用链（IR-01 案例） |
| [problems/README.md](problems/README.md) | **第二轮**：结构化问题索引（P1–P5）与统一字段 |
| [problems/p1-composite-feature-semantics.md](problems/p1-composite-feature-semantics.md) | 复合特征（阵列）语义保持：丢失环节、改善路径 A/B |
| [problems/p2-parameter-expression-and-sketch.md](problems/p2-parameter-expression-and-sketch.md) | 参数表达式与草图约束可编辑性 + 特征×参数×后端对照表 |
| [problems/p3-cross-platform-rebuild-verification.md](problems/p3-cross-platform-rebuild-verification.md) | 跨平台重建保真：五级成功阶梯与验证缺口 |
| [problems/p4-topology-matching-and-downstream.md](problems/p4-topology-matching-and-downstream.md) | 下游特征（圆角/倒角）拓扑匹配的多级回退与边界 |
| [problems/p5-other-representation-gaps.md](problems/p5-other-representation-gaps.md) | 重放/缓存一致性、装配约束跨平台、特征依赖、CADIR 论文边界 |
| [findings.md](findings.md) | 第一轮对 IR-01/IR-02 的深化 + 线索（F1–F6） |
| [open-questions.md](open-questions.md) | 尚未厘清、下一轮值得查的问题 |
| [research-log.md](research-log.md) | 调研记录、源码基线、阅读范围与证据层级 |

## 与公共文档的关系

高层数据结构与数据流已在 [`../../architecture/data-flow.md`](../../architecture/data-flow.md)、[`../../architecture/module-relationships.md`](../../architecture/module-relationships.md)、[`../../overview/capabilities.md`](../../overview/capabilities.md) 覆盖；本目录只深入模块 C 的实现细节、调用链与新发现，重复处用相对链接指向公共文档，不重述。本模块直接承接的两个候选问题：`IR-01`（[`../../opportunities/interoperability.md#ir-01`](../../opportunities/interoperability.md)）与 `IR-02`（[`../../opportunities/interoperability.md#ir-02`](../../opportunities/interoperability.md)）。

## 关键源码锚点（速查）

- 操作图：`src/cpp/include/scad/reactive/graph.hpp`；表达式：`src/cpp/include/scad/reactive/expr.hpp`、`expr_graph.hpp`；增量：`src/cpp/include/scad/topo/delta.hpp`；形状：`src/cpp/include/scad/topo/shape.hpp`
- 产品结构：`src/cpp/include/scad/product/{part,assembly,placement,constraint}.hpp`
- 定义与工件：`src/simplecadapi/artifacts/{part_definition,assembly_definition,feature_graph,topology_snapshot,geometry_interface,references,canonical}.py`
- 包：`src/simplecadapi/product/packages.py`；定义构建：`src/simplecadapi/build/definition.py`
- Model JSON 与重放：`src/simplecadapi/recording/serializer.py`
- 翻译器：`src/simplecadapi/translator/`（`base.py`、`types.py`、`package_units.py`、`product_graph.py`、`geometry_signature.py` 与三个后端目录）
- STEP：`src/simplecadapi/exporter/step.py`、`src/cpp/src/io/{step_assembly,exchange_step}.cpp`
- 阵列展开：`src/cpp/src/ops/features/patterns.cpp`

## 进度与下一轮

- 第一轮：整体机制调研完成（架构、六篇 mechanisms、一个案例、findings/open-questions/research-log）。
- 第二轮：围绕特征语义保持与跨平台可编辑性，产出 `problems/` 下 P1–P5 五个结构化问题（复合特征语义、参数表达式与草图约束、跨平台重建验证、拓扑匹配稳定性、其他表示缺口）。本轮纯静态阅读，未运行复现（本地无 FreeCAD/SolidWorks/Fusion，CADIR 论文不可达）。
- 下一轮由用户根据 P1–P5 决定是否进入「最小验证/实施」阶段，本模块不擅自推进。
