# 定义、Feature Graph 工件、拓扑快照与 .scadpkg

## 它解决什么问题

运行时的 `Part`/`Assembly` 是活的、可变的；交付需要「封闭、内容寻址、可独立校验、可解包重放」的持久形态。SimpleCADAPI 用一套分层的封闭工件解决：**定义**（Definition）描述一个 Part/Assembly 的接口与身份，**Feature Graph 工件**承载可重放的图，**拓扑快照**承载语义状态，**`.scadpkg`** 把它们连同 blobs 收成一个可校验闭包。

## 定义（Definition）

### PartDefinition（单实体）

`src/simplecadapi/artifacts/part_definition.py#L91-L341`。字段：`definition_id`、`revision`、`tolerance_profile`、`generator`（simplecadapi/ocp/python_abi/platform_tag/semantic_registry_version 版本指纹）、三个 blob ref（`feature_graph_ref`、`solid_cache_ref`、`topology_snapshot_ref`）、`connectors`、`material_ref?`、`file_inputs`、`interface_hashes`、`metadata`、`appearance?`。`units` 固定 `mm`，`definition_kind = "single_solid"`，`profile = "simplecad-part-definition-2"`。

- `solid_cache.body_ref` 是「已求值 Solid 的 B-Rep」；`topology_snapshot_ref` 是该 Solid 的语义状态。
- `interface_hashes = {geometry, connectors, bindings, material}`；`geometry` = `geometry_interface_fingerprint`（见下）。

### AssemblyDefinition（装配外部引用）

`src/simplecadapi/artifacts/assembly_definition.py#L29-L336`。字段：`definition_refs`（子定义 `PartRef`）、`instances`（`PartInstance{instance_id, definition_id, name, placement}`）、`relations`（约束，含 `connector_a/connector_b` 的 `component_id`/`connector_id`）、`grounded_instance_ids`、`public_connectors`、`interface_hashes`、`feature_graph_ref`、`solved_snapshot?`。装配不拥有实体 B-Rep（只有特征图），其几何来自子定义的 B-Rep 与 `instances[].placement`。

## Feature Graph 工件

`src/simplecadapi/artifacts/feature_graph.py`：`profile = "simplecad-feature-graph-1"`，media type `application/vnd.simplecad.feature-graph+zip`，manifest 名 `feature-graph.json`，schema 校验用 `Draft202012Validator`。

`FeatureGraphArtifact`（`#L234-L561`）的约束：`owner_definition_kind ∈ {single_solid, assembly}`；`graph.graph_id == owner_definition_id`；`result_node_ids` 恰好一个且存在于图中；`external_definitions`（装配引用子定义，Part 图禁止）唯一且排序；`source_files`（`SourceFileSnapshot`）内容寻址（`uri = sources/sha256/<hash>.py`）、`path_kind ∈ {project_relative, external}`；blob 集合与 source 记录一致；`content_hash` 自洽。

`capture_feature_graph`（`#L643-L753`）冻结一次 session：`session.graph.to_dict()` + 每个节点的 `source` 经 `finalize_source`/`canonical_source_payload` 归一化、读取源码字节、计算 `source_file_id`/`content_hash`/`uri`，再汇 `expression_graph`/`tolerance_graph`/`frame_graph`/`semantic_index`。

## 拓扑快照与几何接口指纹

- **几何接口描述符**（`geometry_interface.py#L187-L274`）：遍历无关的几何描述，用**量化**（`_q` 把值除以 tolerance 再取整）消除 BRep 往返噪声——这是 issue #87（指纹漂移）修复的量化边界。描述符含 `bounds/volume/surface_area/centroid/body_face_edge_vertex_count` 与每个实体的 `label`（face 的面积/中心/法线/边界，edge 的长度/端点，vertex 坐标）+ 4 轮邻接精化哈希（Weisfeiler-Lehman 式），使指纹对拓扑连通性敏感。tolerance profiles：`simplecad-default 1e-7` / `strict 1e-9` / `coarse 1e-6`。
- **拓扑快照**（`topology_snapshot.py#L359-L418`，`profile = "ocp-stable-topology-4"`）：`capture_topology_snapshot` 按归一化几何键控，逐实体记录 `{kind, topo_id, geometry_hash, feature_output, tags, tag_bindings, tag_lineage, metadata, incident_face_ids, incident_edge_ids}`，另有 `name_index`。`restore_topology_snapshot`（`#L586+`）把语义状态装回从 B-Rep 读出的 Solid；`validate_connector_entity_bindings` 校验连接器几何绑定仍命中。

这两者共同构成 SDK 的「跨版本拓扑匹配」：语义状态按稳定几何键控，而不是按 `topo_id` 或 BRep 字节，因此同一几何在重写/往返后仍能重匹配。

## .scadpkg v3

`src/simplecadapi/product/packages.py`：`PRODUCT_PACKAGE_SCHEMA_VERSION = "3.0"`，manifest `package.json`。

- **blob 角色**（`#L175-L183`）：Part → `feature_graph_ref`（`features/`）、`solid_cache.body_ref`（`body/`）、`topology_snapshot_ref`（`topology/`）、`material_ref`（`material/`，可选）；Assembly → 仅 `feature_graph_ref`。
- **闭包**：`_definition_closure`（`#L218-L243`）按 definition_id 收齐可达定义；`_BlobStore` 内容寻址收 blobs（archive blob 的成员也逐条声明）。
- **清单**（`#L412-L421`）：`schema_version`、`artifact_kind`、`root`、`definitions`（path 排序）、`blobs`（hash 排序）、`occurrence_graph`（`occurrences/root.json`）、`projections.scene?`、`content_hash`。
- **校验**：`build_product_package` 默认做完整 decode-and-verify 往返（`validate_product_package` → `_decode_package`），校验 manifest 自洽、definition/blob 身份、occurrence graph 与定义闭包一致、无未引用定义等。加载侧（`read_product_package`）总是校验。

## 定义构建

`src/simplecadapi/build/definition.py`：

- `finish_part_definition`（`#L266-L298`）：`session.capture_result(part)` → 校验恰好一个结果 → `capture_feature_graph` → `_part_definition`（写 feature graph、B-Rep body、拓扑快照、material，算 `interface_hashes`，`validate_connector_entity_bindings`）→ `PartBuildResult`。
- `finish_assembly_definition`（`#L543-L612`）：在 `suspend_graph_recording` 下 `solve_assembly_constraints(raw, strict=True)`，再在 session 内记录 `evaluate_assembly_definition` 节点（含 `solved_snapshot`），`capture_feature_graph` 带 `external_definitions`，产出 `AssemblyDefinition`（`solved_snapshot` 存 component placements + `constraint_report`）。

## 运行时重建：缓存 vs 重放

`materialize_definition`（`assembly_io.py#L743-L817`）——**关键事实**：Part 的运行时几何来自 `take_validated_part_body` 或 `read_part_body`（读 `solid_cache.body_ref` 的 B-Rep + `restore_topology_snapshot`），**不重放特征图**；装配递归 materialize 子定义、按 `instances[].placement` 组装、`_apply_verified_snapshot` 恢复求解结果（若无则重解）。特征图在此只被加载与校验，供后续 `replay`/翻译单独使用。
