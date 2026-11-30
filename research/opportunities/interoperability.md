# 结构化表示与跨平台可编辑性

## 先区分几种交付物

| 表示 | 当前公开源码支持什么 | 不应据此声称什么 |
| --- | --- | --- |
| STEP AP242 | 已求值 B-Rep、产品结构、实例放置和描述性元数据。 | 不重建 AP242 原生建模历史；STEP 导入成功不能证明特征可编辑。见[交付契约](../../SimpleCADAPI/docs/skill/references/docs/guides/product-export.md#L26-L37)。 |
| Model JSON | 录制操作图和结果节点供 SDK 重放，含可记录的表达式；有内部翻译入口，但三套翻译器公开接口面向产品包。 | 不等同于运行任意 notebook Python，也不是此 checkout 的首选跨平台公开输入。见[序列化入口](../../SimpleCADAPI/src/simplecadapi/recording/serializer.py#L1171-L1206)、[公开导出测试](../../SimpleCADAPI/test/test_translator_backend_contract.py#L129-L141)。 |
| `.scadpkg` | 包含定义闭包、已求值 B-Rep、拓扑快照和定义拥有的 Feature Graph；后者另存表达式、公差、帧、源快照和外部定义引用，可重放。 | 能解包回读几何，不表示所有 Python 意图都录进图；源快照里有参数也不等于后端能从图提取参数依赖。见[包构建](../../SimpleCADAPI/src/simplecadapi/product/packages.py#L388-L432)、[Feature Graph 清单和重放](../../SimpleCADAPI/src/simplecadapi/artifacts/feature_graph.py#L439-L505)。 |

**论文证据边界**：[仓库 README](../../SimpleCADAPI/README.md#L144-L148) 将仓库标为 [CADIR 论文](https://arxiv.org/abs/2608.00891) 的研究工件，标题提出“跨后端可编辑中间表示”；本轮未读取到原文。不据 README 或标题推断论文覆盖率、后端实测结论或哪些功能未公开。下述是对 checkout 与已安装版本的独立证据。

## IR-01：孔阵参数在记录图里变成已求值的操作

- **模块、现有实现与设计背景**：notebook 的 `BOLT_COUNT` 是 `scad.var`，传给孔阵时显式转成整数；原生 `radial_pattern_rsolidlist` 在录制 session 内按每个副本记录平移/旋转，而不是把孔数及其依赖作为一个可变长阵列节点写入本路径的图。展平仍可表达当前几何的构造顺序。见[示例](../../SimpleCADAPI/examples/flange_plate/flange_plate.py#L156-L168)、[绑定](../../SimpleCADAPI/src/cpp/bindings/python/bind_ops_features.cpp#L794-L802)、[原生录制](../../SimpleCADAPI/src/cpp/src/ops/features/patterns.cpp#L68-L108)、[历史记录](../../SimpleCADAPI/examples/SDK_DEFECTS.md#L49-L59)；以本 commit 的原生实现为准，而不是把历史文档当现状。
- **场景、状态与证据**：供应商打开交付包，想像改 `flange_od` 一样把阵列 8 改为 6。实测原样八孔 notebook 的 Feature Graph 有 1 个平移、7 个旋转，无阵列节点；前三个旋转是常量 45°、90°、135°；表达式列表有 `bolt_d`、`bolt_pcd`，没有 `bolt_count`。但上一轮 notebook 执行已实测 8→6 成功。**功能缺口，已确认此示例的图中未保留该编辑语义**；不表示可通过原源码改参的能力缺失，不断言任何后端都绝无可能从几何或源码推断出阵列。
- **最小验证、价值与边界**：同一模型对照 8→6 的源 param、图中变量及结果，区分“固定图可重放”“图上单参可编辑”“目标 CAD 上有原生阵列且下游圆角仍更新”。这直接检验老师提出的编辑历史保真。后续若值得深入，边界在记录层、图重放和各后端的阵列映射，不需要先改 STEP 或 OCCT。

## IR-02：能生成目标 CAD 脚本，不等于能保留原生、可重算的特征树

- **模块与设计背景**：已有按定义依赖顺序的翻译器和能力表。FreeCAD 能生成脚本并在 FreeCADCmd 可用时写 `.FCStd`，历史测试有属性与表达式绑定；SolidWorks 走 COM，源码显式支持 2023/2025；Fusion 360 生成目标 App 里的脚本，静态能力表明确允许 API/TemporaryBRep 等不同重建方式，也有可选源内核回退。SolidWorks/Fusion 的能力表对多种产品语义仅承诺 metadata，不保证原生等价。`EMULATED` 是能力声明，不自动等于“没原生特征”。见 [FreeCAD API](../../SimpleCADAPI/src/simplecadapi/translator/freecad_translator/api.py#L73-L124)、[FreeCAD 表达式测试](../../SimpleCADAPI/test/test_freecad_translator.py#L3623-L3724)、[SolidWorks 能力表](../../SimpleCADAPI/src/simplecadapi/translator/solidworks_translator/capabilities.py#L80-L134)与[版本约束](../../SimpleCADAPI/src/simplecadapi/translator/solidworks_translator/versions.py#L6-L22)、[Fusion 能力表](../../SimpleCADAPI/src/simplecadapi/translator/fusion360_translator/capabilities.py#L78-L118)。
- **现有证据与场景**：本轮用同一个默认八孔 `.scadpkg` 生成上述三套脚本，均通过 Python `compile`，未执行脚本或启动目标软件。现有 [SolidWorks 测试](../../SimpleCADAPI/test/test_solidworks_translator.py#L38-L54)、[Fusion 测试](../../SimpleCADAPI/test/test_fusion360_translator.py#L40-L56)的这两条用例检查生成脚本，不代表在 COM/Fusion 中重建成功；[FreeCAD 测试](../../SimpleCADAPI/test/test_freecad_translator.py#L266-L283)另有真实运行入口、缺运行时会跳过。**设计限制（部分映射降级）已确认；真实交付的几何与编辑保真等级待验证**，未发现可声称已复现的目标 CAD 执行错误。
- **最小验证、价值与边界**：在有许可证的目标环境用一个“草图 → 拉伸 → 孔 → 圆角”的部件，和同源 STEP 作对照；先校验体积/尺寸/孔位与外形，再修改上游直径、保存重开，检查原生树类型、参数绑定、下游重算和几何是否跟随。在能安装的情况下可先用 FreeCAD 比较，但其结果不能代替 SolidWorks/Fusion。对于装配 mates 和约束另立用例，不把元数据或放置保留计为原生求解恢复；依赖边界包括目标软件版本、许可证、目标后端 API 和翻译器映射。
