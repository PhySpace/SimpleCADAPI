# llk · 三维批注、可恢复的检查记录与 PNG 导出

## 1. 模块基本信息

- 模块名称、负责人及默认复核人：三维批注、可恢复的检查记录与 PNG 导出；llk / zjc。
- 共同设计基线（`master`）：`389d430667679d5fda3188956b023542aa4237f2`。本稿源码行号均以该提交为准；若 zjc 更换基线，需复核行号与结论。
- 对应优化目标：一次模型检查既能把发现分享给别人，也能在下次打开同一版本模型时继续。接收检查图的人能看清备注指向哪里；导入检查记录的人能回到当时的观察角度并编辑批注。
- 共享接口基线：本模块以 zxr 设计稿提出的 `modelRevision`、`getInspectionPose` 和命中记录为对齐目标。E-02b/E-02c/E-04/E-05 合入前保留兼容层，保证本模块的独立样例可以先交付；合入后切换到 zxr 的正式接口，不形成第二套标准。
- 预期成果：
  - 在模型上添加带箭头的文字批注，支持编辑、删除；
  - 导出 PNG，保留当前视角、当前剖切效果和批注；
  - 保存/导入 JSON 检查记录，保存模型及版本标识、相机视角、批注文字和三维锚点；
  - 重开同版本模型并导入后恢复视角与批注，可继续编辑或删除；模型版本不符时提示用户打开对应版本；
  - 交付可导入的 JSON、实际导出的 PNG 和复现步骤。
- 独立样例：一个普通零件，在两个容易识别的位置添加两条手填批注。
- 验收材料：可导入的 JSON、实际导出的 PNG、复现步骤和联调截图。

## 2. 现有代码分析

### 当前实现（按调用顺序）

1. **模型进入视口**：默认编辑器走 preview 通道。`App.tsx` 的 socket `preview` 事件调用 `parsePreview`，再调用 `SceneView.loadPreview`；`SceneView.loadPreview` 转给 `BRepRenderer.loadPreview`。另有一条 `.scadpkg` 包通道 `SceneView.loadScene` / `BRepRenderer.loadScene`，默认编辑器当前不走它。
2. **节点与几何**：`BRepRenderer.loadPreview` 为每个 preview 节点建立 `THREE.Group`，用 `placementMatrix(item.transform)` 设置姿态，并在 `userData` 写入 `nodeId`、`definitionId`、`partKey`。节点局部坐标是 glTF 米；`modelRoot` 旋转后世界坐标是 CAD 米、+Z 朝上。
3. **点选**：`SceneView` 构造时绑定 `bindClickSelection`；点击调用 `SceneView.pick`，射线命中后返回 `PickResult { nodeId, entityId, mode, entity }`，再交给 `App.tsx` 的 `handlePick`。`PickResult` 当前**没有**点击点的三维坐标。
4. **相机**：`SceneView.getCameraState` 转给 `BRepRenderer.getCameraState`，返回 `position`、`target`、`up`、`fov_deg`、`width`、`height`。`CameraRig.set` 已可设置位置、目标、上方向。
5. **截图**：`SceneView.snapshotPng` 转给 `BRepRenderer.snapshotPng`；后者先 `render()`，再对 WebGPU canvas 调 `toDataURL('image/png')`。`App.tsx` 已用它把当前视口发给编码 Agent。
6. **现有标注能力**：`SceneView.buildEntityOverlays` / `addMark` 可在 `OVERLAY_LAYER` 上高亮实体，并在几何重新细分时重建；但这是选中高亮，不是带文字的箭头批注。

### zxr 设计稿提出的共享接口（尚非现有代码）

