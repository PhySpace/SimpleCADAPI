# CAD 操作图：数据结构、节点类型与依赖

## 它解决什么问题

运行时需要把「一段 Python 建模代码」变成「可重放、可翻译、可做稳定引用的记录」，而 Python cell 依赖图（marimo）不能表达几何层面的意图：它只知道「cell A 读了 cell B 的名字」，不知道「这个 solid 是这个圆柱通过这个布尔切出来的」。操作图（`OperationGraph`）因此记录每次几何操作的**输入、参数、表达式来源、工作平面上下文、拓扑增量与源码位置**，作为与运行中 B-Rep 平行的「意图源真」。

## 数据结构

### OperationNode

`src/cpp/include/scad/reactive/graph.hpp`（C++ 是 `simplecadapi/topology/model.py` 的移植）：

```cpp
struct OperationNode {
  std::string node_id;
  std::string op;                          // 如 "make_box_rsolid" / "make_cut_rsolid"
  Value params = Value::object();          // 求值后的数值（规范单位）
  Value param_exprs = Value::object();     // 同嵌套，符号位置放 {"expr_id": ...}
  std::vector<NodePtr> inputs;             // 去重后的上游节点（首次使用序）
  std::vector<InputBinding> bindings;      // 每次调用序（一个节点可喂多个槽）
  std::optional<Value> context;            // 工作平面快照
  int output_count = 1;
  std::optional<SemanticDelta> semantic_delta;
  std::optional<TopoDelta> topo_delta;
  std::set<std::string> tags;
  std::string graph_id;
  std::optional<Value> source;             // 源码位置/赋值目标/callsite
  // 以下随节点携带但不参与身份比较：
  std::vector<ScalarPtr> expressions;      // param_exprs 引用的表达式
  SymbolicParams symbolic;                 // path -> scalar：让节点可响应
  std::optional<FrameNode> frame;
  std::optional<std::pair<int64_t,int64_t>> source_index; // 选择在源子形状中的位置，不序列化
};
```

- `InputBinding`（`graph.hpp#L36-L43`）：`{node_id, output_slot, role}`；`node_id` 为空表示「录制未产生的常量输入」（如导入形状）。
- 节点共享（`std::shared_ptr<const OperationNode>`），图是值语义容器。
- 身份比较 `same_node_content` 是「浅」比较：身份字段相等 + 输入 id 同序；`expressions/symbolic/frame/source_index` 不参与。

### OperationGraph

`graph.hpp#L113-L174`：`add_node` 接线、`adopt` 归并、`upstream_nodes`/`downstream_nodes`、`root_nodes`/`leaf_nodes`、`is_dag`、`topological_order`（Kahn 排序）、`to_value`/`to_json`/`from_value`。`kGraphSchemaVersion = "2.0"`。

序列化 payload 含 `graph_id`、`nodes`（每个节点的 op/params/param_exprs/inputs/bindings/context/tags/source/topo_delta/semantic_delta）与 `edges`。`from_value` 恢复节点及其拓扑/语义增量（供稳定引用与 tag 视图在恢复 cell 后读取），并可传入 `ExpressionGraph`/`FrameGraph` 查表恢复表达式与帧。

## 表达式图与帧图

- `ExpressionGraph`（`expr_graph.hpp#L20-L42`）：按 `expr_id` 注册表达式 DAG 节点；`to_value`/`from_value` 输出 `{"nodes":[...]}`（操作数先于使用节点）。`canonicalize_params` 把 `params` + `symbolic` 拆成 `numeric`（全 float）与 `exprs`（符号位置放 `{"expr_id":...}`）两份视图。
- `FrameGraph`：记录工作平面/坐标系帧，供重放与翻译恢复 `context` 中的坐标系。

## 拓扑与语义增量

`src/cpp/include/scad/topo/delta.hpp`：

- `TopoEvent ∈ {Preserved, Modified, Generated, Deleted}`。
- `TopoRef` = `{graph_id, node_id, output_slot, kind, topo_id}`（录制时 `pending`，由 recorder 绑定）。
- `TopoEntry` = `{ref, event, origin_role, parent_refs, metadata}`；`TopoRoleEntry` 是内核给出的输出角色（如 `extrude.first_cap`）。
- `TopoDelta` = `{preserved, modified, generated, deleted, section_edges, entries, roles, raw_event}`。
- `SemanticDelta` = `{created, modified, deleted}`（引用语义实体，如装配的 `Assembly` 实体）。

这些增量是 tag lineage 与稳定引用（`ElementRef`）在改模后传播的依据，也是 `semantic_index` 中 `topology_delta_log`/`semantic_delta_log` 的来源。

## 与 Python cell 依赖图的区别

见 [`../../architecture/module-relationships.md`](../../../architecture/module-relationships.md)「两张图，不是一个运行时」。操作图是几何操作的 DAG，节点是录制到的操作，边是输入引用；cell 依赖图是 marimo cell 的 DAG，节点是 cell。二者生命周期不同：操作图随 `GraphSession` 挂接在 cell 求值中，cell 恢复缓存时也要恢复对应节点。

## 与重放/翻译的衔接

- 重放：`replay_graph`/`replay_feature_graph` 读图 → `_execute_graph` 拓扑序逐节点重建。见 [model-json-and-replay.md](model-json-and-replay.md)。
- 翻译：`read_product_package_translation_units` 把每个定义的 Feature Graph 反序列化为 `OperationGraph`；`build_product_graph_view` 再把多定义图按依赖序合并成一张命名空间图。见 [translators.md](translators.md)。

## 关键事实

- 操作图只允许「规范操作集」：`CANONICAL_OP_SET = CANONICAL_CORE_OP_SET ∪ CANONICAL_SEMANTIC_OP_SET`（`serializer.py#L590-L801`）。语义集目前只有一个 `apply_tag_rselection`。Model JSON 的 `canonical_contract` 声明当前 contract 版本（`2.1`）及其 core/semantic op set，重放据此拒绝非规范操作。
- `OperationNode.source` 携带源码位置，但进入持久定义时要经 `finalize_source`/`canonical_source_payload` 归一化（`local_path` 之类的运行时路径不能进 durable graph），源码字节另存为 `SourceFileSnapshot`（见 [definitions-and-packages.md](definitions-and-packages.md)）。
