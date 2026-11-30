# P07：BVH 构建完成前的首帧拾取退化为全图元测试

- **类别**：渲染性能
- **合流自**：F-06（[findings.md](../../findings.md)）
- **验证状态**：源码线索；需浏览器测量（未运行，见[运行限制](../README.md#运行限制)）

## 1. 现有机制

`accelerate`（[bvh.ts:36-46](../../../../../SimpleCADAPI/editor-web/src/scene/bvh.ts#L36-L46)）给面/边/顶点对象替换 `raycast = acceleratedRaycast`，BVH 用 `requestIdleCallback`（超时 500ms）构建。构建完成前，`geometry.boundsTree` 为空，`three-mesh-bvh` 的 `acceleratedRaycast` 会退回逐图元测试（`three` 默认 raycast）。

## 2. 源码依据

- `accelerate` 只把 geometry 加入 `pending` 集合，`buildPending` 在 idle 回调里才 `new MeshBVH(..., {indirect:true})`（[bvh.ts:13-46](../../../../../SimpleCADAPI/editor-web/src/scene/bvh.ts#L13-L46)）。
- `bvh.ts` 注释自述：「a pick before that tests every primitive as three does」（[bvh.ts:4-6](../../../../../SimpleCADAPI/editor-web/src/scene/bvh.ts#L4-L6)）。

## 3. 触发场景

百万三角形的大零件刚加载，BVH 尚未构建（idle 回调未跑或未完成），用户立即点击拾取。逐图元 raycast 在主线程跑，可能造成一次明显卡顿。

## 4. 验证状态

- ✅ 源码确认「构建前逐图元」这一退化路径。
- ❌ 未测量：大零件下「首帧点击」的实际延迟、BVH 构建耗时。

**问题定性**：一次性、低概率（仅首帧 + BVH 未就绪窗口），需测量判断是否值得处理。

## 5. 可复现实验方案（待浏览器可用）

1. 生成一个大三角网格的零件（或直接用精细 LOD 的官方模型，`MAX_PART_TRIANGLES = 1.5M`）。
2. 加载后**立即**（在 `requestIdleCallback` 前）脚本触发一次 `SceneView.pick`。
3. 用 `performance.now()` 记录拾取耗时；对比 BVH 构建后（`geometry.boundsTree` 存在）的拾取耗时。
4. 也可对比 `accelerate` 前强制同步构建（临时改 `idle` 为同步）与默认 idle 的首帧体验。

## 6. 初步改善思路（不实施）

1. **同步首帧构建**：对大零件在 `loadPreview` 后立刻构建 BVH（代价是首帧加载变慢）。
2. **构建进度/降级**：构建期间显示「拾取准备中」，或用更粗的空间结构（包围球）先做粗剔除。
3. **worker 构建**：把 BVH 构建移到 Web Worker，避免阻塞主线程（`three-mesh-bvh` 支持）。

## 7. 图形学相关知识

- BVH（包围盒层级）加速射线-三角形求交；`indirect` 构建保持索引序以兼容「面/边组是索引区间」的拾取映射。
- 主线程 vs 后台线程的任务调度（`requestIdleCallback`、Web Worker）。

## 8. 实现难度与验收指标

- **难度**：低（同步构建或 worker 化）。
- **验收**：大零件首帧点击延迟与 BVH 构建后点击延迟在同一数量级（或首帧加载时间换取拾取响应可接受）。
