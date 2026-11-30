# P05：LOD 只升不降 + 单零件封顶，无全局资源预算

- **类别**：渲染性能
- **合流自**：F-05（[findings.md](../../findings.md)）
- **验证状态**：源码确认设计；需浏览器 + GPU 测量（未运行，见[运行限制](../README.md#运行限制)）

## 1. 现有机制

LOD 机制见 [preview-pipeline.md](../../mechanisms/preview-pipeline.md#6-lod屏幕尺度按需再离散)。要点：

- 4 级容差（linear 0.35→0.01mm），目标 0.5 像素，单零件封顶 `MAX_PART_TRIANGLES = 1_500_000`。
- **只升不降**：等级只在屏幕上调高，新模型回 0 级（[lod.ts:1-7](../../../../../SimpleCADAPI/editor-web/src/scene/lod.ts#L1-L7)）。
- 封顶是**单零件**的（`cappedLevel` 只按「一个 part 的三角形数」判断），没有跨零件的全局三角形/显存预算。

## 2. 源码依据

- `LOD_LEVELS`/`MAX_PART_TRIANGLES`/`levelFor`/`cappedLevel`（[lod.ts:9-41](../../../../../SimpleCADAPI/editor-web/src/scene/lod.ts#L9-L41)）。
- `updateLod` 只做「调高」，无降级分支；`swapPart` 换几何后旧几何 `disposeBuilt(old)`（[brep-renderer.ts:732-819](../../../../../SimpleCADAPI/editor-web/src/scene/renderer/brep-renderer.ts#L732-L819)）。
- 前端 `previewBuilt`/`previewParts` 按 part key 常驻，`clearScene` 才释放（[brep-renderer.ts:215-227, 1178-1199](../../../../../SimpleCADAPI/editor-web/src/scene/renderer/brep-renderer.ts#L215-L227)）。

## 3. 触发场景

大装配（多零件）里，用户依次放大 A、B、C 三个零件各自到最高 LOD（各 ~150 万三角形），然后缩小看全貌。三个零件的高精度网格**都留在**显存/内存里，即使缩小后屏幕上看不出差异。

## 4. 设计原因（源码注释）

只升不降是刻意的：「topology does not change between levels」「coming back costs nothing」「a part seen up close once stays fine」（[lod.ts:1-7](../../../../../SimpleCADAPI/editor-web/src/scene/lod.ts#L1-L7)）。它换的是**不重复请求 kernel**，代价是**不回收**。

## 5. 验证状态

- ✅ 源码确认只升不降、单零件封顶、无全局预算。
- ❌ 未测量：多个零件各达上限后的实际显存/帧率、长期会话（多次改模）的内存增长曲线。

**问题定性**：设计取舍。是否构成问题取决于「N 个零件 × 150 万三角形」在目标硬件上是否触发降帧/卡顿——**必须测量**，不能仅凭设计断言。

## 6. 可复现实验方案（待浏览器可用）

1. 构造一个含 ≥3 个独立零件的装配（或用官方四杆/U 支架示例 + 复制零件）。
2. 用固定相机轨迹脚本（Playwright + `sca edit`）：依次 zoom 到零件 A/B/C 的近距（触发 LOD 升到最高）、再 zoom 回全貌。
3. 记录：`performance.getEntriesByType('measure')` 或 DevTools Performance 的帧率、`renderer.info.memory.geometries/textures`、`window.performance.memory`、`detailLevels`（`BRepRenderer.detailLevels` 已暴露，供 console/测试）。
4. 对比初始 / 逐零件放大 / 重新缩小后的三角形总量与帧率。
5. 重复改参多次，观察 `previewBuilt` 是否持续增长（旧 part key 是否被 `clearScene`/`loadPreview` 释放）。

## 7. 初步改善思路（不实施，仅供测量后评估）

1. **降级路径**：缩小后按 `mmPerPixel` 允许降级，但需权衡「再放大要重新请求 kernel」。
2. **全局预算**：跨零件设三角形/字节预算，LRU 淘汰「当前屏幕不需要」的精细 part。
3. **内存上限接入**：复用后端 `PartStore` 的 512MB LRU 思路，在前端 `previewBuilt` 加同样的上限。

## 8. 图形学相关知识

- LOD（离散/连续）、屏幕空间误差度量（`mmPerPixel`）、视锥剔除。
- GPU 显存与 draw call 预算：实例化渲染（[rendering.md](../../mechanisms/rendering.md#7-实例化渲染)）已省 draw call，但**不省三角形总量**。
- 内存驻留 vs 延迟的经典权衡（cache/eviction）。

## 9. 实现难度与验收指标

- **难度**：中（前端 `updateLod`/`swapPart` 加降级与淘汰）。
- **验收**：多零件逐次放大后，缩小到全貌时总三角形数回落（而非停在 N×150 万）；帧率在全过程维持可接受范围；再放大时延迟不超过可接受阈值。
