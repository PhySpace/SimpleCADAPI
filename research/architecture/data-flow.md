# 主要数据结构与数据流

## 从可编辑输入到两个输出支路

```mermaid
flowchart LR
  Source["marimo .py：参数、特征和产品"] --> Runtime["Python cell 求值与缓存"]
  Runtime --> Live["运行中 Solid / Part / Assembly"]
  Runtime --> Graph["CAD 操作图：来源、参数与拓扑历史"]
  Live --> Preview["轻量预览：节点、三角网格、拓扑映射"]
  Preview --> Web["Three.js 显示与拾取"]
  Live --> Def["PartDefinition / AssemblyDefinition"]
  Graph --> Def
  Def --> Pack[".scadpkg：定义闭包、blobs、实例、可选场景"]
  Pack --> Export["STEP / STL / OBJ 等交换输出"]
  Web -->|参数覆盖或写回| Runtime
  Web -->|选择 cell| Source
```

| 数据 | 含义与生命周期 | 源码锚点 |
| --- | --- | --- |
| 模型源码与输入 | 带 PEP 723 `[tool.simplecadapi]` 的 marimo `.py`，以普通 Python cell 写参数与特征；可引用本地模块、子 notebook 与声明的输入文件。`scad.var` 可保留名称、单位和表达式，CLI 用 Python 绑定名识别覆盖。不是任意 `.py` 或 `# %%` 便能作为 notebook 执行。 | [配置解析](../../SimpleCADAPI/src/simplecadapi/runtime/config.py#L30-L115)、[marimo 加载](../../SimpleCADAPI/src/simplecadapi/runtime/_marimo.py#L87-L117)、[参数发现](../../SimpleCADAPI/src/simplecadapi/runtime/params.py#L269-L358) |
| 运行中 B-Rep | `Solid`、`Face`、`Edge`、`Wire` 等是包着 OCCT `TopoDS_Shape` 的类型化句柄；共享根 `Registry`，子形状按需产生。精确曲面和边界拓扑不是三角网格。 | [`Shape`](../../SimpleCADAPI/src/cpp/include/scad/topo/shape.hpp#L67-L93)、[Python 绑定](../../SimpleCADAPI/src/cpp/bindings/python/bind_topo.cpp#L136-L171) |
| 操作记录和选择 | `OperationNode` 有输入、参数/表达式、输出槽和上下文；`TopoDelta` 描述保留、生成、修改、删除等关系。QL 按当前几何和标签查询；`ElementRef` 从生成历史的锚点解析，可报告 `ok`、`split`、`merged`、`lost`。一个根内的 `topo_id` 或预览 ID 不等于跨改模的持久名称。 | [`OperationNode`](../../SimpleCADAPI/src/cpp/include/scad/reactive/graph.hpp#L33-L70)、[`TopoDelta`](../../SimpleCADAPI/src/cpp/include/scad/topo/delta.hpp#L20-L65)、[`scad.ref.of`](../../SimpleCADAPI/src/simplecadapi/ref.py#L532-L580)、[参考测试](../../SimpleCADAPI/test/test_element_ref_history.py) |
| 产品与持久化 | 当前 `Part` 只持有一个 Solid，`Body` 包装外观；`Assembly` 管理零件/子装配的实例、放置及约束。定义将操作图、B-Rep、拓扑快照等固定下来；包收齐引用到的定义、按哈希寻址的 blobs 与实例图，默认可带场景投影。多个建模中间实体不是一个 Part。 | [`Part`](../../SimpleCADAPI/src/cpp/include/scad/product/part.hpp#L60-L79)、[`Assembly`](../../SimpleCADAPI/src/cpp/include/scad/product/assembly.hpp#L25-L76)、[定义构建](../../SimpleCADAPI/src/simplecadapi/build/definition.py#L157-L237)、[包构建](../../SimpleCADAPI/src/simplecadapi/product/packages.py#L388-L432) |
| 交换产物 | STEP 从已求值 B-Rep 与放置结构走 XCAF/STEPCAF；STL/OBJ 对放置后的几何另行离散并写出，不是把视口网格直接保存；这些格式不带原 notebook 的 Python 行为。记录图也可单独写入 Model JSON 重放，它不等于产品包或 Python 源码。 | [STEP 导出](../../SimpleCADAPI/src/simplecadapi/exporter/step.py#L154-L183)、[导出网格](../../SimpleCADAPI/src/simplecadapi/exporter/_surface_mesh.py#L124-L162)、[Model JSON](../../SimpleCADAPI/src/simplecadapi/recording/serializer.py#L1171-L1206) |

## 当前编辑器的视口支路（源码观察）

1. **几何转显示数据**：[`live_preview`](../../SimpleCADAPI/src/simplecadapi/runtime/live.py#L294-L337) 从 kernel 中的活动值生成预览，不必先捕获 `.scadpkg`。OCCT 网格化，项目提取顶点、角法线和面三角形范围，生成 `PartPreview` 的位置、法线、索引、边段与顶点 ID；节点可复用同一零件缓冲并各自带变换。坐标从 CAD 毫米、Z-up 转成显示约定 `(x, z, -y)/1000`（[OCCT 网格调用](../../SimpleCADAPI/src/cpp/src/io/mesh.cpp#L32-L91)、[preview.py:160–227](../../SimpleCADAPI/src/simplecadapi/scene/preview.py#L160-L227)）。
2. **后端到浏览器**：kernel 通过本机 HTTP 发布二进制 `SCAPREV1`（JSON 头描述节点、零件与 buffer，后接数组）；服务端在 `/ws` 走 JSON 控制消息与二进制预览帧，分发浏览器缺少的零件块。可通过 `/api/preview/latest` 获取完整预览；这不是包内的 JSON/GLB 场景支路。见 [发布与编码](../../SimpleCADAPI/src/simplecadapi/runtime/live.py#L325-L351)、[服务端零件复用](../../SimpleCADAPI/src/simplecadapi/editor/preview_parts.py#L1-L9)、[WebSocket 解码](../../SimpleCADAPI/editor-web/src/lib/envelope.ts#L8-L26)、[预览解码](../../SimpleCADAPI/editor-web/src/lib/preview.ts)。
3. **拾取转回建模意图**：例如 Three.js 得到三角形 `faceIndex`，按 `faceIndex * 3` 查索引范围还原面 ID（[scene-view.ts:247](../../SimpleCADAPI/editor-web/src/scene/scene-view.ts#L247)）。预览只带映射，浏览器按需请求 `entity.info`，拿到尺寸、位置等属性后才发 `selection.set`（[App.tsx:603–608](../../SimpleCADAPI/editor-web/src/App.tsx#L603-L608)、[App.tsx:649–661](../../SimpleCADAPI/editor-web/src/App.tsx#L649-L661)）。[`selection_cell_code`](../../SimpleCADAPI/src/simplecadapi/editor/selection.py#L75-L110) 生成 `selected_*` 和 `selected_item`，自动保存到 notebook；这是几何查询，不承诺任意改模后匹配。另有特征选择 API 可请 kernel 生成稳定引用，但它不是普通拾取的保存路径，且当前默认前端关闭手工建模模式。见 [`features.py:1028–1065`](../../SimpleCADAPI/src/simplecadapi/editor/features.py#L1028-L1065)、[`manual-mode.ts:6`](../../SimpleCADAPI/editor-web/src/lib/manual-mode.ts#L6)。
4. **改参与导出**：改参调度相关 cell 后再发布预览，提交参数才写回默认值。后端的 `export.request` 能另行打包到 `out/<stem>.scadpkg`（[`_export`](../../SimpleCADAPI/src/simplecadapi/editor/server.py#L1771-L1790)），但当前前端源码未找到发送该命令的界面入口。可复现的交付路径是 `sca run --out` 后用 `sca export`，不是“下载当前屏幕上的三角形”。

具体的法兰盘运行和证据边界见[案例](../cases/modeling-workflow.md)；cell 调度与操作图的区别见[模块关系](module-relationships.md)。
