# P06：LOD refine 与内核建模任务争用

- **类别**：渲染性能
- **合流自**：F-07（[findings.md](../../findings.md)）
- **验证状态**：源码线索；需测量（未运行，见[运行限制](../README.md#运行限制)）

## 1. 现有机制

LOD 细化请求链路：前端 `updateLod` `await source(batch, …)` → `POST /api/preview/refine` → 服务端 `refine_preview`（`asyncio.to_thread`）→ kernel 内 `preview_refined` **同步再离散**（OCCT `BRepMesh_IncrementalMesh`）→ 写文件 → 返回（[brep-renderer.ts:766-785](../../../../../SimpleCADAPI/editor-web/src/scene/renderer/brep-renderer.ts#L766-L785)、[server.py:2057-2077](../../../../../SimpleCADAPI/src/simplecadapi/editor/server.py#L2057-L2077)、[live.py:485-494](../../../../../SimpleCADAPI/src/simplecadapi/runtime/live.py#L485-L494)）。

关键点：`preview_refined` 在 kernel 进程内跑，与 `live_preview`/改参重算共享同一 marimo kernel。`updateLod` 的 `lodBusy` 防重入、失败静默留待下次相机静止（[brep-renderer.ts:782-785](../../../../../SimpleCADAPI/editor-web/src/scene/renderer/brep-renderer.ts#L782-L785)）。

## 2. 源码依据

- 服务端 `refine_preview` 走 `asyncio.to_thread(kernel.refine_preview, …)`，说明它**不阻塞事件循环**，但**占用 kernel 线程/进程**（[server.py:2071-2077](../../../../../SimpleCADAPI/src/simplecadapi/editor/server.py#L2071-L2077)）。
- kernel 侧 `preview_refined` 直接 `refine_preview(_last_preview, …)` 同步计算并 `open(path,'wb')` 写盘（[live.py:485-494](../../../../../SimpleCADAPI/src/simplecadapi/runtime/live.py#L485-L494)）。
- 再离散本身 `meshed_copy` + `BRepMesh_IncrementalMesh`（[mesh.cpp:35-47](../../../../../SimpleCADAPI/src/cpp/src/io/mesh.cpp#L35-L47)）。

## 3. 触发场景

大装配正在改参重算（kernel 忙于 `live_preview`）时，用户同时放大某个零件触发 LOD refine。两个 OCCT 网格化任务在 kernel 内排队/争用，可能导致预览发布延迟或 refine 超时。

## 4. 验证状态

- ✅ 源码确认 refine 在 kernel 进程内同步再离散。
- ❌ 未测量：改参与 refine 并发时的延迟叠加、失败静默的复现频率。

**问题定性**：潜在性能线索，未复现后果。`asyncio.to_thread` 已隔离事件循环，但 kernel 内的 CPU 争用未隔离。

## 5. 可复现实验方案（待浏览器可用）

1. 造一个改参耗时明显的大零件（或大装配）。
2. 脚本同时：a) 提交 `param.set` 触发重算；b) 立即对某零件发 `POST /api/preview/refine`（细容差）。
3. 记录两次请求的端到端耗时（kernel 侧 `last_timings` 已暴露 `compile_ms/encode_ms/post_ms`；服务端可开 `SCA_EDITOR_TRACE`）。
4. 对比「串行」与「并发」下的耗时与是否出现 refine 失败静默（下次相机静止才重试）。

## 6. 初步改善思路（不实施）

1. **优先级/队列**：refine 入低优先级队列，让预览/改参优先。
2. **结果缓存**：refine 的 part 结果已在 `_parts` LRU 缓存（`preview_solid` 按容差寻址）；确认跨会话/跨请求命中，减少重复离散。
3. **后台线程池**：若 kernel 支持，把 refine 挪到独立线程/进程，避免与建模任务争用。

## 7. 图形学相关知识

- 网格化（tessellation）的 CPU 成本与容差关系（更细容差 → 更多三角形 → 更长离散时间）。
- 并发资源调度：交互式应用的「响应性 vs 吞吐」权衡。

## 8. 实现难度与验收指标

- **难度**：低-中（队列/优先级或缓存命中）。
- **验收**：改参与 refine 并发时，改参预览的延迟不显著恶化；refine 失败率显著下降。
