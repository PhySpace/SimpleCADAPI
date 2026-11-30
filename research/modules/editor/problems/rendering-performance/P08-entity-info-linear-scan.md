# P08：entity_info 线性扫描（实测：典型规模可忽略）

- **类别**：渲染性能
- **合流自**：F-08（[findings.md](../../findings.md)）
- **验证状态**：无头 SDK 实测（本轮）；结论**不建议立项**

## 1. 现有机制

`entity_info`（[preview.py:521-612](../../../../../SimpleCADAPI/src/simplecadapi/scene/preview.py#L521-L612)）按 `entity_id` 找到实体：

- 面：`next(f for f in solid._iter_faces() if f.topo_id == topo_id)`；
- 边：同理想 `_iter_edges()`；
- 顶点：`for edge in _iter_edges(): for vertex in edge._iter_vertices()`。

即按 `topo_id` **线性扫描**，无索引。

## 2. 源码依据

- 面查找 `next((f for f in solid._iter_faces() if f.topo_id == topo_id), None)`（[preview.py:558](../../../../../SimpleCADAPI/src/simplecadapi/scene/preview.py#L558)）。
- 顶点查找双重循环（[preview.py:599-601](../../../../../SimpleCADAPI/src/simplecadapi/scene/preview.py#L599-L601)）。
- docstring 称「about 0.05 ms for a face」（[preview.py:13-14](../../../../../SimpleCADAPI/src/simplecadapi/scene/preview.py#L13-L14)）。

## 3. 触发场景

大零件（数千面）每次新拾取都要 `entity.info` 往返（预览路径实体无属性，见 [P04](geometry-interaction/P04-preview-source-provenance.md) 与 [face-pick-roundtrip.md](../../cases/face-pick-roundtrip.md)），`entity_info` 在 kernel 内线性扫面。

## 4. 实际表现（无头实测）

```
entity_info（6 面 box 的最后一面）每调用 ≈ 68 µs
_iter_faces() 枚举（6 面）每调用 ≈ 2.8 µs（约 0.5 µs/面）
```

结论：`entity_info` 的 68µs 中，线性扫描只占极小部分，主导是找到实体后的 O(1) 几何计算（面积/中心/法线/包围盒/朝向/标签）。线性扫描项 ≈ 0.5µs/面：即便 10000 面也只有 ~5ms，且只发生在「找实体」这一步。

## 5. 验证状态

- ✅ 实测：扫描项 ~0.5µs/面，`entity_info` 总量 ~68µs（6 面）。
- ✅ 源码：`face_triangle_ranges` 已带 `source_topo_id`，存在可复用的索引基础（若真需要）。

**问题定性**：O(N) 复杂度属实，但**实测不构成性能问题**（典型零件几十~几百面）。按任务要求「不将 O(N) 复杂度直接认定为严重性能问题」，此条记录数据、不立项；仅当出现「数万面的零件 + 高频拾取」的实测证据时再考虑。

## 6. 初步改善思路（仅备忘，不实施）

若未来实测确有需要，可把 `face_groups` 的 `(topo_id → 索引)` 构建成一次 dict，让 `entity_info` O(1) 定位；`encode_preview` 已在生成 `face_groups`（含 topo_id 与索引范围），数据现成。

## 7. 图形学相关知识

- 拓扑映射与索引结构：从「拓扑 id」到「几何元素」的查找复杂度。
- 过早优化 vs 实测驱动：O(N) 在小常数 + 小 N 下不是瓶颈。

## 8. 实现难度与验收指标

- **难度**：低（建一个 topo_id → entity 的 dict）。
- **验收**：仅当有「数万面零件拾取 > 数十 ms」的实测证据时才纳入；否则不立项。
