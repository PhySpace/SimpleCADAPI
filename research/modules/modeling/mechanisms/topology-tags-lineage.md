# 机制：拓扑句柄、标签与 lineage（历史→delta→标签投影）

## 它解决什么

参数化建模的核心难题：改一个参数后，「之前选中的那条边/那张面」还在哪？标签（tag）和稳定引用（ElementRef）要在布尔、圆角、阵列、平移等操作后仍能定位同一实体。本机制覆盖三层——惰性拓扑表示（谁持有实体、id 怎么定）、标签数据模型（tag 是什么、怎么传播）、tracking/finalize（OCCT 历史如何变成可追踪的 TopoDelta 并投影成标签）。

## 1. 惰性拓扑（`topo/shape.*`、`topo/registry.cpp`）

- `Shape`（[`shape.hpp:219-221`](../../../SimpleCADAPI/src/cpp/include/scad/topo/shape.hpp#L219-L221)）= 句柄自己的 `TopoDS_Shape`（保朝向/位置）+ `shared_ptr<Entity>` + `shared_ptr<Registry>`；`Vertex/Edge/Wire/Face/Shell/Solid/Compound` 只加行为不加数据。
- `Registry`（per-root）持有 `root_`、按 Kind 分表、祖先缓存、原子 `revision_`。`Registry::acquire` 首次使用时按 `TopExp_Explorer` 顺序建索引，`topo_id` 由**位置**编号（`registry.cpp:133-157`），与访问顺序无关。
- 惰性：构造 `Solid` 是 O(1)；`Solid::faces()` 等枚举时才产生子实体，且同一 root 下反复取同一面返回同一 `Entity`（`topology.cpp:300-305`）——所以一个句柄设的标签，所有句柄可见（`shape.cpp:66-68`）。
- `SemanticState` 首次写才分配（`internal.hpp:26-27`「大多数实体从不被打标签」），存 bindings/lineage/graph_node/metadata/runtime。`Shape::semantic_revision()` 读 `Registry::revision`，供编辑器内存缓存检测原地修改（见 [runtime-cell-cache](runtime-cell-cache.md)）。

## 2. 标签数据模型（`topo/tagging.hpp`，Schema "Semantic Binding 1.0"）

- 核心是 `TagBinding`（[`tagging.hpp:123-142`](../../../SimpleCADAPI/src/cpp/include/scad/topo/tagging.hpp#L123-L142)）：interned `tag`、128-bit `BindingId`、`TagBindingPolicy`（producer/scope/target/propagation/schema_version）、`TagEvidence`、attachment/certainty/lifecycle。
- 枚举族（`tagging.hpp:29-45`）：`TagScope{Local,Inherited,Effective,Lineage}`、`TopologyPropagation{Local,Downward}`、`LineagePolicy{None,Continuation,ContinuationFragment,Explicit}`、`LineageDerivation{Continuation,Fragment,Merge,Intersection,Boundary,Replacement}`、`TagProducerKind{UserOperation,AutoRule,ImportedSidecar,LegacyImport}`、`TagTargetKind{SelectionQuery,ScopeRoot,ExplicitRefs,LegacyEffective}`、`TagCertainty{Asserted,Proven}`、`TagLifecycle{Assertion,Recompute,Snapshot}`。
- 工厂（[`tag_factories.cpp`](../../../SimpleCADAPI/src/cpp/src/topo/tag_factories.cpp)）：`user_tag_binding`（Asserted/Assertion）、`internal_tag_binding`（AutoRule/Proven）、`operation_role_tag_binding`（`simplecad.operation_output_role`，Proven/Recompute，确定性 id）、`projected_tag_binding`（`simplecad.feature_source_tag_projection`）、`legacy_tag_binding`。`lineage_policy_allows` 决定某 derivation 能否被策略承认（`:389-409`）。

## 3. TopoDelta 与 tracking（`topo/delta.*`、`semantic/tracking_*`）

- `TopoDelta`（[`delta.hpp:60-65`](../../../SimpleCADAPI/src/cpp/include/scad/topo/delta.hpp#L60-L65)）：`preserved/modified/generated/deleted/section_edges` + `entries`（`TopoEntry{ref,event,origin_role,parent_refs,metadata}`）+ `roles`（kernel 角色证据）。`TopoEvent{Preserved,Modified,Generated,Deleted}`。`SemanticDelta` 记录 `created/modified/deleted`。
- `query_history`（[`tracking_core.cpp:129-198`](../../../SimpleCADAPI/src/cpp/src/semantic/tracking_core.cpp#L129-L198)）：对每个输入子形状，据 OCCT 历史（`BRepBuilderAPI_MakeShape::IsDeleted/Modified/Generated` 或 `BRepTools_History`）判定 Deleted/Preserved/Modified/Generated，含 derivation 与结果角色。
- 每个操作族一个 tracker：`tracking_sweeps.cpp`（拉伸：profile 边 → generated 侧面，cap 角色）、`tracking_booleans.cpp`（布尔：body/tool 面级投影 + section edges + union 的 merge 推导）、`tracking_primitives.cpp`、`tracking_blends/lofts/modify/transforms`。拉伸/布尔把 `project_source_tags=true`，把源实体作为 `parent_refs` 记下，供标签投影用。

## 4. finalize 与标签投影（`semantic/finalize.cpp`、`semantic/autotag.cpp`、`semantic/role_tags.cpp`）

`finalize_tracked_shape`（[`finalize.cpp:315-331`](../../../SimpleCADAPI/src/cpp/src/semantic/finalize.cpp#L315-L331)）顺序：验证角色 → 投影 tracking → attach track 摘要 → 录制（带 delta）→ 应用角色/结果/前缀标签。

- **角色标签**：`role_tags.cpp` 的 `operation_output_roles` 读 `_OPERATION_OUTPUT_ROLE_CARDINALITY` 表（box 六面等）；`validate_operation_output_roles` 要求每个请求角色有唯一 delta 角色证据，否则 `SemanticCapabilityError`。
- **标签投影**：`autotag.cpp` 的 `apply_tracking_tags` 建 `TopologyIndex`，`tag_result_faces/edges` 为每个结果面/边写 `<kind>.<role>` 绑定 + track 载荷 + lineage coverage；`project_source_bindings`（`:346-417`）为源用户标签创建 `projected_tag_binding`（跳过 graph-borne 绑定，其延续由 recorded tag view 承担）。
- **lineage 继承**：`attach_lineage_from_source`（`finalize.cpp:398-433`）按 `lineage_policy_allows` 决定源标签是否延续，计算最弱 coverage；`merge_topo_deltas`（`:446-514`）合成多步 delta，避免中间节点切断父链。

## 5. 读回（`topo/shape_tags.cpp`）

`list_tag_bindings/list_tags/has_tag` 支持 `Local/Inherited/Effective/Lineage` 四个 scope；`Lineage` 由「存储的 witness」+ reactive 层装的 `history_lineage_witnesses` provider（即 tag view，见 [operation-graph-and-recompute](operation-graph-and-recompute.md)）提供；`explain_tag`（`:522-568`）返回 binding/producer/attachment/topology_path/lineage 全链，供「标签在哪断了、为什么」诊断。

## 与其它机制的关系

- 稳定引用 `ElementRef` 正是「走 recorded history（TopoDelta）定位实体」的消费者，见 [operation-graph-and-recompute](operation-graph-and-recompute.md)。
- 设计依据见 [`stable-refs-design.md`](../../../SimpleCADAPI/design-docs/stable-refs-design.md)（tag 是历史之上的视图、anchor 命名出生地、ok/split/merged/lost 状态机）。
