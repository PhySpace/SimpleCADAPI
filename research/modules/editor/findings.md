# 问题线索（模块 D）

> **第二轮更新**：第一轮 F-01~F-08 已在 [problems/](problems/README.md) 收拢为 P01~P09，并对 P01/P02/P03/P04/P08 做了无头 SDK 实测（`probes/round2-headless.py`）。本文档保留线索溯源，状态标注按第二轮结果更新。实测证据、源码依据、改善思路与验收指标以 [problems/](problems/README.md) 为准。

## 已实测确认

### F-01（ED-01 深化）→ [P01](problems/geometry-interaction/P01-assembly-instance-selection.md)：实例信息在两条写回路径里都丢失

- **实测确认**：双实例共享 `part_key` 与 `entity_id`（`entity/P/face/face_N`），只差 `node_id`（`node/A/c0` vs `node/A/c1`）；QL 的 `Scope` 是 `Shape | [Shape]`，无 occurrence 概念，`ql.ref`/`ElementRef` 也按 shape 历史解析、`occurrence` 非装配 occurrence。唯一 occurrence-aware 的是连接器（`resolve_connector`），未接入选择写回。
- **定性**：前端拾取正确、写回语义不足；非「射线选错/高亮错」。

### F-02 → [P01](problems/geometry-interaction/P01-assembly-instance-selection.md)：组件选择写成字符串，既非 QL 也非引用

- `selection_cell_code` 对 `component` 写 `repr(node_id)`，不可解析、组件重命名后失效。与 F-01 同源。

### F-03 → [P04](problems/geometry-interaction/P04-preview-source-provenance.md)：预览路径实体详情缺 `source`（特征溯源）

- **实测确认**：`entity_info` 返回 keys `[entity_id, geometry, kind, properties, tags, topo_id]`，无 `source`。产品包侧车有 `source` 但预览路径不填。限制「点面定位建模 cell」。

### F-04 → [P02](problems/geometry-interaction/P02-ql-tolerance-collision.md)：几何 QL 固定容差导致亚毫米对称面冲突

- **实测确认**：`make_box_rsolid(0.05, 10, 10)` 的 ±X 面（中心距 0.05mm）都落入固定 ±0.1mm 窗口，`.exactly(1)` 报 `expected exactly 1 face(s), got 2`。
- **更正**：第一轮「bspline 只按 geom.type 不按几何量」的猜测**不成立**——`selector_conditions` 对 bspline 面同样会加 center/area 条件（`entity_info` 总是返回 `centroid/area`）。实际冲突根因是**固定绝对容差跨尺度失效**。

### F-08 → [P08](problems/rendering-performance/P08-entity-info-linear-scan.md)：entity_info 线性扫描（实测可忽略）

- **实测**：`entity_info` 每调用 ~68µs（6 面），其中线性扫描仅 ~0.5µs/面，主导是 O(1) 几何计算。典型规模不构成问题，**不建议立项**；仅数万面 + 高频拾取才有意义。

## 待验证线索（需浏览器/GPU 测量）

### F-05 → [P05](problems/rendering-performance/P05-lod-resource-budget.md)：LOD 只升不降 + 单零件封顶、无全局预算

- 源码确认设计（[lod.ts:1-7](../../../SimpleCADAPI/editor-web/src/scene/lod.ts#L1-L7)），是否构成内存/显存问题需测量。已给固定相机轨迹实验方案。

### F-06 → [P07](problems/rendering-performance/P07-bvh-first-pick.md)：BVH 构建前首帧拾取退化全图元测试

- 源码确认（[bvh.ts:4-6](../../../SimpleCADAPI/editor-web/src/scene/bvh.ts#L4-L6)），需测量首帧延迟。

### F-07 → [P06](problems/rendering-performance/P06-lod-refine-kernel-contention.md)：LOD refine 与内核建模任务争用

- 源码确认 refine 在 kernel 进程内同步再离散（[live.py:485-494](../../../SimpleCADAPI/src/simplecadapi/runtime/live.py#L485-L494)），需测量并发延迟。

## 不成立的「问题」（避免误报）

- **「缺 LOD/BVH/增量传输」**：均已实现并有测试，不能当新功能立项。
- **「网格太慢」**：无分段测量，见 [P05](problems/rendering-performance/P05-lod-resource-budget.md)。
- **「entity_info 线性扫描是性能问题」**：实测 ~0.5µs/面，可忽略（P08）。
- **「bspline 只按 type」**：第一轮猜测，本轮更正（F-04）。
