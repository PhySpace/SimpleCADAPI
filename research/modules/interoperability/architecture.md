# 模块架构与职责

## 模块的三个层次

模块 C 覆盖从「运行中几何」到「跨平台可编辑交付物」的整条链路，按职责可分为三层：

```mermaid
flowchart TB
  subgraph L1["表示层：运行中 B-Rep + 记录"]
    BRep["Shape 句柄 / TopoDS_Shape + 语义状态<br/>src/cpp/include/scad/topo/shape.hpp"]
    Graph["OperationGraph + ExpressionGraph + FrameGraph<br/>src/cpp/include/scad/reactive/"]
    Delta["TopoDelta / SemanticDelta<br/>src/cpp/include/scad/topo/delta.hpp"]
  end
  subgraph L2["持久层：定义与包"]
    Def["PartDefinition / AssemblyDefinition<br/>src/simplecadapi/artifacts/"]
    FG["FeatureGraphArtifact（图 + 表达式 + 源码快照）"]
    Snapshot["拓扑快照 + 几何接口指纹<br/>topology_snapshot.py / geometry_interface.py"]
    Pkg[".scadpkg v3<br/>src/simplecadapi/product/packages.py"]
  end
  subgraph L3["交付层：翻译与导出"]
    Replay["Model JSON 重放<br/>recording/serializer.py"]
    Tr["三个 CAD 翻译器<br/>src/simplecadapi/translator/"]
    Step["STEP AP242 导出<br/>exporter/step.py + src/cpp/src/io/"]
  end
  BRep --> Graph
  Graph --> Def
  Def --> FG
  Def --> Snapshot
  Def --> Pkg
  Pkg --> Tr
  Pkg --> Step
  FG --> Replay
  FG --> Tr
```

## 两条并行表示，一个内容寻址体系

模块最核心的设计事实是：一个「可交付产品」同时存在两条表示，且二者都被内容寻址（SHA-256）并互相校验。

