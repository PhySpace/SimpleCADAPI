# P01：拾取写回不绑定装配实例

- **类别**：几何交互
- **合流自**：ED-01、F-01、F-02（[findings.md](../../findings.md)）
- **验证状态**：源码确认 + 无头 SDK 实测确认（`probes/round2-headless.py` T1/T2）

## 1. 现有机制

拾取在浏览器里区分「实例」靠 `node_id`（`node/<root>/<component_id>/…`），区分「实体」靠 `entity_id`（`entity/<definition>/<kind>/<topo>`）。写回 notebook 时（[selection.py:84-111](../../../../../SimpleCADAPI/src/simplecadapi/editor/selection.py#L84-L111)）：

- `face/edge/solid/vertex` → 几何 QL（`scad.ql.<kind>().where(…).exactly(1)`），`entity_id` 只用于前端区分，`node_id` 只落进 `# (…, node <node_id>)` 注释。
- `component` → `repr(node_id)` 字符串字面量，既非 QL 也非引用。

两条「更稳定」的机制同样不绑实例：

- `ElementRef`（`scad.ref`）按**特征/操作历史**解析，`occurrence` 是「特征内同名 op 的第几次」，不是装配 occurrence；`_FACTORY = {face,edge,solid,vertex}` 无 component（[ref.py:140-372](../../../../../SimpleCADAPI/src/simplecadapi/ref.py#L140-L372)、[features.py:1033](../../../../../SimpleCADAPI/src/simplecadapi/editor/features.py#L1033)）。
- QL 的 `Scope` 是单个 `Shape` 或 `[Shape]`，`resolve(solid)` 只能对单个实体（solid/compound）枚举子形状，**无 occurrence 概念**（[scope.hpp:16-33](../../../../../SimpleCADAPI/src/cpp/include/scad/ql/scope.hpp#L16-L33)）。

## 2. 源码依据

- 实体命名定义级：`encode_preview` 用 `entity/<definition>/<kind>/<topo>` 前缀，同一 part_key 的所有节点共享（[preview.py:431-452](../../../../../SimpleCADAPI/src/simplecadapi/scene/preview.py#L431-L452)）。
- 节点命名实例级：`node_id = node/<root>/<component_id>/…`（[preview.py:286-309](../../../../../SimpleCADAPI/src/simplecadapi/scene/preview.py#L286-L309)）。
- `entity_info` 返回的 `centroid/area` 是 solid 局部系毫米值（[preview.py:557-575](../../../../../SimpleCADAPI/src/simplecadapi/scene/preview.py#L557-L575)）。
- 唯一 occurrence-aware 的是连接器：`resolve_connector` / `resolve_item_connector_placement`，`make_connector_ref_rconnectorref` 自述「Reference a connector through a component instance」——它是**装配配合**用的，未接入选择写回（[resolve.hpp:12-23](../../../../../SimpleCADAPI/src/cpp/include/scad/product/resolve.hpp#L12-L23)）。

## 3. 触发场景

装配里有左、右两个相同支架（同一定义放两次）。用户点右件孔壁，想针对「这一个安装位置」检查/测量/加约束。Agent 读到 `selected_face = scad.ql.faces().where(几何).exactly(1)`，无法知道用户指的是左件还是右件。

## 4. 实际表现（无头实测）

`probes/round2-headless.py` T1/T2：

```
part P (box 10×10×10)，Assembly A 放两次：c0@(0,0,0)、c1@(50,0,0)
compile_preview(A):
  node_id = node/A/c0   part_key = 4ba1a94d...  def = P
  node_id = node/A/c1   part_key = 4ba1a94d...  def = P
sample face entity_ids: entity/P/face/face_0, entity/P/face/face_1, ...
QL from +X face: scad.ql.faces().where(geom.type==PLANE, center.x∈[4.9,5.1], …).exactly(1)
resolves against solid -> 1 face (center (5,0,5))
```

结论：两个实例共享 `part_key` 与 `entity_id`，只有 `node_id` 不同；QL 只能对 solid 解析，无法表达「c1 上的那个面」。

## 5. 验证状态

- ✅ 双实例共享 entity_id、只差 node_id（T1）。
- ✅ QL 无 occurrence 语义、只能对 solid 解析（T2 + 源码）。
- ✅ 组件写回字符串（源码）。
- ❌ 未在浏览器复现「高亮节点 vs 写回注释 vs 下游消费」的完整一致性（需要 `sca edit`，见[运行限制](../README.md#运行限制)）。

**问题定性**：这是「前端拾取正确、写回语义不足」，**不是**前端真正拾取错误——浏览器里 `node_id` 确实区分了实例，高亮也按 node 进行。缺的是「把实例语义带进可执行选区」。

## 6. 初步改善思路（不实施）

1. **最小接线**：让 `selection_cell_code` 对普通 face/edge 拾取也生成带 `node_id` 的注释已经存在；进一步把 `node_id` 变成一个可解析的「实例定位」表达式，如 `scad.ql.instance(<node_id>)` 或 `scad.ref.component(...)`，再与实体 QL 组合。
2. **复用现有 occurrence 语义**：SDK 已有 `Component`/`PartInstance`/`ComponentRef` 与 `resolve_connector` 的 occurrence 定位；评估是否能加一个「occurrence + 局部实体」的查询，而非新造引用机制。
3. **降级方案**：若只求「测量/检查」，让写回至少携带「实例 placement」供 Agent 计算世界坐标，而不强求可执行查询。

## 7. 图形学相关知识

- B-Rep 拓扑（face/edge/vertex 的 `topo_id`）与**装配 occurrence**（实例图 + placement）是两个正交的命名空间；本问题的本质是二者没有在「选择表达」层交汇。
- 局部坐标/世界坐标变换：`entity_id` 在定义局部系，`placement`（origin + 三轴）定义实例到世界系的仿射变换（`placementMatrix`）。
- 空间索引与拾取对象：前端用 BVH + 三角形/线段/点命中还原实体，已经能区分实例（node）；缺口在后端语义层。

## 8. 实现难度与验收指标

- **难度**：中。需新增/接线一个「occurrence + 实体」的选择表达，可能触及 C++ QL 层（`Scope` 目前只支持 shape）。
- **验收**：同定义两实例，分别点对应面，写回的 `selected_item` 能：
  1. 在装配上解析出**唯一**目标实例的那个面；
  2. 对另一个实例的对应面解析出**空/另一个**结果；
  3. 组件选择产出可解析引用而非字符串；
  4. 改放置（如平移 c1）后仍指向正确实例。
- 与 P02/P03 的区别：P01 是「实例维度」缺失，P02 是「几何判别力」不足，P03 是「时间稳定性」不足；三者叠加决定选区的完整语义。
