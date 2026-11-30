# 模块 D：Web 编辑器、渲染与几何交互

**本目录**：`research/modules/editor/`，属于 SimpleCADAPI 四模块分组调研中的模块 D。只维护本目录，不修改 `research/` 公共文档与其他会话的 `modules/agent/`。

**源码基线**：Git `master` / `389d430667679d5fda3188956b023542aa4237f2`（`## master...origin/master`，无未提交变更）。源码位于同级 `../../../SimpleCADAPI/`，本目录通过相对链接指向它。

**模块边界**（依源码实际结构划定，非机械逐项）：
- 前端 `editor-web/`（React + TypeScript + Three.js/WebGPU）与后端 `src/simplecadapi/editor/`、`scene/`、`runtime/live.py` 之间的通信协议与场景数据。
- B-Rep → 三角网格的离散化（`src/cpp/src/io/mesh.cpp` + `scene/preview.py`）。
- Three.js 渲染管线、相机、光照、场景管理。
- LOD、BVH、实例化、增量传输等既有性能机制。
- 射线拾取、几何实体映射、面/边/顶点选择。
- QL 选择写回、ElementRef 稳定引用、Agent 协作。
- 装配实例识别与局部/世界坐标变换。

**文档索引**：

| 文档 | 回答的问题 |
| --- | --- |
| [architecture.md](architecture.md) | 模块由哪些部件组成、前后端如何分工、两条场景表示 |
| [mechanisms/preview-pipeline.md](mechanisms/preview-pipeline.md) | B-Rep 如何变三角网格，预览如何增量传输与按需细化 |
| [mechanisms/rendering.md](mechanisms/rendering.md) | WebGPU 渲染、相机、光照、边显示、实例化渲染 |
| [mechanisms/picking.md](mechanisms/picking.md) | 射线拾取如何还原面/边/顶点，选择模式与坐标变换 |
| [mechanisms/selection-writeback.md](mechanisms/selection-writeback.md) | 拾取如何写成 QL cell / ElementRef，Agent 如何读取 |
| [cases/face-pick-roundtrip.md](cases/face-pick-roundtrip.md) | 一次面拾取从前端点击到 notebook 写回的完整调用链 |
| [findings.md](findings.md) | 本轮发现的问题线索与对 ED-01 的进一步认识 |
| [open-questions.md](open-questions.md) | 尚未弄清楚、下一轮值得查的问题 |
| [research-log.md](research-log.md) | 调研记录、证据范围与未覆盖之处 |
| [problems/](problems/README.md) | 第二轮候选问题索引（P01–P09，含实测验证） |
| [probes/round2-headless.py](probes/round2-headless.py) | 第二轮无头验证探针（可复现） |

**与公共文档的关系**：高层架构与数据流已在 `research/architecture/`、`research/opportunities/editor-interaction.md` 覆盖；本目录只深入模块 D 的实现细节、调用链与新发现，重复处用相对链接指向公共文档，不重述。

**调研结论摘要**：模块 D 由「轻量实时预览（`SCAPREV1`）」与「持久产品包场景（scene-2.0 GLB）」两条表示组成，共享同一套 Three.js 渲染组件 `BRepRenderer`。核心交互链路是：kernel 里 `live_preview` 用 OCCT 离散出带拓扑映射的网格 → 经 `PartStore`/`WsHub` 按页面增量推送到浏览器 → `SceneView` 用 BVH 加速射线拾取还原实体 → `selection.set` 把拾取写成几何 QL cell 自动保存。普通拾取写回的是「几何位置」而非「实例或拓扑身份」，这是 ED-01 的根因；稳定引用 `ElementRef` 只在（默认关闭的）手工建模路径用于特征选择，且同样锚定特征而非装配实例。

**第二轮（已验证）**：在 [problems/](problems/) 下把第一轮线索收拢为 P01–P09 并按「几何交互 / 渲染性能 / 用户体验」分级。无头 SDK 实测（[probes/round2-headless.py](probes/round2-headless.py)）**确认**：P01 装配实例语义缺失（双实例共享 `entity_id`、QL 无 occurrence 概念）、P02 固定 ±0.1mm 容差致亚毫米对称面冲突（got 2）、P03 几何 QL 改参后失效（got 0）、P04 预览缺特征溯源 `source`、P08 线性扫描实测可忽略。P05–P07 需浏览器测量，P09 待环境允许。详见 [problems/README.md](problems/README.md)。
