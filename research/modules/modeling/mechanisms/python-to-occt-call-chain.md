# 机制：Python → C++ → OCCT 调用链与绑定适配

## 它解决什么

建模 API 的「表面」是 Python（`scad.make_box_rsolid(...)`），「实质」是 C++20 + OpenCASCADE。本机制回答：一次 Python 调用如何穿过绑定层、在 C++ 操作符里完成输入验证、调用 OCCT、录制操作图、落到语义标签，再回到 Python——以及 Python 侧如何在不重写几何的前提下补齐 pybind11 缺的「signature/docstring/结构化错误/Pieces」体验。

## 关键调用链（以 `make_box_rsolid` 为样本，agent1 逐行确认）

1. **绑定注册**：[`bind_ops_geometry.cpp:267-295`](../../../SimpleCADAPI/src/cpp/bindings/python/bind_ops_geometry.cpp#L267-L295)。lambda 收 `const Length& width, ...` 与 `OptionalString` 标签参数，转成 `make_box_rsolid(width, height, depth, center, BoxTags{...})`。
2. **类型转换（caster）**：[`bindings.hpp:106-150`](../../../SimpleCADAPI/src/cpp/bindings/python/bindings.hpp#L106-L150)。`Scalar` caster 装 `float`/`int` 或表达式对象（`ExprBase`）入 `scad::Scalar`；`Length`/`Point3`/`Direction3` 是 `Renamed<T,Tag>`（`semantic_types.hpp:82-91`），只提供签名名，**不做单位转换**。
3. **操作符主体**：[`box.cpp:9-70`](../../../SimpleCADAPI/src/cpp/src/ops/geometry/box.cpp#L9-L70)。静态 `ErrorSpec`（`:12-19`）→ `guarded(kSpec, ...)`（`:20`）→ `evaluate_scalar(width,"width")`（`:31-33`，非有限抛 `ValueError`）→ `w<=0||h<=0||d<=0` 抛错（`:34-35`）→ `current_cs()` 定位（`:37-39`）→ `tracked_box(...)`。
4. **OCCT 调用**：[`kernel/builders.cpp:36-52`](../../../SimpleCADAPI/src/cpp/src/kernel/builders.cpp#L36-L52)。`occt_guard` 包裹 `BRepPrimAPI_MakeBox(...)`，`builder.Build()` + `require_done`（`:40-41`），六个角色面用 `builder.BottomFace()/TopFace()/...`（`:42-50`）。
5. **tracking**：[`semantic/tracking_primitives.cpp:13-30`](../../../SimpleCADAPI/src/cpp/src/semantic/tracking_primitives.cpp#L13-L30)。`from_primitive` 用 `DeltaBuilder` 把角色证据写成 TopoDelta。
6. **finalize + 录制**：[`semantic/finalize.cpp:315-331`](../../../SimpleCADAPI/src/cpp/src/semantic/finalize.cpp#L315-L331)（`finalize_tracked_shape`）规划输出标签、验证角色、`record_now`（`:255-259`）→ `record_operation(record, {shape})`。

## 绑定层如何补 Python 体验（`_glue/compat.py`）

pybind11 的 builtin 函数没有 Python `inspect.signature`、没有 SDK 的 docstring、也不会返回 `Pieces`。`compat.prepare`（[`compat.py:138-230`](../../../SimpleCADAPI/src/simplecadapi/_glue/compat.py#L138-L230)）一次性：

1. **错误翻译**：`_install_errors`（`:32-135`）把 `nat.errors.make_error` 替换成返回 `SimpleCADError` 的工厂（[`_cpp/errors.py`](../../../SimpleCADAPI/src/simplecadapi/_cpp/errors.py)）。
2. **signature**：`with_signature`（`:565-605`）从 pybind11 docstring 首行解析出 `inspect.Signature`，并按 `SPLITS/TAKES_PIECES` 决定返回 `Pieces` 还是逐 piece 应用。
3. **docstring**：`apply_docstrings`（`:652-684`）从 `docstrings.json`（旧 Python 操作符的文档）回填。
4. **module 名**：`_name_modules`（`:396-425`）按 `modules.json` 给 native 对象设 `__module__`，使 `help()`/错误文本/pickle 与旧 SDK 路径一致。

## 设计为什么这样

- **语义保留、代价砍掉**：C++ 移植保留「存活标签、结构化错误、符号参数」，砍掉 Python 包装树、解释器逐操作线程记账（`ARCHITECTURE.md:9-25`）。
- **记录是 one-pointer-test**：`record_operation`（[`recorder.hpp:142-145`](../../../SimpleCADAPI/src/cpp/include/scad/topo/recorder.hpp#L142-L145)）只做一次 thread_local 指针判空；`record_for`（[`ops/geometry/internal.hpp:42-48`](../../../SimpleCADAPI/src/cpp/src/ops/geometry/internal.hpp#L42-L48)）在无 recorder 时连 `OpRecord` 都不构建。裸调用建模不付出录制开销。
- **单位在 reactive 层**：`core/` 的 `Scalar`/`Value` 无单位，操作符拿到的永远是 canonical 数值；单位/量纲在 `reactive/expr.cpp`（`infer_expression`）与 `reactive/units.cpp` 处理。绑定层的 `Length`/`Angle` 只是签名名。

## 与其它机制的关系

- 结构化错误的产生见 [error-and-tolerance-model](error-and-tolerance-model.md)。
- 标签/lineage 的落地见 [topology-tags-lineage](topology-tags-lineage.md)。
- 录制后的操作图/表达式图见 [operation-graph-and-recompute](operation-graph-and-recompute.md)。
- 运行时的执行/缓存见 [runtime-cell-cache](runtime-cell-cache.md)。
