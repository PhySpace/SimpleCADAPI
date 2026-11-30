# 模块架构与职责

模块 D 横跨三层：kernel 内的场景生成（Python + OCCT 原生层）、本地编辑器服务（Starlette/Uvicorn）、浏览器（React + Three.js/WebGPU）。总体部署与进程关系已在[系统容器图](../../architecture/system-containers.md)给出，这里只补充模块 D 内部的部件划分与职责边界。

## 1. 三条数据通路，两条场景表示

模块 D 的渲染器是共享的，但它消费两种不同来源的场景：

| 表示 | 触发路径 | 几何与实体来源 | 是否持久 | 实体详情 |
| --- | --- | --- | --- | --- |
| **实时预览** `SCAPREV1` | `sca edit` 启动后 kernel 反复 `live_preview` → 服务端推给页面 | kernel 内存中的 `Solid` 直接离散（`scene/preview.py`），不经过 `.scadpkg` | 否 | 侧车由 face/edge/vertex 组**现场合成**，`properties/geometry/tags` 为空，靠 `entity.info` 按需补 |
| **产品包场景** scene-2.0 GLB | 打开 `.scadpkg`（`product-package.ts` 校验解包） | 包内 `scene.json` + GLB 资产 + entity sidecar | 是 | 完整 sidecar 含 `properties/geometry/tags/source` |

两者在 `BRepRenderer.loadPreview` / `loadScene` 里分别构建，最后都落到同一套 `THREE` 对象图：`cad-faces`（面网格）、`cad-edge-pick`（不可见索引线，供拾取）、`cad-edge-visual`（粗边线）、顶点云。拾取与高亮逻辑 `SceneView` 不关心来源。

## 2. 部件划分

### 2.1 场景生成（kernel 内，Python）

- `scene/preview.py`：`PartPreview`（一个 solid 的网格与拓扑映射）、`PreviewScene`（装配的零件去重 + 实例节点）、`encode_preview`（SCAPREV1 二进制）、`entity_info`（单个实体几何属性）、`refine_preview`（LOD 再离散）。
- `scene/render_mesh.py`：边网格 `build_edge_mesh`、solid 包围盒。
- `runtime/live.py`：`live_scope`/`_live_scene`/`live_preview` 从 marimo kernel 的活动值投影产品并生成预览；`publish_preview` 用增量方式 POST 到服务端；`preview_entity_info`/`preview_refined` 响应拾取详情与 LOD 请求。
- `cpp/src/io/mesh.cpp`：真正调用 OCCT `BRepMesh_IncrementalMesh` 的地方，输出含 `face_triangle_ranges`（每面三角形范围 + 源 `topo_id`）。

### 2.2 编辑器服务（Python）

- `editor/server.py`：HTTP 路由 + 命令分发（`dispatch_command`）。消息类型 `entity.info` / `selection.set` / `param.set` / `export.request` / `preview.resync` 等在此分流；`_set_selection` 把拾取写成 notebook 选择 cell；`studio_select`/`studio_selected`/`snapshot` 面向 Agent。
- `editor/preview_parts.py`：`PartStore`（LRU，上限 512 MB），把「kernel 发的增量」拼成「某页面缺的部分」。
- `editor/ws.py`：`WsHub`（每页面持有哪些零件键），`preview_frame`（`<u32大端长度><JSON 信封><preview 字节>`）。
- `editor/selection.py`：把拾取实体写成 `scad.ql.*().where(...).exactly(1)` 的 notebook 代码。
- `editor/features.py`：手工建模特征选择配方 `selection_recipe`，优先用 `scad.ref` 稳定引用。
- `editor/kernel.py`：长期 marimo kernel 的启动与控制。

### 2.3 浏览器（React + TypeScript）

- `scene/renderer/brep-renderer.ts`：`BRepRenderer`，拥有材质、光照、GTAO 后处理、相机、边显示、拟合/截图/生命周期；**不**含选择与标注。
- `scene/scene-view.ts`：`SceneView`，在渲染器之上加射线拾取、选择模式、标注高亮。
- `scene/bvh.ts`：`three-mesh-bvh` 加速（indirect 构建，保持索引序）。
- `scene/lod.ts`：屏幕尺度 LOD 的级别/容差/封顶纯函数。
- `lib/preview.ts` / `lib/envelope.ts` / `lib/api.ts`：预览解码、WebSocket 信封、REST 接口。
- `lib/selection.ts` / `lib/selection-anchor.ts`：拾取项结构与传输负载、标注锚点。
- `App.tsx`：`handlePick`（拾取转 `SelectionItem`，按需发 `entity.info`）、选择写回 effect、组件/草图/曲面选择。

## 3. 职责边界（谁实现什么，谁依赖什么）

- **几何内核**：三角化、曲面法线、拓扑遍历全部由 OCCT 承担；项目在其上补「每面三角形范围 ↔ 源 `topo_id`」的映射（[mesh.cpp:224–258](../../../SimpleCADAPI/src/cpp/src/io/mesh.cpp#L224-L258)）。项目不实现网格化算法。
- **渲染**：WebGPU（缺省回退 WebGL2）来自 Three.js；GTAO、`RoomEnvironment` IBL、`TrackballControls`、`three-mesh-bvh` 均为外部依赖。项目自研的是：宽边线（`fat-lines`）、边缘/覆盖层合成、CAD↔glTF 坐标换算、LOD 调度、实例化与 BVH 的接入方式。
- **通信**：Starlette/Uvicorn 提供 HTTP/WS；`SCAPREV1` 二进制格式、增量传输协议、每页面零件键追踪是项目自己定义的。
- **选择表达**：QL（几何查询）、`ElementRef`（拓扑历史锚定）、标签（tag）都是项目在 OCCT 之上定义的语义层；三者解决的是「满足条件的实体」「某次特征生成的实体」「被标注的实体」三种不同追问。

## 4. 关键设计取舍（源码与注释印证）

1. **预览不投影成定义**：`live_preview` 直接看 kernel 里的 solid，不 `project_product`、不打包，省掉定义闭包/校验（[live.py:325–337](../../../SimpleCADAPI/src/simplecadapi/runtime/live.py#L325-L337)、[preview.py:1–23](../../../SimpleCADAPI/src/simplecadapi/scene/preview.py#L1-L23)）。
2. **零件按内容寻址**：`part_key` = sha256(BRep 内容) + sha256(容差) 的前缀，未变的零件免费复用，对象重建也不重算（[preview.py:142–154](../../../SimpleCADAPI/src/simplecadapi/scene/preview.py#L142-L154)）。
3. **坐标约定**：CAD 毫米 Z-up → glTF 米 Y-up（`x, z, -y)/1000`），前端再把 `modelRoot` 转回 Z-up（[cad-three.ts:11–23](../../../SimpleCADAPI/editor-web/src/scene/cad-three.ts#L11-L23)、[brep-renderer.ts:319–323](../../../SimpleCADAPI/editor-web/src/scene/renderer/brep-renderer.ts#L319-L323)）。
4. **预览侧车为空**：预览不携带实体属性，拾取后按需 `entity.info`，省下每次预览的几何属性计算（[brep-renderer.ts:936–951](../../../SimpleCADAPI/editor-web/src/scene/renderer/brep-renderer.ts#L936-L951)）。
5. **手工建模默认关闭**：`MANUAL_MODE = false`，编辑器只有代码模式；特征/草图/装配按钮的代码保留但不在发布路径（[manual-mode.ts:1–6](../../../SimpleCADAPI/editor-web/src/lib/manual-mode.ts#L1-L6)）。
