# 模块 B 架构：CAD 建模、几何计算与运行时

## 一句话定位

模块 B 是 SimpleCADAPI 的「几何与执行」主体：**建模 API 全部实现在 C++ 原生层**（一个 pybind11 扩展 `simplecadapi._cpp`，从 OCCT 调用一路到操作符层），Python 侧只做转发与适配（`_glue/`、`_native/`）以及围绕建模的上层能力（marimo notebook 运行时、cell 缓存、参数、产品投影）。「建模」与「运行」在这里是同一套系统：建模操作被录制成一张可重放的操作图，notebook 运行时负责 cell 级增量执行与缓存，两者通过「每 cell 一个 `GraphSession`」接在一起。

分层与职责已在 [C++ 架构文档](../../../SimpleCADAPI/src/cpp/ARCHITECTURE.md) 与公共 [模块关系](../../architecture/module-relationships.md)、[数据流](../../architecture/data-flow.md) 记录；本页只补模块 B 内部的部件划分、边界与关键取舍。

## 1. 两层与一条调用链

```mermaid
flowchart LR
  PY["Python notebook cell<br/>scad.make_box_rsolid(...)"] --> GLUE["_glue 适配<br/>signature/docstring/Pieces/错误翻译"]
  GLUE --> BIND["pybind11 绑定<br/>bind_ops_geometry.cpp"]
  BIND --> OP["C++ 操作符<br/>ops/geometry/box.cpp（guarded + evaluate_scalar + 前置检查）"]
  OP --> KERNEL["kernel 层<br/>BRepPrimAPI_MakeBox（occt_guard）"]
  KERNEL --> TRACK["semantic 层<br/>tracking_primitives（TopoDelta 证据）"]
  TRACK --> FIN["finalize<br/>标签投影 + record_operation"]
  FIN --> GRAPH["reactive Session<br/>OperationNode / ExpressionGraph"]
  GRAPH --> RUNTIME["runtime<br/>cell 缓存 + 产品投影"]
```

- **建模执行**：`__init__.py` 从 `simplecadapi._cpp` 批量导入公开名并打别名（`create_*`/`extrude`/`cut` 等）；`_glue/__init__.py::install()` 首次 import 时经 `compat.prepare` 一次性完成错误翻译、signature/docstring 注入、Pieces 包装、GraphSession 录制包装。
- **绑定层**：`Length`/`Point3`/`Direction3` 是 pybind 的 `Renamed<T,Tag>`（仅签名名，不转换单位）；`Scalar` caster 把 `float`/`int` 或表达式对象装入 `scad::Scalar`。
- **运行时**：`runtime/runner.py::run_notebook` 用 marimo 的脚本执行器逐 cell 跑，每个 cell 在独立 `GraphSession`（shared_lineage）里录制；`runtime/cache.py` 在 marimo 缓存之上叠 per-cell 依赖摘要。

## 2. C++ 静态库分层（依赖向下）

`src/cpp/ARCHITECTURE.md:26-46` 已给全貌。模块 B 关心的核心层：

| 层 | 内容 | 关键文件 |
| --- | --- | --- |
| `bindings/python` | pybind11 casters、异常翻译、按功能区一个 `bind_<area>.cpp` | `bindings.hpp`、`common.cpp`（异常翻译）、`bind_ops_geometry.cpp` |
| `product`/`std` | 零件/装配/约束；齿轮/轴承/紧固件 | `product/*.cpp`、`std/*.cpp` |
| `ops_features`/`ops_geometry` | 操作符（拉伸/圆角/布尔/阵列…；基元/曲线） | `ops/geometry/box.cpp`、`ops/features/{extrusion,booleans,blends,patterns}.cpp` |
| `sketch`/`surface`/`ql` | 约束草图；曲面操作；选择器语言 | `sketch/`、`surface/`、`ql/` |
| `io`/`reactive` | 导入导出/网格/序列化；表达式 + 操作图 + 重算 | `io/mesh.cpp`、`reactive/{expr,graph,recompute,session,element_ref}.cpp` |
| `semantic` | 标签、lineage、tracking（历史→delta）、finalize | `semantic/{tracking_*,finalize,autotag,role_tags}.cpp` |
| `topo` | Shape 句柄、Registry、tag 数据模型、TopoDelta、Recorder | `topo/{shape,registry,delta,recorder,tagging,shape_tags}.cpp` |
| `kernel` | 只依赖 OCCT 的 `TopoDS_Shape` 助手，无语义状态 | `kernel/{builders,booleans,curves,cast,properties}.cpp` |
| `core` | 错误模型、Vec3、CoordinateSystem、Scalar、Value | `core/{error,scalar,value,coordinate_system,occt_guard}.cpp` |