- `modelRevision`、`bindingId`、`occurrenceKey`：用于稳定标识同一模型版本和具体实例，见 zxr 稿 3.5、3.6 节和 E-02b/E-02c。
- `getInspectionPose(occurrenceKey, bindingId)`：返回装配姿态、显示姿态和 `R`，见 zxr 稿第 110 行。
- 命中记录：含 `localCadPointMm`、`displayWorldPointMeters`、`assembledCadPointMm`、`poseRevision`、`bindingId`、`epochs`，见 zxr 稿第 110 行。
- 课程 PNG / 检查记录：同帧冻结快照、Canvas2D 合成、记录只恢复相机与局部锚点批注，见 zxr 稿 3.7 节和第 118 行；zxr 明确课程 PNG/JSON 的完整捕获和恢复由 llk 对接（E-05 行）。

### 两个点名问题的源码答案

- **相机状态保存了什么**：`position`、`target`、`up`（CAD 米，+Z 朝上）、`fov_deg`、画布 `width` / `height`。**没有**保存投影类型（透视/正交）、`near` / `far`、裁剪平面、主题或模型标识。`CameraRig.set` 可恢复姿态，但 `SceneView` 还没有 `setCameraState`。
- **截图保存了什么**：只有当前 WebGPU canvas 的 PNG 像素。会包含模型、边和画在同一帧场景里的批注；当前裁剪效果是否包含取决于 qfy 的裁剪实现（待确认）。**不会**包含 HTML/DOM 浮层、`CSS2DRenderer` 标签或页面上的批注列表。截图不保存相机 JSON，两者必须分别保存。

### 问题及原因

| 问题 | 现象 / 原因 | 证据 |
| --- | --- | --- |
| 没有文字箭头批注 | 现有 `addMark` 只做实体高亮，没有文字、箭头、编辑或删除 | `editor-web/src/scene/scene-view.ts` 的 `addMark` |
| 点选没有精确落点 | `PickResult` 只有 `nodeId` / `entityId`，不能直接用于三维锚点 | `editor-web/src/scene/scene-view.ts:200` |
| 相机不能直接恢复 | 没有 `setCameraState`；`CameraState` 不含投影类型 | `brep-renderer.ts:70`、`scene-view.ts:468` |
| 截图不含 DOM 标签 | `snapshotPng` 只对 canvas 调 `toDataURL` | `brep-renderer.ts:1350` |
| 记录没有稳定版本 | preview 信封没有稳定版本；zxr 的 `modelRevision` 尚未实现，首版需要兼容层 | `src/simplecadapi/scene/preview.py:142`、zxr 稿 E-02b |
| 重载会丢批注 | `loadPreview` 会重建节点组；批注若不重建会随旧节点消失 | `brep-renderer.ts:960` |
| 拆解后锚点会错位 | 拆解改的是显示姿态，不是 preview 节点的原始 `transform` | zxr 稿 3.4 节、第 110 行 |

### 现有依赖

- 本模块调用：`SceneView`、`BRepRenderer.loadPreview`、`CameraRig.set`、`cadPointToGltf`、`parsePreview` 的节点与 `partKey`。
- 调用本模块：`App.tsx` 的 `handlePick`、`Viewport.tsx` 创建的 `SceneView`、批注面板。
- 共享状态：当前选中 `picked`、点击分发 `handlePick`、`OVERLAY_LAYER` 上的高亮；本模块新增独立的批注状态，不改现有选中状态。
- 只读复用（zxr 拟交付）：`modelRevision`、`getInspectionPose`、命中记录；交付顺序见第 5 节。
- 不依赖：默认编辑器不走 `.scadpkg` 包通道；`fetchPackage` 只在导出后才可用，不能作为保存时的版本来源。

## 3. 技术优化方案

### 一次用户操作的输入、处理与输出

以“在零件孔口旁添加一条批注并导出 PNG”为例：

