# P3：跨平台重建保真验证（IR-02 的验证缺口）

## 原始建模意图

把 `.scadpkg`（或 Model JSON）交付给 FreeCAD / SolidWorks / Fusion 360 用户，期望在目标软件里打开后**可改参、可继续建模**，而非只拿到一个「看起来对」的几何。

## 当前表示方式

三套翻译器都已实现，能力表已声明，生成脚本能通过 Python 语法检查（第三阶段实测）：

| 后端 | 目标 | 几何操作 | 产品语义 | `requires_external_runtime` |
| --- | --- | --- | --- | --- |
| FreeCAD | `freecad_script`、`fcstd` | 多数 NATIVE | 约束 NATIVE、tag/草图 METADATA_ONLY | `fcstd` 需 FreeCADCmd |
| SolidWorks | `solidworks_script`、`step` | EMULATED | METADATA_ONLY | 两者均需 |
| Fusion 360 | `fusion360_script` | EMULATED | METADATA_ONLY | 需 |

`TranslationArtifact.metadata["target_runtime_validated"] = False`（[`freecad_translator/translator.py#L864`](../../../../SimpleCADAPI/src/simplecadapi/translator/freecad_translator/translator.py#L864) 等）。

## 信息丢失/降级环节

**这不是信息丢失，而是验证缺口**：代码已有翻译能力，但「生成脚本通过语法检查」被用作交付证据，而它**不等于**以下任一层。当前缺的是「真机执行证据」，而非实现。

## 五级成功阶梯（严格区分）

1. **成功生成脚本**：`translate_product_package_to_*` 返回非空脚本（已达成，三个后端）。
2. **成功运行脚本**：在目标运行时执行脚本不报错（FreeCAD 的 `fcstd` 目标、SolidWorks 的 `step` 目标有真实运行入口，但缺软件/许可证时跳过）。
3. **成功重建几何**：运行后几何体积/尺寸/孔位/外形与源一致。
4. **成功重建原生特征树**：目标软件中出现原生特征（PartDesign/原生 feature，而非 `Part::Feature` 的「死几何」或 `App::Link` 拼装）。
5. **修改参数后成功重算**：改上游直径 → 保存重开 → 原生树类型/参数绑定/下游重算/几何均跟随。

## 源码与能力声明依据

- 能力矩阵：三套 `capabilities.py`（见 [`../mechanisms/translators.md`](../mechanisms/translators.md)）。
- `target_runtime_validated=False`：[`freecad_translator/translator.py#L860-L865`](../../../../SimpleCADAPI/src/simplecadapi/translator/freecad_translator/translator.py#L860-L865)。
- FreeCAD 真实运行入口（缺 `freecad_cmd` 时跳过）：[`freecad_translator/api.py#L86-L134`](../../../../SimpleCADAPI/src/simplecadapi/translator/freecad_translator/api.py#L86-L134)。
- SolidWorks COM 导出（缺 pywin32/许可证时失败）：[`solidworks_translator/api.py#L36-L74`](../../../../SimpleCADAPI/src/simplecadapi/translator/solidworks_translator/api.py#L36-L74)。
- STEP 明确不保特征历史：[`exporter/step.py#L44-L47`](../../../../SimpleCADAPI/src/simplecadapi/exporter/step.py#L44-L47)。

## 实际影响及验证状态

- **待验证**：本机无 FreeCAD（`which freecadcmd` 为空、无 `FreeCAD` Python 模块）、无 SolidWorks/Fusion 许可证。CADIR 论文网络不可达。因此 2–5 层全部待验证。
- **诚实声明**：第三阶段的「脚本通过 `compile`」只覆盖第 1 层，不能作为 2–5 层证据。

## 初步改善路径

- **可安装环境**：优先在本地安装 FreeCAD（FreeCADCmd）做第 2–4 层的最小验证；FreeCAD 结果不能代替 SolidWorks/Fusion。
- **固定验收套件**：一个「草图 → 拉伸 → 孔 → 圆角」的部件 + 同源 STEP；先验体积/尺寸/孔位/外形（第 3 层），再改上游直径保存重开（第 5 层）。
- **CI 门禁**：把「脚本可运行」作为 `requires_external_runtime=False` 目标的下限；`requires_external_runtime=True` 目标标注「未验证」而非「已验证」。

## 涉及的数据结构和转换模块

- `translator/base.py`（`TranslationArtifact`）、三套 `translator/{api,translator,exporter}.py`、`translator/types.py`（`TranslationTarget.requires_external_runtime`）。
- `exporter/step.py`（同源 STEP 对照）。

## 实现难度及风险

- 低（代码无需改，工作量在环境与验收脚本）。风险在「目标软件版本/API 漂移」（SolidWorks 仅 2023/2025，Fusion API 版本）与「EMULATED 特征几何容差」的判定阈值。

## 评价指标与验收方法

1. 对每个后端记录**可达的最高阶梯**（1–5），不越级声称。
2. 第 3 层用体积相对误差、孔位坐标、孔数、外形点云距离量化。
3. 第 4 层检查目标软件特征树中是否存在原生特征类型（非 `Part::Feature`/`App::Link` 死几何）。
4. 第 5 层记录改参前后下游特征是否重算（圆角仍落在原边、阵列成员数跟随）。
5. 装配 mates/约束另立用例，不把元数据/放置保留计为原生求解恢复。
