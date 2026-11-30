# Model JSON 与重放

## 它解决什么问题

`.scadpkg` 是「产品闭包」，但需要一个**更轻、面向图重放**的交换形态，让 SDK 或翻译器能脱离 notebook 重建几何。Model JSON（canonical 2.0 seed）就是这个形态：它只含图 + 表达式 + 元数据注册表，不含 B-Rep 字节。

## Model JSON 结构

`src/simplecadapi/recording/serializer.py`。常量：`MODEL_SCHEMA_VERSION = "2.0"`、`CANONICAL_CONTRACT_VERSION = "2.1"`、`GRAPH_SCHEMA_VERSION = "2.0"`。

`export_model_json`（`#L1061-L1206`）产出：

| 字段 | 含义 |
| --- | --- |
| `schema_version` | `"2.0"` |
| `canonical_contract` | `contract_version`、`graph_roles`、`replay_policy`（preferred graph、strict 默认、permissive 显式）、`core_op_set`、`semantic_op_set`、`selection_ref_schema` |
| `graph` | `OperationGraph.to_dict()` |
| `leaf_ids` | 显式结果集（否则图叶子节点） |
| `expression_graph` / `tolerance_graph` / `frame_graph` | 三个子图 |
| `geometry_registry` / `semantic_entity_registry` / `sketch_profile_registry` / `semantic_delta_log` / `topology_delta_log` / `semantic_bindings` | 语义索引（见 [expressions-and-design-intent.md](expressions-and-design-intent.md)） |

`canonical_contract` 是兼容性契约：`_validate_canonical_contract`（`#L865-L893`）校验 contract 与版本一致，返回允许的 op set；`_assert_graph_is_canonical` 拒绝图中的非规范操作。2.0 的 `{"contract_version":"2.0"}` 或旧版 core_op_set 布局被单独兼容（op 重命名前的历史布局）。

`export_session_json`（`#L934-L950`）是更简的 session 形态（graph + 三子图 + result_node_ids + has_explicit_results）；`import_model_json`/`import_session_json` 是其反过程。注意：公开导出测试锚定的是 `serializer.py` 的入口（见 [`../../opportunities/interoperability.md`](../../../opportunities/interoperability.md) 的 Model JSON 行）。

## 重放执行器

`_execute_graph`（`#L2878-L2945`）：

1. `_frame_ordered` 排拓扑序，`_ReplayContext`（strict 开关）。
2. `suspend_graph_recording()` 内逐节点执行：`_context_workplane` 恢复工作平面坐标系 → `_input_outputs`/`_ordered_input_shapes` 取上游输出 → 按 `op` 分发到工厂（原语/布尔/草图约束/选择/产品/装配…，`_OP_REGISTRY` 与 `_SKETCH_CONSTRAINT_KIND_BY_OP`）。
3. `_store_outputs` 校验输出数（strict）、`attach_graph_node` 绑定结果节点；strict 下 `_validate_replayed_topology_roles` 校验重放拓扑角色与记录增量一致。
4. `reference_definition` 节点从 `external_definitions` 解析已翻译/已重放的依赖结果。

`replay_feature_graph`（`#L4873-L4915`）：把 `FeatureGraphArtifact` 的 `graph` 反序列化、按 `result_node_ids` 执行，`external_definitions` 用 `materialize_definition` 物化子定义后注入。`replay_model_json`（`#L1317-L1351`）先 `import_model_json` 再 `_execute_graph`。

## 边界

- Model JSON **不含 B-Rep 缓存**——重放是重新执行操作图，几何由 OCCT 重新求值，可能与原始 `solid_cache` 在数值上有微小差异（尽管项目用 `_validate_replayed_topology_roles` 等做一致性校验）。
- Model JSON 也**不等于**「运行任意 notebook Python」：它只含规范低层操作图，不承载任意 Python 副作用。
- `replay_policy.default_mode = "strict"`、`permissive_mode = "explicit_opt_in"`：默认重放严格校验输出数与拓扑角色，宽松模式需显式开启。

详见公共文档 [`../../architecture/data-flow.md`](../../../architecture/data-flow.md) 与 [`../../opportunities/interoperability.md`](../../../opportunities/interoperability.md)。