1. 用户点击“添加批注”，进入批注放置模式；下一次模型点击由批注工具消费，不改当前选中。
2. 输入：zxr 的命中记录（`occurrenceKey`、`localCadPointMm`、`displayWorldPointMeters`、`poseRevision`）；E-04 未交付时退回 `PickResult` + 射线落点。
3. 处理：
   - 锚点直接存零件局部 CAD 毫米 `localCadPointMm`；兼容层另存 `nodeId` 和世界点；
   - 记录 `label_offset_local_mm`；标签偏移在创建时按面法向或相机上/右方向确定；
   - 用 `getInspectionPose(occurrenceKey, bindingId)` 取当前显示姿态，在显示位置建立批注组：锚点锥头 + 线段 + 文字标签。三者放 `OVERLAY_LAYER`，`userData.pickable = false`；
   - 若 zxr 的课程 PNG 入口要求 Canvas2D 合成，则把同一帧已确定的屏幕坐标、箭头、文字和样式交给该入口，不再另写一套导出。
4. 用户输入文字并保存；`App` 更新批注状态，`SceneView` 按 `occurrenceKey + localCadPointMm` 重建对应对象。
5. 导出 PNG：优先调用 zxr 的课程 PNG 同帧冻结快照；未交付时用现有 `snapshotPng()` 作兼容。
6. 失败行为：没点中模型时提示“请点击模型表面”；文字为空不创建；`snapshotPng` 或课程 PNG 捕获失败时提示导出失败，不下载残图。

保存记录时（优先对齐 zxr 的 v2 约定）：

- 模型标识：以 `modelRevision`、`bindingId`、`occurrenceKey` 为主，来自 zxr 的 E-02b/E-02c 接口。E-02b/E-02c 合入前，用兼容层 `previewSignature = sha256(canonicalJson(sorted [{node_id, definition_id, part_key, transform}]))` 加 `nodeId` 过渡；`partKey` 是 BREP 内容哈希（`src/simplecadapi/scene/preview.py:142`）。记录里同时保留 `modelRevision?` 和 `previewSignature?`，导入时优先校验前者。
- 相机：保存 `getCameraState()`，另加 `projection`（透视/正交）。
- 批注：保存 `id`、文字、`occurrenceKey`（兼容层同时写 `node_id`）、`entity_id` / `topologyToken`、`localCadPointMm`、`label_offset_local_mm`、`poseRevision`、`anchor_world_mm_at_save`（校验用）。

导入记录时：

1. 解析并校验 schema；
2. 有 `modelRevision` 时按 zxr 的稳定修订和 `bindingId` 校验；没有时用 `previewSignature` 兼容校验；
3. 不一致：提示“模型版本不符，请打开对应版本”，不恢复相机和批注，也不改动当前拆解/剖切状态；
4. 一致：一次事务内把拆解/剖切复位到关闭，先 `setCameraState`，再按 `occurrenceKey + localCadPointMm` 重建批注；锚点映射失败或 `poseRevision` 过期的批注标为孤立并提示，其余批注照常恢复。

### 选择理由

- **以 zxr 的姿态、修订和命中接口为共享基础**：拆解只改显示姿态，批注必须用同一套 `getInspectionPose` 才能跟随；`modelRevision` 比自算 `partKey` 更完整；命中记录已有 `localCadPointMm` 和 `poseRevision`，不再重复实现。
- **批注画进同一帧场景，导出按 zxr 的冻结快照契约**：首版把箭头/文字作为同帧 3D 标注，`snapshotPng` 天然包含；若 zxr 的课程 PNG 入口要求 Canvas2D 合成，则按其快照字段和合成规则接入，避免两套输出。
- **锚点存零件局部 `localCadPointMm`**：显示位置由 `getInspectionPose(occurrenceKey, bindingId)` 计算；拆解、复位、重开后都从同一局部锚点恢复。世界坐标只作为校验值。
- **兼容层只用于 E-02b/E-02c 合入前**：用 `previewSignature + nodeId + worldPoint` 保证首版可独立交付；接口名和校验流程与 zxr 的 `modelRevision/occurrenceKey/getInspectionPose` 保持一致，合入后直接切换，不形成第二套标准。

比较过的做法：

- 自算一套 `partKey` 签名和 `nodeId` 锚点：能先跑，但与 zxr 的 v2 标识不一致，后续迁移成本高；只保留为兼容层。
- 只存世界坐标：拆解复位后箭头位置不再对应零件，不满足联合验收第 5 步，不采用。
- 独立的 HTML/Canvas2D 批注实现：与 zxr 的同帧快照重复；若采用 Canvas2D，统一接入他的课程 PNG 入口，不再另写一套。

