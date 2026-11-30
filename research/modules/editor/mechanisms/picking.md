# 机制：射线拾取与几何实体映射

## 1. 要解决的问题

把一次鼠标点击还原成「哪一个节点（实例）的哪一个面/边/顶点」，且要：面/边/顶点各自精确、隐藏的缝边/退化边不误中、被面挡住的边不穿透、草图/曲面有自己的拾取方式、大模型拾取不卡。

## 2. 射线与命中容差

`SceneView.pointerRay`（[scene-view.ts:170–179](../../../../SimpleCADAPI/editor-web/src/scene/scene-view.ts#L170-L179)）：客户端坐标 → NDC → `rayThrough`（透视走 `setFromCamera`，正交手动 unproject 方向 `(0,0,-1)`，见 [camera-projection.ts:26–35](../../../../SimpleCADAPI/editor-web/src/scene/camera-projection.ts#L26-L35)）。按相机距离和视口高算 `worldPerPixel`，设置 `Line.threshold = 5px`、`Points.threshold = 8px` 作为边/点的命中半径。

## 3. 命中过滤与实体映射

`SceneView.pick`（[scene-view.ts:200–257](../../../../SimpleCADAPI/editor-web/src/scene/scene-view.ts#L200-L257)）：

1. `raycaster.intersectObjects(modelRoot.children, true)` 后过滤：`userData.pickable !== false`、可见链（`isEffectivelyVisible`）、`userData.nodeId` 是字符串。
2. **面/实体/组件**：取最近的 `THREE.Mesh` 命中。
3. **边/顶点**：在 `LineSegments`（边拾取用不可见索引线 `cad-edge-pick`）或 `Points`（顶点云）里找命中；若同屏也有面命中，用 `候选距离 > 面距离 + 阈值×1.5` 判断被遮挡而丢弃。
4. **实体 ID 还原**（核心映射）：
   - 面：`hit.faceIndex * 3` 作为三角形偏移，在 sidecar 的 `face_groups` 里找 `first_index ≤ 偏移 < first_index+index_count` 的 `entity_id`（[scene-view.ts:247–249](../../../../SimpleCADAPI/editor-web/src/scene/scene-view.ts#L247-L249)）。这与后端 `face_groups = (topo_id, start*3, count*3)` 的编码对应（[preview.py:179–183](../../../../SimpleCADAPI/src/simplecadapi/scene/preview.py#L179-L183)）。
   - 边：`hit.index` 落在哪个 `edge_groups` 区间（[scene-view.ts:259–262](../../../../SimpleCADAPI/editor-web/src/scene/scene-view.ts#L259-L262)）。
   - 顶点：`hit.index` 查 `userData.vertexEntityIds[hit.index]`。
   - 实体/solid：侧车 `entities` 里 `kind === 'solid'` 的实体；组件直接返回 `nodeId`、`entityId = null`。

## 4. 隐藏边与退化边

`isEdgePickable`（[scene-view.ts:182–187](../../../../SimpleCADAPI/editor-web/src/scene/scene-view.ts#L182-L187)）：未开启缝边显示时，跳过 `properties.seam === true` 或 `degenerate === true` 的边（这些是「专业查看器隐藏」的缝/退化边）。边命中先按 `edgeEntityIdForHit` 拿到实体 ID 再过滤。

## 5. 选择模式

`SelectionMode = 'component' | 'solid' | 'face' | 'edge' | 'vertex' | 'sketch'`。`setSelectionMode` 只控制顶点云可见性；sketch 模式不走射线，改由 sketch/curve 层回答（`onSketchPick`）。组件/实体/面都需要面命中兜底；边/顶点允许只有线/点命中。

## 6. 附加拾取能力（SceneView 提供，无 kernel 往返）

- `faceFrameMm(nodeId, entityId)`：从面组三角形算面积加权质心 + 外法线（世界毫米），用于草图取面/放平面，纯前端即时（[scene-view.ts:286–318](../../../../SimpleCADAPI/editor-web/src/scene/scene-view.ts#L286-L318)）。
- `modelVertices()`：遍历顶点云得世界系毫米的 B-Rep 顶点（去重、×1000），供草图吸附（[scene-view.ts:265–282](../../../../SimpleCADAPI/editor-web/src/scene/scene-view.ts#L265-L282)）。
- `modelBoundsMm()`：模型包围盒（世界毫米）。
- `surfaceAt()`：草图模式拾取 `node/surface/<name>` 曲面节点。

## 7. 装配实例与坐标

拾取返回的 `nodeId` 是实例路径（`node/<root>/<component_id>/…`），`entityId` 是**定义级**的 `entity/<definition>/<kind>/<topo>`。二者分离：同一定义的多个实例共享同一 `entityId`（面/边/顶点的 topo 相同），只有 `nodeId` 和节点的 `transform`（`placement`）区分它们。这一分离直接导致 ED-01（拾取写回时实例信息只进注释），详见 [selection-writeback.md](selection-writeback.md) 与 [findings.md](../findings.md)。

前端把「节点世界变换」应用到局部网格得到世界坐标（`faceFrameMm` 里 `applyMatrix4(faces.matrixWorld)`、`modelVertices` 里 `applyMatrix4(object.matrixWorld)`），再 ×1000 回毫米。

## 8. 拾取加速（BVH）与退化

`bvh.ts` 用 `three-mesh-bvh` 以 `indirect` 构建（索引顺序保持，面/边组区间不变），空闲时构建；构建前 `acceleratedRaycast` 已替换但 BVH 未就绪时，`three-mesh-bvh` 会退回逐图元。大零件（百万三角形）在 BVH 构建完成前的一次拾取可能全量测试，见 [findings.md](../findings.md) 的线索。
