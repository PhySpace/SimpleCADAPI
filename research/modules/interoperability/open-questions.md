# 尚未厘清与下一轮优先级

## 已厘清（本轮解决）

- 操作图/表达式/增量/帧的数据结构与序列化。
- PartDefinition/AssemblyDefinition/Feature Graph 工件/拓扑快照/几何接口/`.scadpkg` v3 的完整结构与校验链。
- Model JSON 结构与重放执行器。
- 三个翻译器的能力模型与 FreeCAD 的原生特征/表达式绑定机制。
- STEP AP242 的保真边界。
- IR-01 的根因机制（`patterns.cpp` 会话内展开）与翻译侧后果。

## 未厘清（待下一轮）

### Q1 — IR-01 最小对照：图级 / 目标 CAD 级改参的响应差异

把「记录层保留 `count` 参数」与「从 `solid.pattern.*` 痕迹反推原生阵列」两条路径分别做最小验证：同一模型改 8→6，对照「固定图可重放」「图上单参可编辑」「目标 CAD 上有原生阵列且下游圆角仍更新」。入口：[cases/flange-radial-pattern.md](cases/flange-radial-pattern.md)、[`patterns.cpp#L68-L109`](../../../SimpleCADAPI/src/cpp/src/ops/features/patterns.cpp#L68-L109)。

### Q2 — IR-02 真实目标 CAD 验收

在有许可证的环境用「草图 → 拉伸 → 孔 → 圆角」部件 + 同源 STEP 对照，先校验体积/尺寸/孔位/外形，再改上游直径、保存重开，检查原生树类型、参数绑定、下游重算与几何是否跟随。可先用 FreeCAD 比较，但结果不能代替 SolidWorks/Fusion。入口：[`../../opportunities/interoperability.md#ir-02`](../../opportunities/interoperability.md)。

### Q3 — F3 倒角/圆角的边重选稳定性

`_selected_indices_from_nodes` 在拓扑变化（孔数变化、边相切）后，`(idx+1, radius)` 是否仍指向原边？需要一个能改上游参数的模型做最小对照。入口：[`emitters/booleans.py#L132-L150`](../../../SimpleCADAPI/src/simplecadapi/translator/freecad_translator/emitters/booleans.py#L132-L150)、[`recording/serializer.py`](../../../SimpleCADAPI/src/simplecadapi/recording/serializer.py) 的 `_resolve_*_from_indices`。

### Q4 — F1/F2 的参数与约束可编辑覆盖率

做一张「每个 canonical op → FreeCAD 是否 NATIVE、参数是否绑定表达式」的对照表，量化「改参」在 FreeCAD 的真实覆盖；草图约束的 `METADATA_ONLY` 是否影响常见「草图驱动」流程。入口：[`codegen.py#L64-L152`](../../../SimpleCADAPI/src/simplecadapi/translator/freecad_translator/codegen.py#L64-L152)、[`capabilities.py`](../../../SimpleCADAPI/src/simplecadapi/translator/freecad_translator/capabilities.py)。

### Q5 — 重放/翻译几何与缓存 B-Rep 的一致性

`materialize_definition` 用缓存 B-Rep，重放/翻译重新求值几何，二者数值差异多大、`_validate_replayed_topology_roles` 等校验能兜住多少？入口：[`assembly_io.py#L743-L817`](../../../SimpleCADAPI/src/simplecadapi/artifacts/assembly_io.py#L743-L817)、[`serializer.py#L2878`](../../../SimpleCADAPI/src/simplecadapi/recording/serializer.py#L2878)。

## 本轮未覆盖（诚实声明）

- 未运行任何命令复现（纯静态阅读），IR-01/IR-02 的证据层级保持「源码事实 + 第三阶段实测」。
- 未读 `fusion360_translator/compiler.py`（4118 行）全文，只掌握其 facade 与能力表；其 `gsm` 选择与 TemporaryBRep/源内核回退的细节留待下一轮。
- 未读 `design-docs/{topo-naming-research,stable-refs-design}.md` 全文（稳定引用/拓扑命名更多属模块 D 编辑器的拾取与选择范畴，本轮只在 `TopoDelta`/lineage 与跨平台选边的交界处引用）。
- 未读 C++ `reactive/recompute.cpp`、`session.cpp`、`record.cpp` 全文（录制/重算的运行时细节更多属模块 B）。
- 未构建本 commit 的原生模块，未逐字节核对已安装 SDK 与本地 checkout 的原生二进制一致。
