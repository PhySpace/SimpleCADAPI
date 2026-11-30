# 模块 B：CAD 建模、几何计算与运行时 — 研究索引

**负责模块**：CAD 建模 API、几何计算与 notebook 运行时（Python 建模接口 + C++ 原生引擎 + OCCT + marimo cell 执行/缓存/产品投影）。
**源码基线**：`master` / `389d430667679d5fda3188956b023542aa4237f2`。
**进度**：第一轮深入调研（静态阅读 + 三个并行 C++ 子调查）与第二轮问题挖掘（运行时验证 RT-01/MV-01 + cProfile 性能归因）均完成；未选定优化方向，未实施任何改动。

## 一句话结论

SimpleCADAPI 的「建模与运行时」是**同一套系统**：建模 API 全部实现在 C++ 原生层（一个 pybind11 扩展 `simplecadapi._cpp`，从 OCCT 调用一路到操作符层，含结构化错误、标签/lineage、操作图与表达式图），Python 侧只做转发/适配（`_glue/`）与上层能力（marimo cell 执行、per-cell 依赖摘要与缓存、产品投影）。「几何内核」来自 OCCT，「参数化/标签/稳定引用/约束草图/QL」是项目在 OCCT 之上定义；「缓存/重算」分三层——marimo cell 缓存、SDK 依赖摘要、native 操作级 recompute——且不是一回事。

## 文档地图

| 文档 | 内容 |
| --- | --- |
| [architecture.md](architecture.md) | 两层拆分、C++ 静态库分层、部件划分、职责边界、关键取舍 |
| [mechanisms/python-to-occt-call-chain.md](mechanisms/python-to-occt-call-chain.md) | 一次建模调用从 Python 到 OCCT 再到录制的完整链 + 绑定适配 |
| [mechanisms/error-and-tolerance-model.md](mechanisms/error-and-tolerance-model.md) | 结构化错误（ErrorSpec/guarded/occt_guard）、标量/值/单位、容差与失败诊断 |
| [mechanisms/topology-tags-lineage.md](mechanisms/topology-tags-lineage.md) | 惰性拓扑、标签数据模型、TopoDelta/tracking/finalize/标签投影 |
| [mechanisms/operation-graph-and-recompute.md](mechanisms/operation-graph-and-recompute.md) | 操作图、表达式图、原生 recompute、稳定引用 ElementRef |
| [mechanisms/sketch-and-ql.md](mechanisms/sketch-and-ql.md) | 约束草图求解器（Gauss-Newton/SVD、可插拔 backend）与 QL 选择语言 |
| [mechanisms/runtime-cell-cache.md](mechanisms/runtime-cell-cache.md) | notebook 执行、cell 依赖静态分析、digest、缓存、产品投影 |
| [mechanisms/serialization-mesh-digest.md](mechanisms/serialization-mesh-digest.md) | 序列化两层、网格生成与拓扑映射、内容摘要/指纹、性能现状 |
| [cases/flange-plate-modeling-chain.md](cases/flange-plate-modeling-chain.md) | 法兰盘一条建模调用链 + 守卫/验证，MV-01 的机制路径 |
| [problems/](problems/README.md) | 第二轮候选问题索引：RT-01/MV-01/MV-02/PF-01 + 不建议立项方向 |
| [findings.md](findings.md) | 对 MV-01/RT-01 的深化 + 新线索 + 第二轮运行时验证要点 |
| [open-questions.md](open-questions.md) | 未厘清的问题与下一轮方向（不擅自推进） |
| [research-log.md](research-log.md) | 源码基线、阅读范围、证据层级、两轮运行验证记录 |

## 与既有公共文档的关系

- 复用而不重复：[系统架构](../../architecture/system-architecture.md)、[模块关系](../../architecture/module-relationships.md)、[数据流](../../architecture/data-flow.md)、[法兰盘案例](../../cases/modeling-workflow.md)、[能力与依赖边界](../../overview/capabilities.md)。
- 本模块直接承接的两个候选：[MV-01](../../opportunities/modeling-validation.md)（孔阵守卫未覆盖相邻孔重叠）、[RT-01](../../opportunities/parametric-runtime.md)（同时间戳等长替换缓存返回旧几何）。几何处理方向无现行内核缺陷，见 [geometry-processing](../../opportunities/geometry-processing.md)。

## 关键源码锚点（速查）

- Python 公开面与绑定适配：`src/simplecadapi/__init__.py`、`_glue/{__init__,compat,session,pieces}.py`、`_cpp/errors.py`
- 绑定层：`src/cpp/bindings/python/{bindings.hpp,common.cpp,bind_ops_geometry.cpp}`
- 错误/标量/值：`src/cpp/include/scad/core/{error,tolerance,scalar,value}.hpp`、`src/cpp/src/core/{error,occt_guard,scalar,value}.cpp`
- 拓扑/标签/lineage：`src/cpp/src/topo/{shape,registry,delta,recorder,shape_tags,tagging}.cpp`、`src/cpp/src/semantic/{tracking_*,finalize,autotag,role_tags}.cpp`
- 操作符：`src/cpp/src/ops/geometry/`、`src/cpp/src/ops/features/`（含各 `*_diagnosis.cpp`）
- 草图/QL：`src/cpp/src/sketch/`（含 `solver/`）、`src/cpp/src/ql/`
- reactive/io：`src/cpp/src/reactive/{expr,graph,recompute,session,element_ref}.cpp`、`src/cpp/src/io/{mesh,serialize,hash,json,brep}.cpp`
- notebook 运行时：`src/simplecadapi/runtime/{runner,executor,cache,deps,params,projection,config,children,cells,lineage,_marimo}.py`
- 设计文档：`src/cpp/ARCHITECTURE.md`、`design-docs/{part-holds-one-solid,stable-refs-design}.md`

## 下一轮待定

第二轮已完成候选问题的运行时验证与性能归因（见 [problems/](problems/README.md)）。是否进入「选题/实施」由用户决定，本模块不擅自推进。候选问题及各自的工作量/课程相关性/验收指标见 problems/ 各文档。
