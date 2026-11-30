# 尚未弄清楚的问题（第二轮更新）

> 第二轮已用无头 SDK 实测关闭了第一轮的若干问题（详见 [problems/](problems/README.md)）。以下按「已解决/已确认」与「仍待浏览器」重新组织。

## 已解决 / 已确认（第二轮无头实测）

| 原问题 | 结论 | 出处 |
| --- | --- | --- |
| 装配 instance 是否有独立的稳定引用机制 | **只有连接器**：`resolve_connector`/`resolve_item_connector_placement` 是 occurrence-aware，但用于装配配合，未接入 face/edge 选择写回；QL/ElementRef 均无 occurrence 语义 | [P01](problems/geometry-interaction/P01-assembly-instance-selection.md) |
| 组件选择的语义缺失（F-02） | 确认：写回 `repr(node_id)` 字符串，不可解析 | [P01](problems/geometry-interaction/P01-assembly-instance-selection.md) |
| 选区的对称/重合碰撞边界（F-04） | 确认：固定 ±0.1mm 容差，亚毫米对称面 `.exactly(1)` 报 got 2；并更正「bspline 只按 type」的早先猜测 | [P02](problems/geometry-interaction/P02-ql-tolerance-collision.md) |
| 预览路径实体溯源（F-03） | 确认：`entity_info` 无 `source` | [P04](problems/geometry-interaction/P04-preview-source-provenance.md) |
| entity_info 线性扫描（F-08） | 实测可忽略（~0.5µs/面），不建议立项 | [P08](problems/rendering-performance/P08-entity-info-linear-scan.md) |

## 仍待浏览器 / GPU 测量

1. **双实例端到端**（ED-01 的最后一环）：无头已确认「写回语义不足」，但「前端高亮节点 vs 注释 vs 下游消费」的浏览器一致性仍未复现（需 `sca edit`）。见 [P01](problems/geometry-interaction/P01-assembly-instance-selection.md) 的「验证状态」。
2. **复杂模型的 LOD/交互性能归因**：`P05`（LOD 资源）、`P06`（refine 争用）、`P07`（BVH 首帧）都需要真实浏览器 + GPU 测量。每个问题文档已给「可复现实验方案」。
3. **交互体验探索**（`P09`）：选择/改参/装配/测量/视角/多轮编辑的实际体验，需运行 Web 编辑器。见 [problems/user-experience/README.md](problems/user-experience/README.md)。

## 更深层的交叉问题（选题后按需深挖）

- **P01 × P03 交叉**：稳定引用（ElementRef）若能接入普通拾取，是否同时解决「实例绑定」与「改参稳定」？还是实例绑定仍需一个独立的 occurrence 语义层？这决定课程组是选「接线」还是「补内核能力」。
- **预览 `source` 的取舍意图**：确认了「无 source」，但「是否有意保持预览轻量、还是尚未接线」仍需看 kernel 内 `topo_ref` 是否在预览路径可低成本获取（[element_ref.py:146-152](../../../SimpleCADAPI/src/simplecadapi/topology/element_ref.py#L146-L152) 表明记录图内可达）。

## 本轮证据边界

- 无头 SDK 实测（P01/P02/P03/P04/P08）：在本机 `simplecadapi 2.3.0.post1` 上完成，结果可复现（[probes/round2-headless.py](probes/round2-headless.py)）。
- 未运行：浏览器 `sca edit`、GPU 帧率/LOD/拾取耗时测量、全量测试、原生模块构建。
- 未改业务源码、未实施优化、未定最终任务。
