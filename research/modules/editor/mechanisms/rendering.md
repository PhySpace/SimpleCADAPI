# 机制：Three.js/WebGPU 渲染管线、相机、光照与场景管理

## 1. 渲染器分层

`BRepRenderer`（[brep-renderer.ts](../../../../SimpleCADAPI/editor-web/src/scene/renderer/brep-renderer.ts)）拥有「纯渲染」，`SceneView`（[scene-view.ts](../../../../SimpleCADAPI/editor-web/src/scene/scene-view.ts)）在其上叠加拾取与标注。渲染器自述：材料、边显示、光照、GTAO、相机、拟合/截图/生命周期都归它，选择与标注不归它。

渲染后端：`WebGPURenderer`，浏览器无 WebGPU 时自回退 WebGL2（URL 加 `?webgl` 强制）。初始化 `init()` 完成后才 `setAnimationLoop`，`ready` Promise 挂住「GPU 就绪前不渲染」。

## 2. 渲染层与合成顺序

三个渲染层（[brep-renderer.ts:38–43](../../../../SimpleCADAPI/editor-web/src/scene/renderer/brep-renderer.ts#L38-L43)）：

- `FACE_LAYER = 0`：面，走光照 + AO。
- `EDGE_LAYER = 1`：粗边线。
- `OVERLAY_LAYER = 2`：标注/高亮覆盖。

后处理（`setupPostprocessing`，[brep-renderer.ts:382–419](../../../../SimpleCADAPI/editor-web/src/scene/renderer/brep-renderer.ts#L382-L419)）：单 pass 多采样画「面+边+覆盖」，用 MRT 同时输出颜色和 `aoMask`（只有面材料置 1）；GTAO 因不能读多采样深度，单独对不透明面跑一个单采样 pass 取深度+视法线；用 AO 只变暗 mask 覆盖的像素，使边和高亮保持本色；最后 tone mapping。渲染排序 `setOpaqueSort` 把「边缘/覆盖层」排在面之后（`afterFaces`）。

**AO 只作用于面**：`materialFor` 给面材料写 `mrtNode = mrt({ aoMask: float(1) })`，边/覆盖不写、保持 pass 默认 0（[cad-three.ts:56–57](../../../../SimpleCADAPI/editor-web/src/scene/cad-three.ts#L56-L57)、[brep-renderer.ts:169–174](../../../../SimpleCADAPI/editor-web/src/scene/renderer/brep-renderer.ts#L169-L174)）。

## 3. 光照与材质

- IBL：`PMREMGenerator` + `RoomEnvironment` 生成工作室环境贴图，`environmentIntensity = 0.7`；另加一盏方向键光提供平面上的高光定义（[brep-renderer.ts:370–380](../../../../SimpleCADAPI/editor-web/src/scene/renderer/brep-renderer.ts#L370-L380)）。
- 面材质 `MeshStandardNodeMaterial`（金属度 0.08、粗糙度 0.52、`polygonOffset` +1 把面推深，避免与贴面边线 z-fighting；表面节点 `DoubleSide` 双面）。
- 颜色：`nodeColor` 取 body 显式色 → 材料色 → 默认灰（[cad-three.ts:39–46](../../../../SimpleCADAPI/editor-web/src/scene/cad-three.ts#L39-L46)）。

## 4. 边与覆盖的深度处理

边与面各自离散，折线会陷进曲面而断成虚线。两处补偿：

- 面材质 `polygonOffsetFactor/Units = +1` 推深。
- 边线 `LineMaterial` 带 `edgeDepthBias = 0.0004`（场景米），把片段朝相机拉一点（仅深度移动，不改变屏幕位置），另加负 slope-scaled offset 处理轮廓处（[brep-renderer.ts:112–121](../../../../SimpleCADAPI/editor-web/src/scene/renderer/brep-renderer.ts#L112-L121)、[cad-three.ts:61–69](../../../../SimpleCADAPI/editor-web/src/scene/cad-three.ts#L61-L69)）。

覆盖/高亮（`SceneView.buildEntityOverlays`）用 `polygonOffset -4` 且 `depthTest` 开、`depthWrite` 关，让它既能被前面的几何遮挡又不 z-fight 自己的面（[scene-view.ts:387–393](../../../../SimpleCADAPI/editor-web/src/scene/scene-view.ts#L387-L393)）。

## 5. 相机

- 透视 `PerspectiveCamera(42°, near 0.01, far 1000)`，`up = (0,0,1)`（CAD Z-up）。
- 轨道用 `TrackballControls`（自由旋转，可越过极点，不做 OrbitControls 的仰角钳制）；Shift+左键平移借 `keyState` 复用控件的平移种子/阻尼（[brep-renderer.ts:280–317](../../../../SimpleCADAPI/editor-web/src/scene/renderer/brep-renderer.ts#L280-L317)）。
- 正交投影：草图模式把同一相机对象的投影矩阵换成正交（`applyOrthographic`，不换相机类型），切换不改变目标平面尺寸；正交时关 SSAO（[camera-projection.ts:11–19](../../../../SimpleCADAPI/editor-web/src/scene/camera-projection.ts#L11-L19)、[brep-renderer.ts:1222–1230](../../../../SimpleCADAPI/editor-web/src/scene/renderer/brep-renderer.ts#L1222-L1230)）。
- 拟合：`fitDistance(radius, fov, aspect, margin=1.15)` 让包围球在**较窄的视角**（竖屏也不裁切）内留 15% 余量；`frame()` 恢复 Z-up 并重设 near/far/min/maxDistance、杀死轨道惯性（[camera-fit.ts:16–19](../../../../SimpleCADAPI/editor-web/src/scene/camera-fit.ts#L16-L19)、[brep-renderer.ts:1297–1336](../../../../SimpleCADAPI/editor-web/src/scene/renderer/brep-renderer.ts#L1297-L1336)）。
- `CameraRig` 为草图提供直接相机控制（orbit/pan/dolly/动画转向/轴向正视），停用轨道（[camera-rig.ts:32–49](../../../../SimpleCADAPI/editor-web/src/scene/camera-rig.ts#L32-L49)）。

## 6. 场景管理

- 对象图：`modelRoot`（`rotation.x = π/2` 把 glTF Y-up 转回 Z-up）下挂每个节点的 `THREE.Group`（`matrixAutoUpdate = false`，矩阵来自 `placementMatrix(transform)`），节点下是 `cad-faces` / `cad-edge-pick` / `cad-edge-visual` / 顶点云。
- `placementMatrix = CAD_TO_GLTF · cad · GLTF_TO_CAD`：`cad` 是 CAD 空间的放置矩阵（origin + 三轴），`CAD_TO_GLTF` 缩放 0.001 并做 Z↔Y 轴换向（[cad-three.ts:11–23](../../../../SimpleCADAPI/editor-web/src/scene/cad-three.ts#L11-L23)）。
- 可见性：`setNodeVisible` 记 `nodeVisibility`，需要时重建实例；顶点云只在顶点选择模式显示（`setVertexCloudsVisible`）。
- 按需渲染：`needsRender` 标志 + `invalidate()`；只有相机动了或显式失效才跑昂贵的 SSAO 管线，静止场景跳过；`setRunning(false)` 停掉动画循环避免多个挂载面板各占一个 GPU 上下文（[brep-renderer.ts:341–364](../../../../SimpleCADAPI/editor-web/src/scene/renderer/brep-renderer.ts#L341-L364)）。

## 7. 实例化渲染

`rebuildInstances`（[brep-renderer.ts:843–908](../../../../SimpleCADAPI/editor-web/src/scene/renderer/brep-renderer.ts#L843-L908)）：同一 `part_key` 被 `INSTANCE_MIN = 2` 个及以上节点绘制时，用 `THREE.InstancedMesh`（按颜色/透明度分组）画面，边折线批量拼接；原始节点保留用于拾取/高亮/可见性，其面/边设为不可见。实例化网格 `pickable = false` 且 `raycast` 空实现（拾取仍走各节点的面/边对象）。

## 8. BVH（拾取加速，另见 picking.md）

`accelerate`（[bvh.ts:36–46](../../../../SimpleCADAPI/editor-web/src/scene/bvh.ts#L36-L46)）：给面/边/顶点对象替换 `raycast = acceleratedRaycast`，在 `requestIdleCallback`（超时 500ms）里用 `three-mesh-bvh` 以 `indirect: true` 构建，保持索引缓冲顺序（面/边组是索引区间）。构建前的拾取退化为逐图元测试。
