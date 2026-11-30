# 案例：法兰盘一条建模调用链 + 可行性守卫与验证

本例以仓库自带 [`examples/flange_plate/flange_plate.py`](../../../SimpleCADAPI/examples/flange_plate/flange_plate.py) 为对象，追踪「参数声明 → 守卫 → 建模 → 外置验证」的完整路径，并顺带说明 MV-01 的机制来源。公共案例 [法兰盘工作流](../../cases/modeling-workflow.md) 已覆盖「需求→展示→改参→导出」，这里只补模块 B 关心的源码级调用链。

## 1. 参数：`scad.var` 与守卫

- 参数用 `scad.var(name, default, comment=..., unit=...)` 声明（[`flange_plate.py:53-80`](../../../SimpleCADAPI/examples/flange_plate/flange_plate.py#L53-L80)），例如 `BOLT_COUNT = scad.var("bolt_count", 8)`。`Var` 在 C++ 侧保留 name/default/comment/tolerance/unit/tolerance_unit（`expr.hpp:122-174`），CLI 覆盖按 **name** 绑定（`expr.cpp:407-412`），这是 `sca run --set BOLT_COUNT=6` 能定位变量的机制。
- 守卫 cell（[`flange_plate.py:96-121`](../../../SimpleCADAPI/examples/flange_plate/flange_plate.py#L96-L121)）把 `scad.var` 转 `float` 后做 G1–G4 检查，**全部用 Python `assert`**。G2a/G2b 检查「孔到外缘」轮辐宽与禁相切，**不检查相邻孔中心距**——这是 MV-01 的直接来源。

## 2. 建模：从 `make_cylinder_rsolid` 到 OCCT

以 `flange_disc = scad.make_cylinder_rsolid(...)`（[`flange_plate.py:127-130`](../../../SimpleCADAPI/examples/flange_plate/flange_plate.py#L127-L130)）为例的调用链：

1. **Python 名 → 绑定**：`make_cylinder_rsolid` 在 `bind_ops_geometry.cpp:303-320` 用 pybind11 注册；`radius`/`height` 是 `Length`（`Renamed<Scalar,LengthTag>`），`bottom_face_center`/`axis` 是 `Point3`/`Direction3`（`Scalar3` 数组），由 `bindings.hpp:106-150` 的 `Scalar` caster 装入。
2. **操作符主体**：`ops/geometry/` 里 `make_cylinder_rsolid` 在 `guarded(kSpec, ...)` 内 `evaluate_scalar` 取数值、检查正半径/正高，经 `current_cs()` 定位，调用 `tracked_cylinder(...)`。
3. **OCCT**：`kernel/builders.cpp` 里 `BRepPrimAPI_MakeCylinder`（`occt_guard` 包裹），构建出原始 `TopoDS_Shape`。
4. **tracking**：`semantic/tracking_primitives.cpp` 用 `DeltaBuilder` 把基元的角色证据（`cylinder.side` 等）写成 TopoDelta。
5. **finalize**：`semantic/finalize.cpp` 规划输出标签、把角色标签落到面/边、若 recorder 激活则 `record_operation(record, {solid})`。

后续每个特征都是一个 cell：`union_rsolid`（加凸台）、`cut_rsolid`（中心孔、螺栓孔阵）、`fillet_rsolid`（两处圆角）。圆角前用 QL 选边卡（[`flange_plate.py:176-186`](../../../SimpleCADAPI/examples/flange_plate/flange_plate.py#L176-L186)）`.exactly(1)` 承重，选边失败显式抛错——这是需求「圆角前打印选边卡」的落点。

## 3. MV-01 的机制路径

- 螺栓孔 cell（[`flange_plate.py:156-168`](../../../SimpleCADAPI/examples/flange_plate/flange_plate.py#L156-L168)）：`radial_pattern_rsolidlist(count=...)` 把原型孔刀绕 Z 轴均布复制，再 `cut_rsolid(center_bore, _tools)`。
- 当 `BOLT_COUNT` 使相邻孔中心距 `PCD × sin(π/N)` 小于孔径 11 mm 时，孔刀互相重叠，`cut_rsolid` 把 body 切成多个不相交的 piece，返回 `Pieces`（`list` 子类，[`_glue/pieces.py:75-81`](../../../SimpleCADAPI/src/simplecadapi/_glue/pieces.py#L75-L81)）。
- `fact_card`（[`flange_plate.py:34-38`](../../../SimpleCADAPI/examples/flange_plate/flange_plate.py#L34-L38)）把返回值当作单个 `Solid` 调 `get_volume()`，`Pieces` 无此方法 → `AttributeError`。守卫 G1–G4 全过、未拦截，缺陷在「示例守卫没覆盖孔重叠」与「下游 fact_card 未区分 Solid/Pieces」，而非 SDK 布尔错误。详见 [findings.md](../findings.md) MV-01。

## 4. 外置验证

[`verify.py`](../../../SimpleCADAPI/examples/flange_plate/verify.py) 是「几何验证不进建模 notebook」的落点：`run_notebook` 取产品，用 QL 按 `geom.type`/`geom.area`/`geom.length`/`geom.center`/`geom.normal` 选面/边并断言数量与尺寸（体积、外壁、凸台顶/底、N 个 ⌀11 孔壁、中心孔缘、3 张 TORUS 圆角面、包回读 + STEP 非空）。它演示了 QL 属性查询（`ql/property.cpp` 的 `geom.*`）在验收中的用法，也说明「独立验孔」比「生成了实体」更贴近需求（见 [modeling-validation](../../opportunities/modeling-validation.md)）。
