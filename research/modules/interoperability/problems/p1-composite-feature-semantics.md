# P1：复合特征（圆周/线性阵列）的语义保持

## 原始建模意图

用户写 `scad.var` 声明 `BOLT_COUNT`（孔数），用 `radial_pattern_rsolidlist(shape, center, axis, count, total_rotation_angle)` 生成孔阵，期望交付后能像改 `flange_od` 一样把孔数 8 改成 6，且下游特征（如圆角）跟随更新。线性阵列同理（`linear_pattern_rsolidlist(shape, direction, count, spacing)`）。

## 当前表示方式

- **记录层**（[`src/cpp/src/ops/features/patterns.cpp`](../../../../SimpleCADAPI/src/cpp/src/ops/features/patterns.cpp)）：`recording_session_active()` 时，`radial_pattern_rsolidlist` 把 `count` 个副本展开为逐副本 `translate_shape`（第 1 个，零位移）与 `rotate_shape`（第 2..N 个，`step*i`）；`linear_pattern_rsolidlist` 同理展开为 `count` 个 `translate_shape`。只有**会话外**才 `record_operation` 成单条 `radial_pattern`/`linear_pattern`（带 `count`/`total_rotation_angle`/`spacing`）。
- **意图痕迹**（`patterns.cpp#L13-L21`）：每个副本被 `mark_pattern_member` 打上 `solid.pattern.radial`（或 `.linear`）tag 与 `geo.pattern={type, index}` 元数据。
- **表达式资格**（[`expr_graph.cpp#L274-L287`](../../../../SimpleCADAPI/src/cpp/src/reactive/expr_graph.cpp#L274-L287)）：`count` 在 `is_discrete_param_name` 的名单里，`canonicalize_params` 对离散参数直接 `continue`，**即使显式传了符号参数也不会写成表达式**。

## 信息在哪个环节丢失/降级

两层：

1. **记录层展开**：`count` 与 `total_rotation_angle`/`spacing` 以**求值后常量**（`step*i`）进入各副本节点；图里没有单条阵列节点，也没有「孔数/总转角/间距」这个可编辑参数。
2. **表达式资格**：`count` 被 `is_discrete_param_name` 判为离散，`canonicalize_params` 跳过其表达式化——即便记录层保留阵列节点，`count` 也无法作为符号参数进入 `param_exprs`（除非放宽离散判定，但 `count` 本质是整数）。

翻译层无阵列 emitter（FreeCAD/SolidWorks/Fusion 都没有 `PatternEmitterMixin`），`make_translate_rshape`/`make_rotate_rshape` 在 FreeCAD 折叠为 placement 或 `App::Link`（[`emitters/transforms.py#L50-L123`](../../../../SimpleCADAPI/src/simplecadapi/translator/freecad_translator/emitters/transforms.py#L50-L123)），因此即便目标 CAD 有原生阵列（Draft::PolarArray / PartDesign::PolarPattern / SolidWorks CircularPattern / Fusion CircularPattern），当前链路也无阵列节点可映射。

## 源码与能力声明依据

- [`patterns.cpp#L25-L109`](../../../../SimpleCADAPI/src/cpp/src/ops/features/patterns.cpp#L25-L109)（线性/径向阵列的会话内展开）。
- [`bind_ops_features.cpp#L794-L802`](../../../../SimpleCADAPI/src/cpp/bindings/python/bind_ops_features.cpp#L794-L802)（`radial_pattern_rsolidlist` 绑定，`count` 为 `Count` 离散标量）。
- [`expr_graph.cpp#L274-L287`](../../../../SimpleCADAPI/src/cpp/src/reactive/expr_graph.cpp#L274-L287)（`is_discrete_param_name` 含 `count`）、`#L326-L347`（`canonicalize_params` 跳过离散参数表达式化）。
- 三套 `capabilities.py` 的 op 表均**无**阵列 op；`emitters/` 无阵列 emitter。
- 第三阶段实测：八孔图有 1 平移 + 7 旋转、无阵列节点、表达式列表无 `bolt_count`（见 [`../cases/flange-radial-pattern.md`](../cases/flange-radial-pattern.md) 与 [`../../../opportunities/interoperability.md#ir-01`](../../../opportunities/interoperability.md)）。

## 实际影响及验证状态

- **功能缺口（已确认）**：此示例图中未保留「孔数」编辑语义。8→6 只能在源 notebook 改参重跑（已实测成功），不能通过图/目标 CAD 的「单参可编辑」实现。
- **边界**：不表示「不能改」；不断言任何后端绝无可能从几何/源码推断出阵列。`solid.pattern.*` 痕迹的存在说明「这些副本属于同一阵列」是可识别的，但「阵列的驱动参数（count/angle/axis/center）」不完整（`geo.pattern` 只有 type+index，无 count/axis/angle/center）。

## 初步改善路径

**路径 A（记录层保留高层特征）**：会话内也 `record_operation` 单条 `radial_pattern`/`linear_pattern` 节点（`count`/`total_rotation_angle`/`spacing` 作为参数，`center`/`axis`/`direction` 作为点/向量参数），副本仍作为其输出槽。代价：要放宽 `is_discrete_param_name("count")` 或为阵列单独处理整数参数的表达式化；且要保证现有「逐副本」语义（tag lineage、拓扑增量）不被破坏。优点：翻译层能直接映射到原生阵列。

**路径 B（翻译层识别高层特征）**：翻译层在图里识别「共享 `solid.pattern.radial` tag + `geo.pattern.index` 连续」的副本簇，从副本 placement 反推 center/axis/angle/count，发射原生阵列。优点：不改记录层，兼容历史包。缺点：反推脆弱（需处理 0°/360° 环绕、成员重叠、镜像/多阵列混合），且 `count` 仍是求值常量，无法「改参数」——只能得到「原生阵列形状」，得不到「可编辑的孔数参数」。

> 初步判断：路径 A 才能实现真正的「目标 CAD 内改孔数」；路径 B 只能提升「原生阵列形状保真」，不解决参数可编辑。二者可组合（A 记录、B 作为旧包兼容）。

## 涉及的数据结构和转换模块

- `scad/reactive/graph.hpp`（`OperationNode` 的 `params`/`param_exprs`/`output_count`）、`reactive/expr_graph.hpp`（`canonicalize_params`、`is_discrete_param_name`）。
- `ops/features/patterns.cpp`、`bind_ops_features.cpp`。
- 三个翻译器的 `emitters/`（新增 `PatternEmitterMixin`）与 `capabilities.py`（新增阵列 op 的能力声明）。

## 实现难度及风险

- 路径 A：中。风险在「阵列节点输出槽多（N 个副本）」与现有 `output_count`/重放校验的兼容；以及整数 `count` 的表达式化边界（语义上「孔数」是离散的，表达式化可能引入非整数取整问题）。
- 路径 B：中。风险在反推的歧义（成员重叠、多阵列、非均匀旋转）与 `0/360` 环绕。
- 二者都不改数据格式、不涉及 STEP/OCCT 底层，风险可控。

## 评价指标与验收方法

1. **图上单参可编辑**：同一模型对照 8→6，`graph` 中存在带 `count` 的阵列节点（路径 A）或翻译器发射原生阵列（路径 B）。
2. **目标 CAD 原生阵列**：FreeCAD 生成 `Draft::PolarArray`/`PartDesign::PolarPattern` 且下游圆角仍更新；改孔数后阵列成员数跟随。
3. **几何一致性**：阵列重建后的体积/孔位/孔数与源 STEP 一致（对照 [`../mechanisms/step-export.md`](../mechanisms/step-export.md)）。
4. **不回归**：现有八孔法兰的 Feature Graph 重放、`sca run` 8→6、STEP 导出均不退化。