### 优化前后

同一输入（普通零件、两个位置、两条批注）：

- 当前：只能高亮实体；没有文字箭头、没有记录、没有可恢复的相机；截图只能由 Agent 接口取用。
- 预期：两条箭头批注固定在模型位置；旋转/缩放/拆解后仍指向原处；保存 JSON 后重开同版本导入，恢复视角、文字和锚点；可编辑、删除；导出可打开的 PNG。

### 主要技术风险与最小验证

| 风险 | 影响 | 验证办法 |
| --- | --- | --- |
| zxr 的 E-02b/E-02c 未按期合入 | 没有 `modelRevision/occurrenceKey`，记录只能用兼容层 | 兼容层 `previewSignature + nodeId`；E-02b 交付后切换，记录 schema 同时保留两套字段 |
| `occurrenceKey`/`localCadPointMm` 映射失败 | 导入后部分批注无法恢复 | 与 zxr 确认 `getInspectionPose` 对 mesh/edge/vertex 都返回局部点；失败的批注标为孤立，不阻塞其余批注 |
| `getInspectionPose` 尚未交付 | 批注无法跟随拆解显示姿态 | 首版先用节点矩阵 + `worldPoint` 兼容；E-04/E-05 交付后切到 `getInspectionPose` |
| WebGPU sprite/文字是否进入同一帧 | 导出 PNG 可能没有批注 | 实验 E-3：临时加一个 sprite，调用课程 PNG 入口核对；若要求 Canvas2D 合成则按 zxr 规则接入 |
| 剖切平面是否裁掉批注 | 批注在 PNG 中消失或错位 | 与 qfy 约定裁剪的应用范围；实验 E-4：开剖切后导出，核对箭头与标签 |
| 视口尺寸/投影变化 | 恢复视角的构图与保存时不同 | 保存 `width/height/projection`；导入时若宽高比差异过大给出提示 |
| 批注重建时机 | 预览重载后批注消失 | 在 `loadPreview` / `loadScene` 完成后调用 `rebuildAnnotations`；显示姿态变化时按 `poseRevision` 更新 |

以上 E-1 至 E-4 均为**计划执行**，实验代码放实验分支，不直接合入 `master`。

## 4. 预计代码修改范围

