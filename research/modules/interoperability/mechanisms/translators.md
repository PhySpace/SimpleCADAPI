# 翻译器：FreeCAD / SolidWorks / Fusion 360 与能力模型

## 它解决什么问题

`.scadpkg` 能解包重放，但下游 CAD 用户要的是「在自己的软件里打开、改参、继续建模」。翻译器把「已验证的 `.scadpkg` 闭包」转成目标 CAD 的脚本/文件，并**用静态能力表诚实声明每个操作能保留多少原生语义**——这是 IR-02 的核心证据面。

## 统一契约

- `BaseTranslator`（`translator/base.py`）：`capabilities`（静态能力） + `translate_product_package(data, **options) → TranslationArtifact`。
- 能力类型（`translator/types.py`）：
  - `SupportLevel ∈ {NATIVE, EMULATED, METADATA_ONLY, UNSUPPORTED}`。
  - `BackendCapabilities{backend_id, display_name, input_schema_versions, targets, operations}`；`TranslationTarget{target_id, output_kind(TEXT/BINARY/FILE), media_type, extensions, requires_external_runtime, option_names}`；`TranslationArtifact{..., content, metadata}`。
- 输入（`translator/package_units.py#L75-L129`）：`read_product_package_translation_units` 接受 package/bytes/path/或（issue #89）build 结果/定义，返回「已验证包 + 依赖优先的定义单元」。**关键**：`include_scene=False` 跳过网格投影；定义单元来自 `load_feature_graph_artifact` 的 `graph`（即特征图），**不是** B-Rep 缓存。
- 多定义合并（`translator/product_graph.py#L71-L152`）：`build_product_graph_view` 把依赖优先的各定义图命名空间合并为一张图，`reference_definition` 节点解析到已翻译依赖的结果节点。

## 能力矩阵（源码事实）

三套 `capabilities.py` 都以 `CANONICAL_OP_SET` 为全集，逐 op 声明支持级别：

| 后端 | 几何操作 | 草图操作 | 产品/装配语义 | 目标 |
| --- | --- | --- | --- | --- |
| FreeCAD | 多数 `NATIVE`（box/cyl/cone/sphere/extrude/revolve/loft/sweep/cut/union/intersect/fillet/chamfer/shell/mirror/translate/rotate…）；若干曲面 op `EMULATED`；`twisted_sweep` `EMULATED` | `add_*`/`constrain_*` 全部 `METADATA_ONLY`（「等草图提升物化」） | 约束（fixed/revolute/prismatic/gear/belt/rack_pinion）与 `solve` 等 `NATIVE`；`apply_tag_rselection` `METADATA_ONLY` | `freecad_script`（TEXT）、`fcstd`（FILE，需 FreeCADCmd） |
| SolidWorks | `_GEOMETRY_OPS` 全部 `EMULATED`（经 COM geometry/feature API） | —（不在 `_GEOMETRY_OPS`/`_PRODUCT_OPS` 中，落入 UNSUPPORTED） | `_PRODUCT_OPS` 全部 `METADATA_ONLY` | `solidworks_script`（TEXT，需运行时）、`step`（FILE，需运行时） |
| Fusion 360 | `_GEOMETRY_OPS` 全部 `EMULATED`（Fusion API / TemporaryBRep / 可选源内核回退） | — | `_PRODUCT_OPS` 全部 `METADATA_ONLY` | `fusion360_script`（TEXT） |

SolidWorks 版本约束（`solidworks_translator/versions.py#L6-L22`）：仅支持 2023（API major 31）与 2025（API major 33），COM ProgID `SldWorks.Application.{31,33}`。

## FreeCAD 后端（最接近原生）

`freecad_translator/translator.py`：`_FreeCADCompiler` 由多个 EmitterMixin 组合，逐节点 `_emit_node` → `_emit_native_node`。