| 表示 | 组成 | 消费者 | 源码锚点 |
| --- | --- | --- | --- |
| 已求值 B-Rep + 产品结构 | `Part`/`Assembly` 的值对象；Part 的 `solid_cache.body_ref`（OCCT B-Rep 字节）+ `topology_snapshot_ref`（语义状态） | `materialize_definition`（运行时重建）、STEP 导出、场景投影 | [`assembly_io.py#L743-L817`](../../../SimpleCADAPI/src/simplecadapi/artifacts/assembly_io.py#L743-L817)、[`part_io.py#L102-L108`](../../../SimpleCADAPI/src/simplecadapi/artifacts/part_io.py#L102-L108) |
| 可重放操作图 + 表达式 + 源码 | `FeatureGraphArtifact`（`graph` + `expression_graph`/`tolerance_graph`/`frame_graph` + `semantic_index` + `source_files`） | Model JSON 重放、三个 CAD 翻译器 | [`feature_graph.py#L234-L561`](../../../SimpleCADAPI/src/simplecadapi/artifacts/feature_graph.py#L234-L561) |

关键区别：**运行时几何来自缓存 B-Rep，不是重放特征图**。`read_part_body` 读 `solid_cache_ref` 的 B-Rep 并 `restore_topology_snapshot` 恢复语义状态；特征图只在重放（`replay_feature_graph`）和翻译（`read_product_package_translation_units`）时被重建为 `OperationGraph`。因此「几何源真」是 B-Rep，「意图源真」是操作图，二者靠 `interface_hashes` / 内容哈希互相锚定。

## 表示层职责

- **`Shape`**（`shape.hpp`）：Vertex/Edge/Wire/Face/Shell/Solid/Compound 的值语义句柄（两个 `shared_ptr` 包一个 `TopoDS_Shape` + 共享 `Entity` 语义状态）。语义状态挂 tags、tag bindings、lineage、metadata；`topo_id`（如 `face_3`）仅在单个 root 内稳定。
- **`OperationNode`**（`graph.hpp`）：一次操作的不变记录——`op`、`params`（求值后数值）、`param_exprs`（`{"expr_id": ...}` 叶子）、`inputs`/`bindings`、`context`（工作平面快照）、`output_count`、`semantic_delta`/`topo_delta`、`tags`、`source`、`expressions`/`symbolic`/`frame`。详见 [operation-graph.md](mechanisms/operation-graph.md)。
- **表达式**（`expr.hpp`）：`Var`/`Const`/`Expr` 三节点，内容派生 `expr_id`；`Var` 带单位/公差/编辑器元数据。维度推断在构造时算一次。详见 [expressions-and-design-intent.md](mechanisms/expressions-and-design-intent.md)。
- **增量**（`delta.hpp`）：`TopoDelta` 描述每次操作对子形状的 preserved/modified/generated/deleted 及 origin_role/parent_refs；`SemanticDelta` 描述语义实体（如装配、面）的创建/修改/删除。这是 tag lineage 与稳定引用在改模后传播的依据。

## 持久层职责

- **定义构建**（[`build/definition.py`](../../../SimpleCADAPI/src/simplecadapi/build/definition.py)）：`@part`/`@assemble` 与 notebook 投影统一收敛到 `finish_part_definition` / `finish_assembly_definition`。Part 定义写四个 blob（feature graph、B-Rep body、拓扑快照、可选 material）；装配定义额外有 `definition_refs`、`instances`（含 placement）、`relations`（约束）、`grounded_instance_ids`、`public_connectors`、`solved_snapshot`（求解后的 component placements + 约束报告）。
- **Feature Graph 工件**（`feature_graph.py`）：内容寻址、JSON Schema 校验的封闭 DAG，含 `result_node_ids`（恰好一个）、`external_definitions`（装配引用子定义）、`source_files`（Python 源码快照，`project_relative`/`external` 两种 path_kind）、`semantic_index`。
- **拓扑快照与几何接口**（`topology_snapshot.py` / `geometry_interface.py`）：把「语义状态」与「稳定几何」按归一化几何（量化体积/面积/中心/法线/边界 + 4 轮邻接精化）键控，独立于 BRep 字节与 `topo_id`。这是 SDK 自带的跨版本拓扑匹配机制。详见 [definitions-and-packages.md](mechanisms/definitions-and-packages.md)。
- **`.scadpkg` v3**（`packages.py`）：`package.json` 清单 + 内容寻址 blobs + `occurrences/root.json` + 可选 scene 投影，含完整 decode-and-verify 往返校验。

## 交付层职责

- **Model JSON**（`serializer.py`）：canonical 2.0 seed，含 `canonical_contract`（声明 core/semantic op set 与重放策略）、`graph`、`leaf_ids`、三个子图、`geometry_registry`/`semantic_entity_registry`/`sketch_profile_registry`/`semantic_delta_log`/`topology_delta_log`/`semantic_bindings`。详见 [model-json-and-replay.md](mechanisms/model-json-and-replay.md)。
- **翻译器**（`translator/`）：统一 `BaseTranslator` 契约 + 静态 `BackendCapabilities`（`NATIVE`/`EMULATED`/`METADATA_ONLY`/`UNSUPPORTED` 四级）。输入是「已验证 `.scadpkg` 闭包」，`build_product_graph_view` 把多定义图命名空间合并为一张图。FreeCAD 走原生 `Part::*` 特征 + Spreadsheet 表达式；SolidWorks 走 COM 自动化；Fusion 走 Fusion API/TemporaryBRep。详见 [translators.md](mechanisms/translators.md)。
- **STEP**（`step.py` + `step_assembly.cpp`）：从 `materialize_definition` 得到运行时 `Part`/`Assembly`，经 XCAF/STEPCAF 写 AP242，产品结构与材质走原生 XCAF，语义数据编码为 AP242 descriptive property JSON。详见 [step-export.md](mechanisms/step-export.md)。

## 与其它模块的关系

- **Runtime（模块 B）**：`GraphSession` 在 cell 求值时挂接录制，产出 `OperationGraph`；本模块消费它做定义/包/翻译。见 [`../../architecture/module-relationships.md`](../../architecture/module-relationships.md) 的「两张图，不是一个运行时」。
- **编辑器（模块 D）**：预览/拾取消费的是 B-Rep 离散网格 + 拓扑映射，与本模块的 STEP/翻译是独立支路；稳定引用 `ElementRef` 依赖本模块的 `TopoDelta`/lineage。
- **几何处理 / 建模验证**：`geometry_interface.py` 的指纹同时被 `interface_hashes` 与验证流程复用（issue #87 指纹漂移修复的锚点）。