| 代码模块 | 文件路径 | 类或函数 | 修改类型 | 修改目的 | 潜在影响 | 修改范围确定程度 |
| --- | --- | --- | --- | --- | --- | --- |
| 检查记录 | `editor-web/src/lib/inspection-record.ts` | `InspectionRecord`、`parseInspectionRecord`、`modelRevision` / `previewSignature`（拟新增） | 新增 | IA-01、IA-05 | 仅 App 保存/导入调用；schema 同时兼容 zxr 的 v2 标识 | 已确定（格式按本稿） |
| 锚点数学 | `editor-web/src/lib/annotation-anchor.ts` | `localCadPointMm` ↔ 显示/世界/屏幕、`poseRevision`（拟新增） | 新增 | IA-02、IA-04 | 仅批注层调用；显示姿态来自 zxr 接口 | 已确定 |
| 三维批注层 | `editor-web/src/scene/annotation-layer.ts` | `AnnotationLayer`（拟新增） | 新增 | IA-04 | `SceneView` 持有；不改渲染器管线 | 已确定 |
| 视口扩展 | `editor-web/src/scene/scene-view.ts` | `setCameraState`、`setAnnotations`、`rebuildAnnotations`；`PickResult` 增加可选 `worldPoint`（仅兼容） | 修改 | IA-03、IA-04、IA-05 | `PickResult` 为共享类型；新增字段向后兼容，zjc 的测量可只读复用 | 已确定，需 zjc 确认 |
| 相机状态 | `editor-web/src/scene/renderer/brep-renderer.ts` | `CameraState`、`getCameraState` | 修改 | IA-03 | 增加可选 `projection` 字段；现有唯一调用方为 `SceneView` | 已确定 |
| 相机控制 | `editor-web/src/scene/camera-rig.ts` | `CameraRig.set` | 只读复用 | IA-03 | 不修改；用现有姿态设置恢复相机 | 已确定 |
| 预览数据 | `editor-web/src/lib/preview.ts`、`src/simplecadapi/scene/preview.py` | `PreviewNode.partKey`、`part_key` | 只读复用 | IA-01 | 仅兼容层读取 BREP 内容哈希 | 已确定；仅过渡使用 |
| zxr 拆解姿态与命中 | `editor-web/src/scene/explode-pose.ts`、`editor-web/src/lib/explode-steps.ts`、`src/simplecadapi/editor/server.py`（均按 zxr 稿拟新增/修改） | `getInspectionPose`、命中记录、`modelRevision`、`bindingId`、`occurrenceKey` | 只读复用 | IA-01、IA-02、IA-04、IA-05 | 依赖 zxr 的 E-02b/E-02c/E-04/E-05；llk 不改其实现 | 待确认（接口与交付顺序） |
| 批注面板 | `editor-web/src/components/AnnotationsPanel.tsx` | `AnnotationsPanel`（拟新增） | 新增 | IA-04、IA-05、IA-06 | 由 App 渲染在视口浮层 | 已确定 |
| 应用接线 | `editor-web/src/App.tsx` | `handlePick`、批注状态、保存/导入/导出回调 | 修改 | IA-04、IA-05、IA-06 | 与 zjc 的测量、zxr 的工具切换共用点击分发 | 预计，需与 zjc、zxr 约定一次点击只交给当前工具 |
| 国际化 | `editor-web/src/i18n/locales/zh-CN.json` | 新文案 | 修改 | 面板与提示 | 无行为影响 | 已确定 |
| 测试 | `editor-web/src/lib/inspection-record.test.ts`、`annotation-anchor.test.ts`、`scene/camera-state.test.ts` | 新增用例 | 新增 | IA-01 至 IA-03 | 无 | 已确定 |

- **涉及公共接口/数据结构**：
  - `InspectionRecord`（首版 `sca-inspection-record-1`）：
    - `model: { notebook, modelRevision?, bindingId?, previewSignature? }`；
    - `camera: { position, target, up, fov_deg, projection, width, height }`；
    - `annotations: AnnotationRecord[]`。
  - `AnnotationRecord`：`{ id, text, occurrenceKey?, nodeId?, entityId?, topologyToken?, localCadPointMm, label_offset_local_mm, poseRevision?, anchor_world_mm_at_save }`。
  - `CameraState.projection?: 'perspective' | 'orthographic'`（可选；缺省按透视）。
  - `PickResult.worldPoint?: [number, number, number]`（CAD 世界米，可选，仅 E-04 未交付时的兼容字段）。
  - `SceneView.setCameraState(state)`、`SceneView.setAnnotations(records)`、`SceneView.rebuildAnnotations()`；`getCameraState`、`snapshotPng` 签名不变。
  - 只读复用 zxr 的 `getInspectionPose(occurrenceKey, bindingId)` 与命中记录；不修改其字段。
- **跨模块调用调整**：本模块向 zxr 的 v2 接口对齐；E-02b/E-02c/E-04/E-05 未合入时保留兼容层；不改服务端、不改 kernel、不改 `.scadpkg` 包格式。
- **大规模重构**：无。批注层独立于 `BRepRenderer`，不改材质、AO 或边线管线。

## 5. 跨模块影响分析