约定：一层不 include 上层头文件；每个区一个静态库 `scad_<area>`、一个 doctest、一个绑定文件；源文件按区 glob，加文件不改 CMake。

## 3. 部件划分

### 3.1 Python 适配层（`src/simplecadapi/_glue/`、`_cpp/`）

- `_glue/__init__.py::install()`：导入 native，调 `compat.prepare`。
- `_glue/compat.py`：`_install_errors`（`scad::Error` → `SimpleCADError`）、`with_signature`/`wrap_namespaces`（给 pybind11 builtin 补 `inspect.signature`，按 `SPLITS/TAKES_PIECES` 处理 Pieces）、`apply_docstrings`（从 `docstrings.json` 补文档）。
- `_cpp/errors.py`：`SimpleCADError(ValueError)`，携带 `operation` + `guidance`（what_happened/possible_causes/how_to_fix/…）。
- `_glue/pieces.py`：`Pieces(list)`、`apply_to_pieces`/`run_on_pieces`、`TagSplitWarning`。
- `_glue/session.py`：`GraphSession` 的 Python 侧（shared_lineage 的 adopt、external definitions、tolerance requirements、`record_operation_if_active`、product op 包装）。

### 3.2 原生引擎（`src/cpp/`）

- **错误/标量/值**：`core/error.{hpp,cpp}`（`ErrorSpec`/`Error`/`ErrorGuidance`/`guarded`/`occt_guard`）、`core/scalar.{hpp,cpp}`（`Scalar` = double 或表达式指针，`evaluate_scalar`）、`core/value.{hpp,cpp}`（JSON 式 `Value`）、`core/packed_value.cpp`（压缩存储）。
- **拓扑**：`topo/shape.{hpp,cpp}`（`Shape` 句柄 = `TopoDS_Shape` + `shared_ptr<Entity>` + `shared_ptr<Registry>`）、`topo/registry.cpp`（per-root 实体表、topo_id = TopExp 顺序位置）、`topo/tagging.hpp`（TagBinding/TagScope/LineagePolicy…）、`topo/delta.{hpp,cpp}`（TopoDelta/TopoEntry/TopoRef）、`topo/recorder.{hpp,cpp}`（Recorder/record_operation 单指针测试）。
- **语义**：`semantic/tracking_*.cpp`（各操作族把 OCCT 历史转成 TopoDelta 证据）、`semantic/finalize.cpp`（finalize 流水线）、`semantic/autotag.cpp`（把源标签投影到结果面/边）、`semantic/role_tags.cpp`（输出角色标签）。
- **操作符**：`ops/geometry/`（基元/曲线，`evaluate_scalar` + `guarded` + `finish_solid`）、`ops/features/`（拉伸/布尔/圆角/阵列 + 各 `*_diagnosis.cpp`）。
- **草图/QL**：`sketch/`（文档 + 约束 → 方程 lowering + Gauss-Newton/SVD 求解 + 可插拔 backend）、`ql/`（`ShapeSelector` 惰性选择器 + 谓词编译 + 属性解析）。
- **reactive**：`reactive/{expr,expr_graph,vars,units,graph,record,session,recompute,element_ref,digest,lineage}.cpp`。
- **io**：`io/{mesh,mesh_cache,serialize,hash,json,brep,value_codec,tag_codec}.cpp`。

### 3.3 运行时（`src/simplecadapi/runtime/`）

- `runner.py`（`run_notebook`/`use`）、`executor.py`（`SimpleCadExecutor`，每 cell 一个 session）、`cache.py`（`CellCache`/`CellDigests`/`_CellMemory`）、`deps.py`（依赖静态分析 + digest）、`params.py`（参数发现 + saved values）、`projection.py`（`find_product`/`project_product`）、`config.py`（`[tool.simplecadapi]` 头）、`children.py`（子 notebook digest）、`cells.py`（cell key + 源映射）、`lineage.py`（操作节点随缓存条目存取）、`_marimo.py`（marimo 私有接口集中）。

## 4. 职责边界（谁实现什么，谁依赖什么）

