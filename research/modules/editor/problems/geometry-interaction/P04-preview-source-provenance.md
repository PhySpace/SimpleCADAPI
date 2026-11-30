# P04：实时预览缺特征溯源 `source`，无法「点面定位建模 cell」

- **类别**：几何交互（兼用户体验）
- **合流自**：F-03（[findings.md](../../findings.md)）
- **验证状态**：源码确认 + 无头 SDK 实测确认（`probes/round2-headless.py` T5）

## 1. 现有机制

编辑器主路径是**实时预览**（`SCAPREV1`），其实体侧车由 `buildPreviewPart` 现场合成，实体的 `properties/geometry/tags` 全空，靠 `entity_info` 按需补（[brep-renderer.ts:936-951](../../../../../SimpleCADAPI/editor-web/src/scene/renderer/brep-renderer.ts#L936-L951)）。

`entity_info` 返回 `properties/geometry/tags`，但 docstring 明确**不含 `source`**（特征图链接）（[preview.py:521-528](../../../../../SimpleCADAPI/src/simplecadapi/scene/preview.py#L521-L528)）。

对比：产品包场景（scene-2.0）的 entity sidecar **有** `source`（`SourceRecord`，含 `definition_id/graph_id/node_id/output_slot/topology_kind/topo_id`），且 scene 有 `feature_index`/`source_index`（[scene2.ts:4-14, 82-93](../../../../../SimpleCADAPI/editor-web/src/scene/scene2.ts#L4-L14)）。

## 2. 源码依据

- `entity_info` 的 docstring「except the `source` links into the feature graph」（[preview.py:524-527](../../../../../SimpleCADAPI/src/simplecadapi/scene/preview.py#L524-L527)）。
- 侧车 `Entity.source: SourceRecord` 已在前端类型里定义，但预览路径不填充（[scene2.ts:4-14](../../../../../SimpleCADAPI/editor-web/src/scene/scene2.ts#L4-L14)）。

## 3. 触发场景

用户在视口点中一个圆角面，想知道「这个圆角是哪个 cell 的 `fillet_rsolid` 生成的」，想跳到对应代码行调整参数。实时预览的 `entity_info` 没有 `source`，Inspector 无法定位。

## 4. 实际表现（无头实测）

`probes/round2-headless.py` T5：

```
entity_info keys: ['entity_id', 'geometry', 'kind', 'properties', 'tags', 'topo_id']
has 'source': False
```

即：预览路径拿不到「哪个特征生成了这个面」。

## 5. 验证状态

- ✅ `entity_info` 无 `source`（T5）。
- ✅ 产品包侧车有 `source`、前端类型已定义（源码）。
- ❌ 未验证「记录图在 kernel 内是否可据此反查 cell/代码位置」——需真实 notebook 运行。

**问题定性**：设计限制（预览轻量化省去特征图投影），但限制了编辑器的「点面→特征」导航，属于有价值的功能缺口，不是错误。

## 6. 初步改善思路（不实施）

1. **按需补 `source`**：`entity_info` 增加可选参数/字段，当实体来自记录图时返回其 `topo_ref`（node_id/output_slot/topo_id），前端据此查 `feature_index` 反查 cell/源码位置（`source_spans`）。
2. **复用 `ElementRef` 锚点**：`element_ref.anchor_of` 已能从实体取 `topo_ref`（[element_ref.py:146-152](../../../../../SimpleCADAPI/src/simplecadapi/topology/element_ref.py#L146-L152)），说明数据在记录图内可达，只是没接进 `entity_info`。

## 7. 图形学相关知识

- 特征建模（feature-based modeling）与**拓扑溯源**：B-Rep 的每个子形状可回溯到生成它的操作节点。
- 记录图（reactive graph）与源代码位置映射（source spans）。

## 8. 实现难度与验收指标

- **难度**：中（`entity_info` 增字段 + 前端接线，可能需 kernel 侧提供 `topo_ref` 查询）。
- **验收**：实时编辑器中点选一个特征生成的面，Inspector 显示生成它的特征与 cell 行号；点「跳转」定位到代码编辑器对应 cell。