| 相关模块 / 作者 | 依赖或影响的行为 | 是否要改对方代码或破坏现有接口 | 潜在冲突 | 所需前置支持 / 待评审问题 |
| --- | --- | --- | --- | --- |
| zxr · 分步拆解 | **本模块的共享基础**：`modelRevision`、`getInspectionPose`、命中记录 | 不改对方代码；只读复用 | 若 E-02b/E-02c/E-04/E-05 延迟，llk 只能用兼容层；若拆解改独立绘制组而不更新原节点矩阵，批注必须走 `getInspectionPose` | 请 zxr 明确 E-02b/E-02c/E-04/E-05 的交付顺序；确认 `getInspectionPose` 对 mesh/edge/vertex 都返回 `localCadPointMm`、`displayWorldPointMeters`、`poseRevision` |
| zxr · 课程 PNG/JSON 提案 | 同帧冻结快照、Canvas2D 合成；记录只恢复相机与局部锚点批注，拆解/剖切复位 | 不改对方代码；课程 PNG/JSON 的完整实现由 llk 负责（zxr E-05 行也这样写） | llk 首版想用同帧 3D 标注，zxr 写的是 Canvas2D 合成 | 请 zxr 明确 Canvas2D 是否强制；若强制，llk 按其快照字段和合成规则接入；快照字段与失败重试规则待评审 |
| zjc · 三维测量 | 共用 `handlePick` 和 `SceneView.pick`；一次点击只能交给当前工具；命中记录可与测量共用 | 不改对方代码；`PickResult.worldPoint` 仅作兼容 | 若两边都改 `handlePick` 分支或都要求精确落点，可能重复射线 | 约定：批注模式优先消费点击；测量优先复用 zxr 的命中记录，`worldPoint` 只作 fallback。需 zjc 确认 |
| qfy · 交互剖切 | 裁剪是否作用于批注层；PNG 是否保留裁剪 | 不改对方代码；批注材质需按裁剪方式配置 | 全局裁剪平面可能把箭头/标签一起裁掉；裁剪后隐藏边不应被点选 | 需 qfy 说明裁剪实现（全局平面还是按材质）；约定批注层是否排除裁剪。联合验收第 4 步验证 |
| zjc · 集成负责人 | JSON/PNG 交付物与联合验收第 4、5 步 | 否 | 记录格式、版本标识、`modelRevision` 与兼容层的口径需统一 | 评审并确认 `InspectionRecord` 字段、`modelRevision`/`previewSignature` 的切换顺序 |
| App / Viewport | `SceneView` 新增方法与 `PickResult` 字段 | 否，新增/可选 | `handlePick` 与现有进行中操作、对话框、草图模式的分支顺序 | 在 `handlePick` 最前面判断批注模式，其余分支不变 |
| 服务端 / kernel | 首版不依赖；模型标识优先来自 zxr 的 `modelRevision`，兼容层用 preview `partKey` | 否 | 若 `modelRevision` 未合入且 `partKey` 不稳定，需要 zjc 协调升级顺序 | 实验 E-2 与 zxr E-02b 交付结果决定；如升级需 zjc 协调 |

按关联检查的场景：

- **批注与测量共用点选**：一次点击只触发当前工具；批注模式不改变选中；两者优先共用 zxr 的命中记录。
- **剖切后批注**：在可见孔口旁添加批注，导出 PNG 必须保留裁剪效果和批注；已裁掉的边不应被点选（由 qfy 的行为保证）。
- **拆解后批注**：拆解显示状态下，批注按 `getInspectionPose` 的显示姿态放置，箭头跟随零件；复位并重开同版本后导入，拆解/剖切被复位，箭头回到零件的装配位置，而不是保存时的拆解位置。
- **PNG 一致性**：按 zxr 的同帧冻结快照导出，保留当前视角、裁剪和批注；若要求 Canvas2D 合成，批注文字和锚点由该入口统一合成，页面浮层不进入 PNG。
- **版本不符**：优先校验 `modelRevision + bindingId`；兼容层校验 `previewSignature`；不匹配时不恢复相机和批注，也不改动当前状态。

## 6. 开发任务拆分