| 关注点 | 由谁承担 | 证据 |
| --- | --- | --- |
| B-Rep 几何与拓扑运算 | **OCCT**（`BRepPrimAPI_MakeBox`、`BRepFilletAPI_MakeFillet`、布尔、网格化…）；项目包装类型、验证、整理错误、记录历史 | `kernel/builders.cpp:36-52`；`ARCHITECTURE.md` |
| 结构化错误 | 项目：`ErrorSpec` + `guarded`/`occt_guard`，把 OCCT `Standard_Failure` 译成 `KernelError`，最终在 Python 侧变成 `SimpleCADError` | `error.hpp:187-214`、`occt_guard.cpp:10-19`、`common.cpp:133-163` |
| 单位/量纲 | **reactive 层**（`units.cpp`、`expr.cpp` 的 `infer_expression`）；`core/` 的 `Scalar`/`Value` 无单位概念 | agent1 §3e；`units.cpp:139-159` |
| 标签/lineage/稳定引用 | 项目在 OCCT 历史之上定义：tag 数据模型、TopoDelta、tracking、finalize、ElementRef | `tagging.hpp`、`tracking_core.cpp`、`element_ref.cpp` |
| 约束草图求解 | 项目自研 native 求解器（Gauss-Newton + SVD，可插拔 backend，默认 `"scad-native"`） | `sketch/solver/{newton,dense,native_solver}.cpp` |
| QL 选择 | 项目：惰性 `ShapeSelector` + 谓词编译 + 属性解析；`scad.ref` 是谓词，历史解析委托给 `ReferenceResolver` | `ql/resolve.cpp:105-178`、`ql/reference.cpp` |
| notebook cell 执行/缓存 | marimo 提供 cell 依赖与执行；SDK 叠 per-cell 依赖摘要、GraphSession 录制、产品投影 | `runtime/runner.py`、`runtime/cache.py`、`runtime/deps.py` |
| 操作级重算 | 项目 native `recompute`（重放操作图、复用 memo），与重跑 Python cell 是两回事 | `reactive/recompute.cpp:142-214` |

## 5. 关键设计取舍（源码/文档印证）

1. **建模在 C++、Python 只转发**：把旧 Python 端口「包一层 OCCT + 线程开销」的语义保留（存活标签、结构化错误、符号参数），代价砍掉（惰性拓扑、语义状态按需分配、kernel 调用可放 GIL）。见 `ARCHITECTURE.md:9-25`。
2. **拓扑惰性 + per-root Registry**：`Solid` 只是两个 `shared_ptr` + `TopoDS_Shape`；面/边按枚举才产生，且同一 root 下共享同一 `Entity`，一个句柄设的标签所有句柄可见。见 agent1 §4。
3. **语义状态 first-write 分配**：`SemanticState` 在首次写标签时才分配——「大多数实体从不被打标签」。见 `internal.hpp:26-27`。
4. **记录是 one-pointer-test**：`record_operation` 只做 `if (Recorder* r = current_recorder()) r->record(...)`；无 recorder 时零开销，`record_for` 连 `OpRecord` 都不构建。见 `recorder.hpp:142-145`、`ops/geometry/internal.hpp:42-48`。
5. **每 cell 一个 GraphSession**：node id 按 cell key 命名空间化，cell 重跑替换自己的节点；跨 cell 靠 shared_lineage 从进程级 registry adopt。见 `runtime/executor.py`、`runtime/cells.py:51-63`。
6. **cell 缓存叠在 marimo 之上**：marimo 按 cell code + 读取值 key 缓存，看不到本地模块/子 notebook/声明 inputs，SDK 为此叠 per-cell 依赖摘要。见 `runtime/cache.py:1-20`。
7. **两张图不是一回事**：Python/marimo cell 依赖图（变量级）vs CAD 操作图（操作级），在 cell/session 边界相遇；native `recompute` 是第三套操作级 API。见公共 [模块关系](../../architecture/module-relationships.md) 与 agent3 §1。
8. **容差单点收敛**：项目自己的「是否零/相等/平行」阈值集中在 `tol::` 命名空间；OCCT 的 `Precision::*` 不复制，留在各自调用点。见 agent2 §2。

## 与其它模块的关系

- **运行时（`sca run`）**：模块 B 的执行入口；Agent（模块 A）交付建模后经它无界面运行、覆盖参数、捕获包。
- **编辑器（模块 D）**：编辑器 kernel 复用同一套 `SimpleCadExecutor`/cell 缓存；`runtime/live.py` 从 kernel 值生成预览（网格化在 `io/mesh.cpp`，是模块 B 的几何→显示边界）。
- **几何/SDK 边界**：`translator/`、`inspect/`、`scene/`、`artifacts/`、`recording/serializer.py` 留在 Python（`ARCHITECTURE.md:116-119` 明确列为移植范围之外）；`params/tolerance.py` 在 native `Var`/`Expr`/`Const` 之上原样运行。
