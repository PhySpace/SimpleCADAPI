# STEP AP242 导出

## 它解决什么问题

STEP 是跨 CAD 交换的事实标准，但它的保真度上限决定了下游能拿到什么：只有已求值几何 + 产品结构，还是连建模历史/参数都能带走。SimpleCADAPI 的 STEP 导出**明确选择前者**，并把语义数据编码为可读的元数据属性，而不是假装重建了 AP242 原生建模历史。

## 导出路径

`src/simplecadapi/exporter/step.py` → `native.export_step_assembly`（C++，`src/cpp/src/io/step_assembly.cpp`）。

1. `read_product_package_translation_units` 得到已验证包与定义单元。
2. `materialize_definition(package.root_definition)` 得到运行时 `Part`/`Assembly`（**来自缓存 B-Rep**，见 [definitions-and-packages.md](definitions-and-packages.md)）。
3. `_native_definitions`（`step.py#L50-L151`）把运行时对象压平成 dict：Part 带 `shape`（body）+ `metadata`（definition 身份、connectors）+ 可选 material/color；Assembly 递归子组件，`components[]` 带 `placement`（origin/x_axis/y_axis/z_axis）+ occurrence 元数据。
4. `native.export_step_assembly(definitions, root_id, destination)` 走 XCAF/STEPCAF 写 AP242。

## 保真度边界（源码声明）

`step.py#L44-L47` 的 `_LIMITATIONS` 直接说明：

- **「已求值的 BREP 与产品结构经 STEPCAF 传输；规范特征历史不被重建为 AP242 特征」**——即 STEP 是「哑几何 + 结构」，不是可编辑特征树。
- **「连接器、约束、接地、revision、content-hash 与 placement 语义被编码为具名 AP242 descriptive property items，内容为确定性排序的 JSON」**——语义数据以 JSON 字符串属性形式附着，不是原生 AP242 语义实体。

`ProductSTEPExportReport`（`step.py#L20-L41`）记录 `schema`、`definition_ids`、`occurrence_count`、`material_ids`、`metadata_item_count`、`limitations`。

## 与其它格式的分工

| 格式 | 携带 | 不带 |
| --- | --- | --- |
| STEP AP242 | 已求值 B-Rep + 产品结构 + 实例 placement + 材质/颜色 + 语义 JSON 属性 | 特征历史、原生阵列/草图/约束、参数表达式 |
| Model JSON | 规范低层操作图 + 表达式 + 语义索引 | B-Rep 缓存 |
| `.scadpkg` | 定义闭包（B-Rep 缓存 + 特征图 + 拓扑快照）+ 实例图 + 可选场景 | 目标 CAD 原生特征树 |

这印证了公共文档 [`../../architecture/data-flow.md`](../../../architecture/data-flow.md) 与 [`../../overview/capabilities.md`](../../../overview/capabilities.md) 的结论：STEP 导入成功不能证明特征可编辑；要保留编辑语义，只能走 `.scadpkg` 的特征图 + 翻译器，或退回原 notebook 源码。
