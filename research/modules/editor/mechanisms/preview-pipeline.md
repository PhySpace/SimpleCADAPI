# 机制：B-Rep → 网格 → 预览 → 增量传输与 LOD

## 1. 要解决的问题

浏览器不能直接读 OCCT 的 B-Rep；要显示和拾取模型，需要：把精确曲面离散成三角网格、保留「三角形 ↔ 面/边/顶点」的映射用于拾取和高亮、把装配的重复零件只算一次、在模型反复改参时只传变化的部分、在放大观看时再细化到足够精度。

## 2. 网格离散（OCCT + 原生层）

入口 `build_solid_trimesh`（[mesh.cpp:224–258](../../../../SimpleCADAPI/src/cpp/src/io/mesh.cpp#L224-L258)）：

1. `meshed_copy`：对 shape 做 `BRepBuilderAPI_Copy(copyGeom=false, copyMesh=false)` 得到共享几何、无三角化的拓扑副本，再在其上跑 `BRepMesh_IncrementalMesh`。副本是为了「网格化不污染调用方的 shape」，并可在别的线程读/网格化原 shape 时并行跑（[mesh.cpp:35–47](../../../../SimpleCADAPI/src/cpp/src/io/mesh.cpp#L35-L47)）。
2. `extract_face`：对每个面取 `BRep_Tool::Triangulation`，按 `location.Transformation()` 转到世界坐标；`TopAbs_REVERSED` 时交换三角形 b/c 保证缠绕方向；无节点法线但有 UV 节点时用 `BRepLib_ToolTriangulatedShape::ComputeNormals` 算曲面法线，使曲面平滑着色并共享顶点（[mesh.cpp:55–92](../../../../SimpleCADAPI/src/cpp/src/io/mesh.cpp#L55-L92)）。
3. 每面产出 `FaceTriangleRange{ face_index, start, count, source_topo_id }`：`source_topo_id = solid.sub(original.Current()).topo_id()`，这是「三角形范围 → 实体 ID」映射的来源（[mesh.cpp:240–245](../../../../SimpleCADAPI/src/cpp/src/io/mesh.cpp#L240-L245)）。

`preview_solid` 再调 `build_edge_mesh` 生成边折线，并遍历边收集顶点（[preview.py:185–201](../../../../SimpleCADAPI/src/simplecadapi/scene/preview.py#L185-L201)）。

### 顶点/法线拆分

`_vertex_buffers`（[preview.py:230–259](../../../../SimpleCADAPI/src/simplecadapi/scene/preview.py#L230-L259)）：网格为每个三角形角保留法线；当同一顶点各角法线一致（平面）时顶点共享、索引直接用；不一致时按 `(位置, 法线)` 组合 `np.unique` 拆分顶点。这样曲面平滑、平面省顶点。

### 零件缓存与坐标

- `part_key = sha256(to_brep(solid))[:24] + sha256(tolerance)[:6]`，按内容寻址；`preview_solid` 先查 `_parts` LRU 缓存（上限 96），命中免重算（[preview.py:110–154](../../../../SimpleCADAPI/src/simplecadapi/scene/preview.py#L110-L154)）。
- 坐标 `_gltf`：CAD 毫米 Z-up → glTF 米 Y-up，`(x, z, -y)/1000`（[preview.py:221–223](../../../../SimpleCADAPI/src/simplecadapi/scene/preview.py#L221-L223)）。

## 3. 预览场景（装配去重 + 实例放置）

`compile_preview` 递归遍历 `Part`/`Assembly`：每个 `Part` 只 `preview_solid` 一次，得到一个 `PartPreview`；每个组件实例产出一个 `PreviewNode`（`node_id = node/<root>/<component_id>/…`，携带 `placement` 合成后的变换、颜色、透明度）。同一 solid 的多个实例共享同一 `part_key` 与同一 `entity_id` 命名空间（`entity/<definition>/...`），只是各自有节点与变换（[preview.py:265–315](../../../../SimpleCADAPI/src/simplecadapi/scene/preview.py#L265-L315)）。

此外还有 `compile_open_bodies`（notebook 里未封成 Part 的多个实体）和 `add_surfaces`（Face/Shell 值作为可拾取的曲面节点）两条支路。

## 4. 二进制格式 `SCAPREV1`

`encode_preview`（[preview.py:402–480](../../../../SimpleCADAPI/src/simplecadapi/scene/preview.py#L402-L480)）：`MAGIC("SCAPREV1") + u32 头长度 + 4 字节填充 + JSON 头(8字节对齐) + 数组区`。JSON 头列出每个 part 的 `positions/normals/indices/edge_*/vertex_*` 的 `{offset, count}`、`face_groups/edge_groups`（每实体 `{entity_id, first_index, index_count}`）、`vertex_ids`、`solid_entity_id`，以及 nodes（每个节点的 `part`、`definition_id`、`transform`、可选 `color/opacity`）。数组小端 `float32`/`uint32`。

前端 `parsePreview` 用 `slice()` 拷贝数组（保留的 part 不能钉住整帧），并把 `carried`（本帧携带）与 `cache`（页面上已有的 part）合并成 `parts`，`missing` 记录节点引用但缺的 part key（[preview.ts:72–132](../../../../SimpleCADAPI/editor-web/src/lib/preview.ts#L72-L132)）。

## 5. 增量传输（三段各去重一次）

零件按内容寻址，所以「改了关节角只传节点，改了一个零件只传那个零件」。

1. **kernel → 服务端**：`publish_preview` 用模块级 `_posted` 集合记住上次发过的 part key，本次 `encode_preview(scene, omit=_posted & scene.parts)` 只发新 part；服务端回 409（说明它丢过零件）时再发全量（[live.py:364–393](../../../../SimpleCADAPI/src/simplecadapi/runtime/live.py#L364-L393)）。
2. **服务端 → 页面**：`WsHub` 为每个页面记 `known`（它持有哪些 part key），`broadcast_preview` 对每页面调 `make_frame(该页面的 known)`；`PartStore.assemble` 按节点要的 key 组装、省略该页面已有的部分（[ws.py:43–65](../../../../SimpleCADAPI/src/simplecadapi/editor/ws.py#L43-L65)、[preview_parts.py:123–148](../../../../SimpleCADAPI/src/simplecadapi/editor/preview_parts.py#L123-L148)）。
3. **页面本地**：`parsePreview` 的 `cache` 复用（见上）。

`PartStore` 是 LRU，上限 512 MB，最新场景的零件永不淘汰（`keep`）。服务端收增量时若发现缺 key 抛 `KeyError` → `push_preview` 回 409 → kernel 重发全量（[server.py:2005–2049](../../../../SimpleCADAPI/src/simplecadapi/editor/server.py#L2005-L2049)）。

页面缺失兜底：`preview.resync` 让服务端重发完整模型（[server.py:2370–2375](../../../../SimpleCADAPI/src/simplecadapi/editor/server.py#L2370-L2375)）。

## 6. LOD（屏幕尺度按需再离散）

前端 `lod.ts` 定义 4 级容差（linear 0.35→0.01 mm），目标偏差约 0.5 像素，单零件封顶 `MAX_PART_TRIANGLES = 1_500_000`；`levelFor(mmPerPixel)` 按像素尺寸选级，`cappedLevel` 按三角数量封顶（[lod.ts:9–41](../../../../SimpleCADAPI/editor-web/src/scene/lod.ts#L9-L41)）。

`BRepRenderer.updateLod`（[brep-renderer.ts:732–789](../../../../SimpleCADAPI/editor-web/src/scene/renderer/brep-renderer.ts#L732-L789)）：相机停下 250 ms 后，对每个可见节点的包围球做视锥相交，算其最近处的 `mmPerPixel`，得目标级；按级分批（每批 16 个 key）`POST /api/preview/refine`，用 `parsePreviewParts` 解析无节点预览，`swapPart` 原地换掉面/边几何并保留顶点云。拓扑不变，实体名不变，只有三角形与边折线变密（[preview.py:483–506](../../../../SimpleCADAPI/src/simplecadapi/scene/preview.py#L483-L506)）。

服务端 `refine_preview` 校验容差范围（linear ∈ [0.005, 10]，angular ∈ [0.02, 1]），把请求转给 kernel 的 `preview_refined`（[server.py:2057–2077](../../../../SimpleCADAPI/src/simplecadapi/editor/server.py#L2057-L2077)）。

**LOD 只升不降**：等级只在屏幕上调高，新模型回到 0 级（[lod.ts:1–7](../../../../SimpleCADAPI/editor-web/src/scene/lod.ts#L1-L7)）；这带来「放大过的零件即使缩小也保持高精度」的内存/GPU 代价，见 [findings.md](findings.md)。

## 7. 测试覆盖

- LOD：`test/test_preview_lod.py` — 更细级更密且实体名不变、未知 key 忽略、非法容差报错、服务端路由校验（含 409/400）。
- 增量：`test/test_incremental_preview.py` — 全量字节级往返、delta 只带新 part、LRU 淘汰且最新场景受保护、kernel 只发新 part、服务端缺 part 回 409、每页面独立 frame、`preview.resync` 重发全量、损坏帧拒绝。
- 场景：`test/test_scene_preview.py`（公共文档已引，此处不重述）。

尚未覆盖（未运行验证，属下一轮候选）：复杂模型 LOD 切换的实际加载延迟、大装配的分段耗时归因。见 [open-questions.md](open-questions.md)。
