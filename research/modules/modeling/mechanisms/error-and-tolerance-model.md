# 机制：结构化错误、标量/值与容差处理

## 它解决什么

面向 LLM 的 CAD SDK 需要失败时给出「发生了什么、可能原因、怎么修、技术细节、测量、证据」的修复指引，而不是裸异常；同时数值入口要统一拒绝 NaN/inf、量纲要一致、几何决策（是否重合/相切/相交/闭合）要有一致阈值。本机制覆盖错误模型、标量/值模型与容差处理三块。

## 1. 结构化错误模型（`core/error.*`）

**分层**（agent1 §2）：

- `ErrorSpec`（[`error.hpp:155-167`](../../../SimpleCADAPI/src/cpp/include/scad/core/error.hpp#L155-L167)）：每个操作符写一次的静态半段（operation / what_happened / possible_causes / how_to_fix），如 [`box.cpp:12-19`](../../../SimpleCADAPI/src/cpp/src/ops/geometry/box.cpp#L12-L19)。
- `guarded(spec, body)`（[`error.hpp:187-196`](../../../SimpleCADAPI/src/cpp/include/scad/core/error.hpp#L187-L196)）：try body；已结构化 `Error` 原样重抛；其它 `std::exception` → `raise_harness_error` 包成 `Error`。
- `occt_guard(body)`（[`error.hpp:205-214`](../../../SimpleCADAPI/src/cpp/include/scad/core/error.hpp#L205-L214)）：捕获 `...`，因为 OCCT 的 `Standard_Failure` 不派生自 `std::exception`。`rethrow_occt_failure`（[`occt_guard.cpp:10-19`](../../../SimpleCADAPI/src/cpp/src/core/occt_guard.cpp#L10-L19)）读 `GetMessageString()` + 动态类型名，抛 `KernelError(occt_class, message)`。
- `Error : ValueError`（[`error.hpp:119-130`](../../../SimpleCADAPI/src/cpp/include/scad/core/error.hpp#L119-L130)）携带 `operation_` + `guidance_`（`ErrorGuidance`：what_happened/possible_causes/how_to_fix/technical_details/signature/measurements/evidence/repair/inventory，[`error.hpp:97-108`](../../../SimpleCADAPI/src/cpp/include/scad/core/error.hpp#L97-L108)）。
- 文本渲染：`format_llm_error`（[`error.cpp:91-145`](../../../SimpleCADAPI/src/cpp/src/core/error.cpp#L91-L145)）产出 LLM 可读布局；`technical_details_of`（`:178-195`）把 `KernelError`→`occt_class + message`、`std::invalid_argument`→`ValueError` 等映射。

**Python 侧**：绑定层 `common.cpp:133-163` 的 `translate_general` 把 `scad::Error` 转成调用 `simplecadapi._cpp.errors.make_error(operation, guidance_dict, message, family)`；`_cpp/errors.py` 的 `SimpleCADError(ValueError)` 保留结构化字段。于是 C++ 一个结构化错误到 Python 变成真正的 `ValueError` 子类，带同样字段。

**ValueError/TypeError/IndexError 何时直接抛**：`guarded` 之外，`evaluate_scalar` 抛 `ValueError`（非有限）、kind 不匹配抛 `TypeError`（[`shape.cpp:15-20`](../../../SimpleCADAPI/src/cpp/src/topo/shape.cpp#L15-L20)）、越界 `pick` 抛 `IndexError`。`guarded` 内的这些异常会被包成结构化 `Error`。

## 2. 标量/值与单位（`core/scalar.*`、`core/value.*`、`core/packed_value.*`）

- `Scalar`（[`scalar.hpp:51-71`](../../../SimpleCADAPI/src/cpp/include/scad/core/scalar.hpp#L51-L71)）= 字面 `double` 或符号 `ExprPtr`；操作符只见 `ExprNode`（只有 `eval`/`repr`），具体 `Const/Var/Expr` 在 reactive 层。`evaluate_scalar`（[`scalar.cpp:28-35`](../../../SimpleCADAPI/src/cpp/src/core/scalar.cpp#L28-L35)）是**唯一**数值入口，非有限统一抛 `ValueError`。
- `Value`（[`value.hpp:89`](../../../SimpleCADAPI/src/cpp/include/scad/core/value.hpp#L89)）= JSON 式动态值（null/bool/int/double/string/array/object/tuple），`Object` 保插入序；`PackedValue` 压缩存储、`Symbol` 驻留字符串、recipe 表示「未知 tracking 载荷」这类纯函数小值。
- **单位不在 core**：`Scalar` 是裸 double，操作符拿到 canonical 数值。单位/量纲在 reactive 层（`units.cpp` 内置表、`expr.cpp::infer_expression` 的 add/sub 维度匹配、sin/cos 需 Angle 等）。绑定层 `Length`/`Angle` 是纯签名名，不转换。

## 3. 容差处理（`core/tolerance.hpp` + 各 diagnosis）

**项目级单点**：[`tolerance.hpp:60-94`](../../../SimpleCADAPI/src/cpp/include/scad/core/tolerance.hpp#L60-L94) 的 `scad::tol` 常量（`kZeroDirectionNorm 1e-15`、`kCoincidentPoints 1e-9`、`kEmptyVolume 1e-12`、`kNegligibleLength 1e-9`、`kSketchSolveResidual 1e-7`、`kFuzzyUnion{1e-7,1e-7,1e-5}`、`kSurfaceCoincidentDistance 1e-6`…）。头注释明确「OCCT 的 `Precision::*` 不复制，留在各自调用点」。

**几何决策怎么用阈值**（agent2 §2）：

- **重合**：loft 截面站心距 `> kCoincidentPoints` 视为不重合（[`loft_diagnosis.cpp:124-137`](../../../SimpleCADAPI/src/cpp/src/ops/features/loft_diagnosis.cpp#L124-L137)）。
- **相切**：blend 探针二面角在 180°±1.0° 内（[`blend_diagnosis.cpp:131-162`](../../../SimpleCADAPI/src/cpp/src/ops/features/blend_diagnosis.cpp#L131-L162)）；`edges_tangent_at_shared_vertex` 用 `<=1.0 || >=179.0`（[`probes.cpp:244-276`](../../../SimpleCADAPI/src/cpp/src/ops/features/probes.cpp#L244-L276)）。
- **相交**：布尔算 `kernel::common_shapes` 重叠，`volume < kEmptyVolume` 视为不交/太小（[`booleans.cpp:312-321`](../../../SimpleCADAPI/src/cpp/src/ops/features/booleans.cpp#L312-L321)）。
- **闭合**：`Wire::is_closed()`（OCCT）——拉伸门（[`extrusion.cpp:40`](../../../SimpleCADAPI/src/cpp/src/ops/features/extrusion.cpp#L40)）。
- **union 模糊容差**：唯一映射到 OCCT BOP 的 `SetFuzzyValue`；默认 `span*kFuzzyUnionRelative` 钳制到 `[min,max]`（[`booleans.cpp:131-148`](../../../SimpleCADAPI/src/cpp/src/ops/features/booleans.cpp#L131-L148)）。

**失败与清理（圆角/布尔）**：圆角出口双检查 `assert_blend_volume_monotonic`（[`blend_diagnosis.cpp:472-511`](../../../SimpleCADAPI/src/cpp/src/ops/features/blend_diagnosis.cpp#L472-L511)，体积退化/凸边反而增材即违例）与 `assert_blend_valid`（`:513-527`，先查源、再拒绝无效输出——即 CHANGELOG 所述「有效输入拒绝无效输出」）；cut/intersect 默认 `clean=True` 走 `ShapeUpgrade_UnifySameDomain`，统一失败保留原始结果（[`kernel/booleans.cpp:92-111`](../../../SimpleCADAPI/src/cpp/src/kernel/booleans.cpp#L92-L111)）。

## 与其它机制的关系

- 标量/表达式的符号形式与量纲推断见 [operation-graph-and-recompute](operation-graph-and-recompute.md)。
- 容差之上的制造容差传播（worst_case/rss）是 Python 侧 [`params/tolerance.py`](../../../SimpleCADAPI/src/simplecadapi/params/tolerance.py)，与本机制的几何阈值是两层。
