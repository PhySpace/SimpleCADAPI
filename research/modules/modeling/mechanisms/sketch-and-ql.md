# 机制：约束草图求解与 QL 选择语言

## 它解决什么

草图用「约束 + 少量标注」表达设计意图（画个近似形状，声明相切/同心/等长，求解器收敛到精确解）；QL 用声明式选择器从几何里稳定地选出「要倒角的那条边 / 要测量面积的那张面」，并要求数量可断言。两者是参数化建模的两个入口——前者描述形状、后者定位形状。

## 1. 约束草图（`sketch/`）

**表示**（[`sketch/types.hpp`](../../../SimpleCADAPI/src/cpp/include/scad/sketch/types.hpp)）：实体 `point|line|circle|arc|bspline|ellipse`；`SketchRef{sketch_id,entity_id,kind,subentity}`；`SketchEntity{id,kind,construction,data,scalars}`；`SketchConstraint{id,kind,targets,value,driving,metadata}`；`SketchSolveResult{status,dof,residual_norm,iterations,diagnostics,backend}`。

**文档与求解**（[`sketch.cpp`](../../../SimpleCADAPI/src/cpp/src/sketch/sketch.cpp)）：`add_*` 做逐实体校验（线端点不重合 `:313-314`、正半径 `:329-330`、椭圆轴不退化 `:372-377`、B 样条 degree 1..25 `:454-458`）；`solve()` 选 backend 并执行 `strict`/`require_fully_constrained`。

**求解器**（`sketch/solver/`）：
- lowering：`model.cpp` 建参数（点/半径/样条极点），先放 fix 约束、加隐式 arc 等半径规则，其余驱动约束降到残差方程；`lower_basic/symmetry/tangent.cpp` 是「约束→方程」。
- 系统：`system.hpp` 的 `Param`/`Pt`/`Residual`（返回 value+梯度 `Dual`），方程按 constraint_id 分 Block；`System::evaluate` 算残差 + Jacobian。
- 求解：`newton.cpp` 阻尼 Gauss-Newton + Jacobi-SVD 伪逆步（`newton_step:24-42`）；`dense.cpp` 单侧 Hestenes Jacobi SVD；DOF = unknowns − rank。结果码 SolveSpace 兼容（`kResultOkay/Inconsistent/DidntConverge/RedundantOkay`，`native_solver.cpp:21-24`）。
- **可插拔 backend**：`solver/backend.cpp` 提供 `register/get/set_default_sketch_solver_backend`；默认是自研 native 求解器 `"scad-native"`（version 1.0.0），容差 `kSketchSolveResidual 1e-7`、`max_iterations 80`。
- 失败诊断：非收敛时几何留在文档原处，`blame_by_incremental_consistency`/`blame_by_residual` 点名冲突约束；`diagnostics.cpp` 的 `raise_sketch_solve_failure`/`raise_sketch_underconstrained` 给结构化错误（含 measurement/repair/inventory/evidence）。
- `inspect_sketch_rsketchprofiles`（[`operators_promote.cpp:62-126`](../../../SimpleCADAPI/src/cpp/src/sketch/operators_promote.cpp#L62-L126)）返回 `{profiles, unusable, regions}`（闭合环、嵌套 depth、外环+孔 regions），profile/regions 发现在 `profile.cpp`/`regions.cpp`。

## 2. QL 选择语言（`ql/`）

**两种风格**：惰性 `ql.faces().where(...).exactly(1).resolve(part)`（`ShapeSelector`，不可变 fluent 值）与急切 `ql.select(items).where(...).first()`。

**解析流水线**（[`resolve.cpp:105-178`](../../../SimpleCADAPI/src/cpp/src/ql/resolve.cpp#L105-L178)）：集合运算（交）→ 候选源（scope items 或 boundary 遍历）→ 谓词过滤 → incident-face 约束 → order_by（稳定排序，末 key 先）→ limit → 基数断言。入口 `resolve(scope)/resolve(shape)/resolve_recorded`。

**谓词编译**（[`predicate.cpp`](../../../SimpleCADAPI/src/cpp/src/ql/predicate.cpp)）：谓词编译成扁平 pre-order 带子树跨度的程序；kind 有 `tag`（尾 `*` 通配）、`operation_event`、`origin_role`/`output_role`、`source_binding`/`source_topology`、`meta`、`property_compare`、`curve_type`/`surface_type`（都编译成 `geom.type`）、`ref`、`and/or/not`。

**属性**（[`property.cpp`](../../../SimpleCADAPI/src/cpp/src/ql/property.cpp)）：查找顺序 = `meta.<path>` 元数据 → 裸 dotted 元数据 → 注册 resolver（最长前缀）→ 内置 `topo.kind`、`topo.loop_role`、`geom.type`（LINE/CIRCLE/PLANE/CYLINDER/…，经 `BRepAdaptor_Curve/Surface`）、`geom.family`、`geom.bbox.*`、`geom.center.*`、`geom.normal.*`、`geom.length`/`area`/`volume`/`closed`。测量在 `EvalContext` 里 per-shape-per-run memoize，order_by + 范围检查不重复测量。

**基数**：`.exactly(n)`（[`selector.cpp:209-212`](../../../SimpleCADAPI/src/cpp/src/ql/selector.cpp#L209-L212)）记断言，`at_least`/`at_most` 同理；解析时 `raise_cardinality_failure`（[`diagnostics.cpp:438`](../../../SimpleCADAPI/src/cpp/src/ql/diagnostics.cpp#L438)）给 per-predicate 计数与 near-miss 清单。

**与 `scad.ref` 的区别**：`ql.ref(record)` 是谓词（[`reference.cpp:46-52`](../../../SimpleCADAPI/src/cpp/src/ql/reference.cpp#L46-L52)），存 `ElementRef` 载荷，解析委托给 `ReferenceResolver`；纯 `ShapeSelector` 只在你已持有的形状上做「拓扑枚举 + 标签 + 测量几何」，是即时查询；`ElementRef` 走历史定位（见 [operation-graph-and-recompute](operation-graph-and-recompute.md)）。

## 与其它机制的关系

- 草图画完的 wire/face 是拉伸/扫描的输入，其 profile 边在 `tracking_sweeps.cpp` 里作为侧面 generated 的 source（见 [topology-tags-lineage](topology-tags-lineage.md)）。
- QL 是法兰盘验证与选边卡的主力（见 [case](../cases/flange-plate-modeling-chain.md)）。
