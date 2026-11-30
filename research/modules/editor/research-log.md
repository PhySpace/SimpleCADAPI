# 调研日志（模块 D）

## 基线与环境

- **源码基线**：Git `master` / `389d430667679d5fda3188956b023542aa4237f2`（`ci(release): accept a .postN tag`）。开始时 `git rev-parse HEAD` 一致、`git status --short --branch` 为 `## master...origin/master`，无未提交变更、未拉取/切换分支。
- **位置**：源码 `SimpleCADAPI/`，本知识库 `research/modules/editor/` 与仓库并列；源码引用用相对链接。
- **运行环境**：Windows 11；已装 `simplecadapi 2.3.0.post1`（`E:/CAD/.venv`）。本轮**未运行**任何命令验证——纯静态阅读，与上一轮 headless smoke test 不同。

## 阅读范围与证据层级

本轮区分四类证据：**官方注释/docstring**、**源码事实**（类/函数/行号）、**测试阅读**（设计与预期行为，非执行结果）、**推测**（标注为线索，见 findings.md）。

### 前端 `editor-web/src/`

- `scene/renderer/brep-renderer.ts`（1398 行，全文）：`BRepRenderer` 的材质/光照/GTAO/相机/边显示/拟合/生命周期；`loadPreview`/`loadScene` 两条加载路径；`updateLod`/`swapPart`/`rebuildInstances` 的 LOD 与实例化；`buildPreviewPart` 合成侧车。
- `scene/scene-view.ts`（483 行，全文）：`SceneView` 拾取/选择模式/标注；`pick` 的面/边/顶点实体映射；`faceFrameMm`/`modelVertices`/`modelBoundsMm`。
- `scene/bvh.ts`、`scene/lod.ts`：BVH 加速与 LOD 纯函数。
- `scene/cad-three.ts`、`scene/camera-projection.ts`、`scene/camera-fit.ts`、`scene/camera-rig.ts`：坐标换算、材质、正交/透视、拟合、相机控制。
- `scene/scene2.ts`、`scene/product-package.ts`、`scene/layers/{index,pick}.ts`：类型、包校验解包、草图覆盖层命中。
- `lib/preview.ts`、`lib/envelope.ts`、`lib/api.ts`、`lib/selection.ts`、`lib/selection-anchor.ts`、`lib/manual-mode.ts`、`lib/features.ts`：预览解码、WS 信封、REST、选择负载、手工模式开关、稳定引用类型。
- `App.tsx`（节选 560–670）：`handlePick`、写回 effect、`entity.info` 触发。

### 后端 `src/simplecadapi/`

- `scene/preview.py`（630 行，全文）：`PartPreview`/`PreviewScene`、`preview_solid`/`_vertex_buffers`、`compile_preview`/`compile_open_bodies`/`add_surfaces`、`encode_preview`/`refine_preview`、`entity_info`。
- `editor/selection.py`（147 行，全文）：`selector_conditions`/`selector_expression`/`selection_cell_code`。
- `editor/preview_parts.py`（148 行，全文）：`PartStore`/`parse_preview`。
- `editor/ws.py`（109 行，全文）：`WsHub`/`preview_frame`。
- `runtime/live.py`（532 行，重点 294–393、477–494）：`_live_scene`/`live_preview`/`publish_preview`/`preview_entity_info`/`preview_refined`。
- `editor/server.py`（2535 行，节选）：`dispatch_command`（entity.info/selection.set/param.set/export.request）、`_set_selection`/`_write_selection`/`snapshot`、`push_preview`/`refine_preview`/`studio_*`/`ws_endpoint`/路由表。
- `editor/features.py`（节选 1028–1089）：`selection_recipe` 与稳定引用配方。
- `ref.py`（节选）：`ElementRef` 字段与解析，确认 `occurrence` 是特征内 op 次序、无 component。

### C++ 原生层

- `cpp/src/io/mesh.cpp`（355 行，重点 35–92、224–258）：`meshed_copy`/`extract_face`/`build_solid_trimesh`，OCCT `BRepMesh_IncrementalMesh` 与 `face_triangle_ranges` 的 topo 映射。

### 测试（阅读，未执行）

- `test/test_preview_lod.py`、`test/test_incremental_preview.py`：LOD 与增量传输的行为覆盖。
- `editor-web/src/scene/{lod,camera-fit,camera-projection}.test.ts`、`lib/preview.test.ts`：前端纯函数覆盖。
- 未读全：`test/test_editor.py`（1657 行，只定位到 `_set_selection`/`selection_cell_code` 相关断言的存在）、`test/test_scene_preview.py`（借公共文档结论）。

## 关键结论出处速查