| 任务编号 | 任务名称 | 任务目标 | 开发内容 | 涉及代码范围 | 前置依赖 | 冲突或风险 | 预期成果 | 验收标准 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| IA-01 | 记录格式与版本校验 | 固定 JSON 结构，优先对齐 zxr 的版本标识 | 定义 `InspectionRecord` / `AnnotationRecord`；实现解析、校验、`modelRevision` 校验和 `previewSignature` 兼容层 | `editor-web/src/lib/inspection-record.ts` 及测试 | zxr E-02b 接口（只读）；未合入则用兼容层 | `modelRevision`/`previewSignature` 口径 | 可复用的记录模块和单元测试 | 同一 `modelRevision` 两次通过；兼容层下同一 preview 两次得到同一签名；几何变化后版本校验失败 |
| IA-02 | 锚点数学 | 锚点在 `localCadPointMm`、显示、世界、屏幕间可逆 | 实现局部点 ↔ 显示姿态 ↔ 世界 ↔ 画布像素；处理 `poseRevision` | `editor-web/src/lib/annotation-anchor.ts` 及测试 | zxr E-04/E-05 的 `getInspectionPose`；未合入则用节点矩阵 | 坐标轴/单位写错 | 纯函数与测试 | 局部→显示→局部往返误差 ≤ `1e-6 mm`；同一相机下像素差 ≤ 2 px |
| IA-03 | 相机保存与恢复 | 重开后可回到保存视角 | `CameraState` 增加可选 `projection`；`SceneView.setCameraState` 调用 `preferProjection`、设置 fov、`CameraRig.set` | `scene-view.ts`、`brep-renderer.ts` 及测试 | 无 | 正交/透视切换；视口尺寸变化 | 方法、类型和测试 | `get → set → get` 的 position/target/up/fov 在容差内一致；投影类型保持 |
| IA-04 | 三维批注层与面板 | 用户可添加、编辑、删除带箭头文字批注 | 批注组（锥头、线段、文字）、`SceneView.setAnnotations/rebuildAnnotations`、`AnnotationsPanel`、`handlePick` 分支；按 `getInspectionPose` 跟随显示姿态 | `scene/annotation-layer.ts`、`scene-view.ts`、`components/AnnotationsPanel.tsx`、`App.tsx` | IA-02；zxr E-04/E-05 | 与 zjc/zxr 共用点击；与 qfy 裁剪 | 可操作的批注 UI 与三维对象 | 同一零件两条批注；旋转/缩放/拆解后箭头仍指向原模型位置；编辑、删除生效 |
| IA-05 | JSON 保存/导入与版本校验 | 检查记录可保存、重开、恢复 | 下载 JSON；文件导入；`modelRevision`/兼容层校验；版本不符提示；事务性复位拆解/剖切；恢复相机与批注 | `App.tsx`、`lib/inspection-record.ts`、`AnnotationsPanel.tsx` | IA-01、IA-03、IA-04；zxr E-02b/E-04 | 版本判定口径；孤立锚点 | 可导入的 JSON 和提示 | 保存后关闭、重开同版本、导入：恢复视角、两条文字和锚点；可继续编辑/删除；版本不符时提示且不导入 |
| IA-06 | 课程 PNG 导出与联调 | 按 zxr 的同帧冻结快照导出 PNG | 接入课程 PNG 入口；转 Blob 下载；与 qfy 剖切、zxr 拆解联调；Canvas2D 合成按 zxr 规则 | `App.tsx`、`AnnotationsPanel.tsx`、课程 PNG 入口（zxr E-05） | IA-04、IA-05；zxr E-05 | 裁剪裁掉批注；同帧捕获失败 | 实际 PNG 和复现步骤 | PNG 可打开；同视角下模型、裁剪、两条批注与页面一致；联合验收第 4 步通过 |

## 7. 测试与验收方案

