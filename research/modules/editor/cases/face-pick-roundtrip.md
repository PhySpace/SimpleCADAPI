# 案例：一次面拾取从前端点击到 notebook 写回

追踪「用户在视口点中一个圆柱面」到「notebook 出现 `selected_face = scad.ql.faces()…`」的完整调用链。源码基线 `master` / `389d4306`，路径相对仓库根，行号为当前 checkout。

## 阶段 1：点击 → 射线 → 实体 ID

1. `SceneView` 构造时 `bindClickSelection` 绑定 `domElement` 的点击；`onClick` 调 `this.pick(event)`（[scene-view.ts:84–99](../../../../SimpleCADAPI/editor-web/src/scene/scene-view.ts#L84-L99)）。
2. `pick` 先 `pointerRay` 建 NDC 射线并设线/点命中半径；`raycaster.intersectObjects(modelRoot.children, true)` 后过滤 `pickable/visible/nodeId`（[scene-view.ts:200–206](../../../../SimpleCADAPI/editor-web/src/scene/scene-view.ts#L200-L206)）。
3. 面模式取 `meshHit`（`THREE.Mesh`）；`hit.faceIndex * 3` 得三角形偏移，在 `sidecar.face_groups` 里二分/线性找到 `entity_id`（`entity/<definition>/face/<topo>`）（[scene-view.ts:247–249](../../../../SimpleCADAPI/editor-web/src/scene/scene-view.ts#L247-L249)）。
4. `sidecarFor` 来自 `previewSidecars`（预览路径），其 `face_groups` 由 `buildPreviewPart` 从 `part.faceGroups` 现场造出（[brep-renderer.ts:911–951](../../../../SimpleCADAPI/editor-web/src/scene/renderer/brep-renderer.ts#L911-L951)）。
5. `pick` 返回 `PickResult{ nodeId, entityId, mode:'face', entity }`；`entity` 由 `entityFor` 从侧车 `entities` 找到——预览侧车该实体的 `properties/geometry/tags` 均为空（`buildPreviewPart` 里 `empty = {properties:{}, geometry:{}, tags:[]}`）。

## 阶段 2：补实体详情

6. `App.handlePick` 收 `PickResult`，构造 `SelectionItem`，发现 `view.isPreview && entityId && properties 为空` → `pending=true`，发 WS `entity.info`（[App.tsx:603–608](../../../../SimpleCADAPI/editor-web/src/App.tsx#L603-L608)）。
7. `EnvelopeSocket.send` 把 `{type:'entity.info', entity_id, node_id}` 以 JSON 发到 `/ws`（[envelope.ts:81–86](../../../../SimpleCADAPI/editor-web/src/lib/envelope.ts#L81-L86)）。
8. 服务端 `ws_endpoint` 识别 `.info` 后缀 → `dispatch_command`；`entity.info` 分支在线程里调 `kernel.entity_info(entity_id)`，广播 `{type:'entity.info', entity, ...}` 回来（[server.py:1317–1328](../../../../SimpleCADAPI/src/simplecadapi/editor/server.py#L1317-L1328)、[server.py:2376–2380](../../../../SimpleCADAPI/src/simplecadapi/editor/server.py#L2376-L2380)）。
9. kernel 侧 `preview_entity_info` → `entity_info(_last_preview, entity_id)`：`partition("entity/")` 拆出 definition/kind/topo，`next(f for f in solid._iter_faces() if f.topo_id == topo_id)` 找到面，返回 `geometry`（`_surface_geometry`）与 `properties`（`bounds/area/centroid/orientation/connector_frame`）、`tags`（[preview.py:521–612](../../../../SimpleCADAPI/src/simplecadapi/scene/preview.py#L521-L612)）。

## 阶段 3：写回选择 cell

10. 前端收到 `entity.info` 更新对应 `SelectionItem` 的 `properties/geometry/tags`，`pending` 清空；写回 effect 的 `waiting=false`，40 ms 后发 `selection.set`，`selectionPayload` 只传 `{kind, entity_id, node_id, definition_id, properties, geometry}`（[selection.ts:33–42](../../../../SimpleCADAPI/editor-web/src/lib/selection.ts#L33-L42)、[App.tsx:652–670](../../../../SimpleCADAPI/editor-web/src/App.tsx#L652-L670)）。
11. 服务端 `_set_selection`：存 `selection_items`，找 `# ---- selection ----` cell，`selection_cell_code` 生成：
    ```
    # ---- selection ----
    # face (of <definition_id>, node node/<root>/...)
    selected_face = scad.ql.faces().where(scad.ql.and_(
        scad.ql.prop("geom.type", "==", "CYLINDER"),
        scad.ql.prop("geom.center.x", ">=", …), …,
        scad.ql.prop("geom.area", ">=", …), …,
    )).exactly(1)
    selected_item = [selected_face]
    ```
    `selector_conditions` 用 `geometry.type` 映射 QL 类型、`properties.centroid` 生成中心范围、`properties.area` 生成尺寸范围（[selection.py:47–81](../../../../SimpleCADAPI/src/simplecadapi/editor/selection.py#L47-L81)）。
12. `_write_selection` 把 cell 代码 `put_cell` 进 marimo kernel，`push_cells` 回推；快照 `write_snapshot` 落盘（[server.py:1629–1653](../../../../SimpleCADAPI/src/simplecadapi/editor/server.py#L1629-L1653)）。

## 阶段 4：Agent 可读出口

13. `GET /api/snapshot` 返回该 cell 的源码 + 视口 PNG 路径 + 参数 + partial/tag_splits（[server.py:1672–1708](../../../../SimpleCADAPI/src/simplecadapi/editor/server.py#L1672-L1708)）；选区 PNG 在阶段 3 的 600 ms 截图后 `POST /api/studio/viewport` 保存。

## 关键观察

- 预览侧车的实体**没有** `properties/geometry/tags`，全靠 `entity.info` 按需补——所以预览路径每一次新拾取都有一次 kernel 往返。
- `entity_info` 返回的 `centroid`/`area` 是 solid 局部系的毫米值；写回的 QL 也就只在**定义级**解析，实例信息（`node_id`）仅落进注释。这正是 ED-01 的机制链条。
- 该链路里没有任何一步把「实例放置/occurrence」变成查询条件或引用；`entity_id` 定义级、`node_id` 只做注释与前端区分。
