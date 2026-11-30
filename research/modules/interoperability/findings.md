# 问题线索与对候选问题的进一步认识

本轮为纯静态阅读（未运行复现）。证据分层沿用公共规范：**源码事实**（类/函数/行号）、**测试阅读**、**推测/线索**（标注待验证）。不把设计限制直接认定为缺陷，不把已有功能误认为缺失。

## 对 IR-01 的深化（孔阵意图展开）

- **机制已定位**：[`src/cpp/src/ops/features/patterns.cpp#L68-L109`](../../../SimpleCADAPI/src/cpp/src/ops/features/patterns.cpp#L68-L109)。`recording_session_active()` 时，`radial_pattern_rsolidlist` 把 `count` 个副本展开为逐副本 `translate_shape`/`rotate_shape`，`count`/`total_rotation_angle` 以 `step*i` 常量进入节点；只有**会话外**才 `record_operation` 成单条 `radial_pattern`。见 [cases/flange-radial-pattern.md](cases/flange-radial-pattern.md)。
- **痕迹存在但不可编辑**：每个副本带 `solid.pattern.radial` tag 与 `geo.pattern={type,index}` 元数据（`patterns.cpp#L13-L21`），但「孔数/总转角」这个参数本身不进入图。
- **翻译侧无阵列映射**：三个后端都没有阵列 emitter，`make_translate_rshape`/`make_rotate_rshape` 在 FreeCAD 里折叠成 placement 或 `App::Link`（[`emitters/transforms.py#L50-L123`](../../../SimpleCADAPI/src/simplecadapi/translator/freecad_translator/emitters/transforms.py#L50-L123)）。因此即便目标 CAD 有原生阵列，当前链路上也没有「阵列节点」可映射。

> 结论不变：IR-01 是**功能缺口**（此示例图中未保留该编辑语义），根因在「记录层展开 + 翻译层无阵列节点」两层。可深化的方向：在记录层为 `radial_pattern` 保留 `count`/`total_rotation_angle` 参数节点，或让翻译器从 `solid.pattern.*` 痕迹反推原生阵列。

## 对 IR-02 的深化（脚本生成 ≠ 原生特征树）

- **能力模型是机器可读的静态声明**：`SupportLevel ∈ {NATIVE, EMULATED, METADATA_ONLY, UNSUPPORTED}`（[`translator/types.py`](../../../SimpleCADAPI/src/simplecadapi/translator/types.py)），三后端逐 op 声明（见 [translators.md](mechanisms/translators.md) 能力矩阵）。`EMULATED`/`METADATA_ONLY` 是「能力声明」，不自动等于「没原生特征」，但也明确不承诺等价原生树。
- **三后端差距很大**：
  - FreeCAD 几何大多 `NATIVE`（`Part::*` 特征），并有 Spreadsheet 表达式绑定；
  - SolidWorks/Fusion 几何整体 `EMULATED`、产品语义 `METADATA_ONLY`；
  - 装配约束（fixed/revolute/…）FreeCAD 声明 `NATIVE`（有 JointObject runtime），SolidWorks/Fusion `METADATA_ONLY`。
- **`target_runtime_validated=False`**：`TranslationArtifact.metadata` 明确标注目标运行时未验证（[`freecad_translator/translator.py#L864`](../../../SimpleCADAPI/src/simplecadapi/translator/freecad_translator/translator.py#L864) 等）。
- **STEP 明确不保特征历史**：[`exporter/step.py#L44-L47`](../../../SimpleCADAPI/src/simplecadapi/exporter/step.py#L44-L47) 的 `_LIMITATIONS` 声明「规范特征历史不被重建为 AP242 特征」，语义数据编码为 JSON property。

> 结论不变：IR-02 是**设计限制（部分映射降级）已确认**，真实交付的几何与编辑保真等级待验证。本轮补充了「哪些 op 在哪个后端是 NATIVE/EMULATED/METADATA_ONLY」的完整证据面。

## 新线索（待验证，非结论）

### F1 — FreeCAD 表达式绑定覆盖率有限

`_OP_EXPRESSION_BINDINGS`（[`codegen.py#L64-L152`](../../../SimpleCADAPI/src/simplecadapi/translator/freecad_translator/codegen.py#L64-L152)）只覆盖 box/cylinder/cone/sphere/helix/extrude/revolve/loft/sweep/shell/mirror/translate/rotate 的属性；`_OP_EXPRESSION_LIMITATIONS` 明确 `make_spline_redge` 的 B-spline 极/权表达式无稳定宿主。即**不是每个参数都能在 FreeCAD 里改**，未绑定参数以字面量进脚本。价值：这直接决定「改参」在目标 CAD 的覆盖范围，值得做一张「哪些参数可编辑」的对照表。

### F2 — 草图约束在 FreeCAD 是 METADATA_ONLY

FreeCAD 能力表把 `add_*`/`constrain_*` 全部标 `METADATA_ONLY`（「等草图提升物化」），只有 `make_wire_from_sketch_rwire`/`make_face_from_sketch_rface` 是 NATIVE。即**约束草图只保留结果几何，不重建 FreeCAD Sketcher 约束**。价值：草图驱动建模（尺寸/共点/相切）的可编辑性在 FreeCAD 里是缺口，适合作为图形学课程「约束求解 vs 结果几何」的切入点。

### F3 — 倒角/圆角按边索引重选，拓扑变化下可能漂移

FreeCAD 的 `make_fillet_rsolid`/`make_chamfer_rsolid` 发射 `Edges = [(idx+1, ...) for idx in _selected_indices_from_nodes(selected_edge_node_ids, selected_edge_indices, shape, 'edge')]`（[`emitters/booleans.py#L132-L150`](../../../SimpleCADAPI/src/simplecadapi/translator/freecad_translator/emitters/booleans.py#L132-L150)）。选择由「记录的节点/索引」在当前形状上重解析，**索引在拓扑变化后可能指向别的边**。价值：这是「改上游参数（如孔数）后，下游倒角/圆角是否仍落在原边」的保真风险点，与 IR-01 的下游跟随直接相关，值得用「草图→拉伸→孔→圆角」模型做最小对照。

### F4 — 扭曲扫掠在 FreeCAD 丢失参数绑定

`make_twisted_sweep_rsolid` 被 loft 模拟，且「表达式在脚本运行时求值，而不是保持动态绑定」（[`emitters/features.py#L12-L17`](../../../SimpleCADAPI/src/simplecadapi/translator/freecad_translator/emitters/features.py#L12-L17)）。价值：确认「EMULATED 特征也可能失去参数化」，与 IR-02 的「降级」术语一致。

### F5 — 运行时几何来自缓存 B-Rep，不是重放特征图

`materialize_definition` 用 `read_part_body`（`solid_cache.body_ref` 的 B-Rep + `restore_topology_snapshot`）物化 Part，特征图仅用于重放/翻译（[`assembly_io.py#L743-L817`](../../../SimpleCADAPI/src/simplecadapi/artifacts/assembly_io.py#L743-L817)、[`part_io.py#L102-L108`](../../../SimpleCADAPI/src/simplecadapi/artifacts/part_io.py#L102-L108)）。价值：这是架构事实而非缺陷——「几何源真」是 B-Rep，「意图源真」是操作图。但它意味着「重放/翻译出来的几何」与「缓存 B-Rep」可能数值不一致，值得看 `_validate_replayed_topology_roles` 等一致性校验能兜住多少。

### F6 — 装配约束在 SolidWorks/Fusion 与 STEP 中非原生

SolidWorks/Fusion 把装配约束整体 `METADATA_ONLY`；STEP 把约束/接地/placement 编码为 JSON property（`step.py#L44-L47`）。价值：跨平台「原生装配 mates」目前只有 FreeCAD 声明 NATIVE，且未真实验证；其余后端只转移**求解后的 placement**（`solved_snapshot`）而非约束关系。

## 未立项的方向（避免为创新而造问题）

- **几何接口指纹**（`geometry_interface.py`）的量化边界已针对 issue #87 修复，未发现本版独立缺陷。
- **内容寻址 + 完整往返校验**（`packages.py`/`canonical.py`）设计完整，未发现可声称的缺陷。
- **能力表本身**是诚实的设计，不是缺陷；真正的未验证项是「EMULATED/METADATA_ONLY 在真实目标 CAD 的几何与编辑保真」。