| 验证目的 | 样例与复现步骤 | 当前结果与优化后的通过条件 | 测试及证据 |
| --- | --- | --- | --- |
| 功能正确、达到目标 | 普通零件，在两个容易识别的位置添加两条手填批注；旋转、缩放后截图 | 当前：无批注功能。优化后：箭头始终指向同一模型位置；文字可读 | 实机截图；`annotation-anchor` 单元测试；像素差 ≤ 2 px |
| 拆解显示姿态 | 打开 U 形装配，执行一步拆解，在移动后的零件上加批注；继续步进、回退、复位 | 当前：无批注。优化后：箭头跟随 `getInspectionPose` 的显示位置；复位后回到装配位置；不指向空气 | 实机截图；`localCadPointMm` 世界点容差 ≤ `0.01 mm` |
| 记录恢复 | 保存 JSON → 关闭模型 → 重开同一版本 → 导入 | 当前：无记录。优化后：`modelRevision` 通过，恢复保存时的相机视角、两条文字和锚点；拆解/剖切复位；可编辑/删除 | 可导入 JSON、导入前后截图；`getCameraState` 容差对比；世界点容差 ≤ `0.01 mm` |
| 兼容层 | E-02b/E-02c 未合入时，用 `previewSignature + nodeId` 保存并重开导入 | 优化后：同版本通过，几何变化时提示版本不符 | 单元测试 + 实机复现 |
| 课程 PNG 导出 | 在拆解/剖切/批注状态导出 PNG，打开图片 | 当前：只能由 Agent 内部取图。优化后：图片可打开，包含同视角、当前拆解/剖切效果和两条批注 | 实际 PNG；与页面截图逐步核对；同帧捕获失败可重试 |
| 异常或边界 | 版本不符、`occurrenceKey` 映射失败、空文字、未点中模型、损坏 JSON、重复导入、节点缺失、视口宽高比变化、正交相机 | 预期：版本不符提示“打开对应版本”且不导入；映射失败/孤立批注有提示；空文字/未点中不创建；损坏 JSON 有错误提示；重复导入不产生重复批注；宽高比变化时构图可能不同但箭头仍指对位置 | 人工复现步骤 + 单元测试；错误提示截图 |
| 已有功能回归 | 选中、测量点选、草图模式、进行中操作、拆解、剖切、Agent 视口截图 | 优化后：这些行为继续成立；一次点击只交给当前工具；批注对象不可被选中 | `npm run typecheck`、`npm test`、`npm run build`；人工回归清单 |
| 记录与截图各自保存的内容 | 读取 `getCameraState` 与课程 PNG 入口返回值 | 记录包含 position/target/up/fov/projection/width/height 和 `modelRevision`/兼容签名；PNG 只含画布像素；DOM 面板不进入 PNG | 单元测试 + 导出的 JSON/PNG 对照 |

- **暂时无法量化的指标**：“箭头指向同一位置”最终由人工截图核对。替代判据：保存前后同一 `occurrenceKey + localCadPointMm`（兼容层下 `node_id + anchor_local_mm`）的显示世界点误差 ≤ `0.01 mm`；恢复相机后投影到画布的像素差 ≤ 2 px；文字在默认视口缩放下可读。
- **尚未执行的验证**：实验 E-1（相机往返）、E-2（兼容层 `partKey` 重开稳定性）、E-3（批注进入同帧 PNG）、E-4（剖切与批注）均标为**计划执行**；另计划与 zxr 联调 E-02b/E-02c/E-04/E-05 的 `modelRevision`、`getInspectionPose` 和命中记录接口。完成后把版本、步骤和结果补入本节。
- **证据位置**：`editor-web/` 下的 `npm run typecheck`、`npm test`、`npm run build` 输出；实机截图、导出的 JSON、导出的 PNG 和逐步复现说明。

## 附：提交说明

- 首版在 zxr 的 E-02b/E-02c/E-04/E-05 合入前，用 `previewSignature + nodeId + worldPoint` 兼容层独立交付；合入后切换正式接口。
- 需 zxr 确认：`modelRevision`、`getInspectionPose`、命中记录的字段和交付顺序。
- 需 zjc 确认：记录 schema、版本切换顺序、一次点击只交给当前工具。
- 首版不覆盖：把拆解/剖切状态写入 JSON；JSON 只恢复相机和批注。
- 以上均为待确认项，统一评审时确认；确认前不阻塞独立样例。