| 结论 | 锚点 |
| --- | --- |
| 预览不投影成定义、直接看 solid | [live.py:325–337](../../../SimpleCADAPI/src/simplecadapi/runtime/live.py#L325-L337) |
| 零件按内容寻址、免费复用 | [preview.py:142–154](../../../SimpleCADAPI/src/simplecadapi/scene/preview.py#L142-L154) |
| 三角形范围 ↔ 源 topo_id | [mesh.cpp:240–245](../../../SimpleCADAPI/src/cpp/src/io/mesh.cpp#L240-L245) |
| 顶点/法线拆分 | [preview.py:230–259](../../../SimpleCADAPI/src/simplecadapi/scene/preview.py#L230-L259) |
| 三级增量去重 | [live.py:364–393](../../../SimpleCADAPI/src/simplecadapi/runtime/live.py#L364-L393)、[ws.py:43–65](../../../SimpleCADAPI/src/simplecadapi/editor/ws.py#L43-L65)、[preview.ts:112–132](../../../SimpleCADAPI/editor-web/src/lib/preview.ts#L112-L132) |
| LOD 只升不降、单零件封顶 | [lod.ts:1–27](../../../SimpleCADAPI/editor-web/src/scene/lod.ts#L1-L27) |
| 面拾取 faceIndex*3 → face_groups | [scene-view.ts:247–249](../../../SimpleCADAPI/editor-web/src/scene/scene-view.ts#L247-L249) |
| 普通写回=几何 QL、组件=字符串 | [selection.py:84–111](../../../SimpleCADAPI/src/simplecadapi/editor/selection.py#L84-L111) |
| ElementRef 无 component、occurrence 非装配 | [ref.py:140–372](../../../SimpleCADAPI/src/simplecadapi/ref.py#L140-L372)、[features.py:1033](../../../SimpleCADAPI/src/simplecadapi/editor/features.py#L1033) |
| 手工建模默认关闭 | [manual-mode.ts:1–6](../../../SimpleCADAPI/editor-web/src/lib/manual-mode.ts#L1-L6) |

## 第二轮：问题验证（无头 SDK 实测）

- **范围**：按第二轮 `d.md`，对第一轮 F-01~F-08 做源码深挖 + 无头实测，产出 [problems/](problems/README.md) 的 P01–P09 与 [probes/round2-headless.py](probes/round2-headless.py)。
- **新增源码阅读**：`ql/scope.hpp`、`ql/reference.hpp`、`ql/selector.hpp`、`product/resolve.hpp`、`product/geo_selector.cpp`、`ql.py`、`topology/element_ref.py`（全文）、`_glue/compat.py`（occurrence placement 相关）。
- **关键源码结论**：QL `Scope` = `Shape | [Shape]`（无 occurrence）；`ql.ref`/`ElementRef` 按 shape 历史解析、`occurrence` 是特征内 op 次序、`_FACTORY` 无 component；occurrence-aware 的只有连接器 `resolve_connector`。

| 实测命令（`python -I`） | 结论 |
| --- | --- |
| 双实例装配 `compile_preview` | 两节点共享 `part_key`/`entity_id`（`entity/P/face/face_N`），只差 `node_id`（`node/A/c0` vs `node/A/c1`）→ P01 |
| 面拾取 QL `resolve(solid)` | 只对 solid 解析、无实例语义 → P01 |
| `make_box_rsolid(0.05,10,10)` 的 +X 面 QL | `expected exactly 1 face(s), got 2` → P02（固定 ±0.1mm 容差跨尺度失效） |
| 改参后重解析旧面 QL | height 10→12 → `got 0`；width 10→10.2 → 仍命中 1（窗口内）→ P03 |
| `entity_info` keys | 无 `source` → P04 |
| `entity_info` 计时（6 面） | ~68µs/次；`_iter_faces()` 枚举 ~2.8µs/次（~0.5µs/面）→ P08 可忽略 |

- **更正**：第一轮「bspline 只按 geom.type」不成立（`entity_info` 总返回 centroid/area，bspline 面也带 center/area 条件）；F-04 真根因是固定绝对容差。
- **环境**：本会话早前 `sca edit` 后台进程被系统因**内存不足**终止，本轮未运行浏览器/GPU 测量（P05–P07、P09 记录限制与实验方案）。

## 未覆盖与下一轮

见 [open-questions.md](open-questions.md) 与 [problems/README.md](problems/README.md)。已无头确认：P01/P02/P03/P04（可复现），P08 实测可忽略。仍待浏览器：P05/P06/P07（需 GPU 测量，各文档已给实验方案）、P09（交互体验）。下一轮若选题，优先从 P01 入手，并按其「验收指标」做双实例浏览器端到端。