- **原生特征**（`emitters/`）：extrude→`Part::Extrusion`、revolve→`Part::Revolution`、loft→`Part::Loft`、sweep→`Part::Sweep`、cut→`Part::Cut`（多工具逐级切）、union→`Part::Fuse`/`MultiFuse`、intersect→`Part::Common`、fillet→`Part::Fillet`、chamfer→`Part::Chamfer`、shell→`Part::Thickness`、mirror→`Part::Mirroring`；圆拉伸可降级为 `Part::Cylinder`（`_can_lower_circle_extrusion_to_cylinder`）。
- **变换**（`emitters/transforms.py#L50-L123`）：`make_translate_rshape`/`make_rotate_rshape` 优先折叠进输入对象 placement；否则生成 `App::Link`（`LinkTransform=True` + `Placement`）。**没有原生阵列/镜像阵列节点**——这是 IR-01 在翻译侧的落点。
- **表达式 → Spreadsheet**（`translator.py#L444-L528`、`codegen.py`）：每个表达式节点写到 `Spreadsheet::Sheet` 的一行，设 alias；`_compile_time_expr_formula` 把 `param_exprs` 的 `expr_id` 转成 `<<SimpleCADExpressions>>.alias`；`_apply_op_expression_bindings` 把特征属性绑定到这些 alias。fillet/chamfer 走 `_apply_detail_feature_bindings`（半径/距离）。
- **语义计划**（`semantic.py#L265-L361`）：`build_freecad_semantic_plan` 生成「人可读的 FreeCAD 模型树」——按 callsite 分组、给每个结果一个标签（显式名 > 赋值目标 > role tag > 操作标签），产出 `roots`/`node_labels`，最后 `_apply_occurrence_tree` 铺成树。**只做展示分组，不创建演示副本**（`managed_node_ids` 管理上游闭包）。
- **定义注册**（`translator.py#L813-L843`）：多定义包逐单元编译，`register_definition` 把每个定义写入 `DEFINITION_REGISTRY`；`reference_definition` 依赖引用前面注册的结果。

### FreeCAD 表达式绑定覆盖（关键限制）

`codegen.py#L64-L152` 的 `_OP_EXPRESSION_BINDINGS` 只覆盖 box/cylinder/cone/sphere/helix/extrude/revolve/loft/sweep/shell/mirror/translate/rotate 的属性；`_OP_EXPRESSION_LIMITATIONS` 明确 `make_spline_redge` 的 B-spline 极/权表达式无稳定宿主。因此**并非每个参数都能在 FreeCAD 里改**，未绑定的参数以字面量形式进脚本。

## SolidWorks 后端（COM 自动化）

`solidworks_translator/translator.py`：与 FreeCAD 同构的「每节点 `runtime.emit_node(...)`」脚本，驱动 SolidWorks COM（`SldWorks.Application.31/33`）。几何操作经 COM geometry/feature API **重建**（`EMULATED`，能力表明确「不承诺等价原生特征」）；产品语义 `METADATA_ONLY`。`step` 目标经 `export_solidworks_script_to_step` 调 COM SaveAs 导出（`api.py#L36-L74`，依赖 pywin32 + 许可证）。

## Fusion 360 后端

`fusion360_translator/translator.py` + `compiler.py`（4118 行）：`Fusion360ScriptTranslator` 生成 Fusion 脚本，`selection_mode`（`gsm` 几何签名匹配 / 其它）、`source_kernel_fallback`（可选源内核回退）。能力表允许「Fusion API 几何、TemporaryBRep 或显式启用的回退」等不同重建方式；几何 `EMULATED`、产品 `METADATA_ONLY`。仅 `fusion360_script` 一个目标（无文件输出）。

## 几何选择匹配（跨内核）

`translator/geometry_signature.py`：FreeCAD 翻译器的 GSM（几何签名匹配）契约，按 mm 度量、按 bbox/类型/长度/面积/中心/法线/边数等打分选边/面/顶点。这是翻译器把「按索引/按引用选边」落到目标 CAD 的通用机制（枚举顺序永不作身份）。

## 证据边界（与 IR-02 呼应）

三套脚本经 `compile(...,'exec')` 通过语法检查（第三阶段实测），但**未在真实目标 CAD 执行**；`target_runtime_validated` 元数据为 `False`（`freecad_translator/translator.py#L864`、`solidworks_translator/translator.py`、`fusion360_translator/translator.py#L123`）。FreeCAD 的 `fcstd` 目标与 SolidWorks 的 `step` 目标标注 `requires_external_runtime=True`。详见 [`../../opportunities/interoperability.md#ir-02`](../../../opportunities/interoperability.md) 与 [findings.md](../findings.md)。
