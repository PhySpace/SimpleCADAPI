# MV-01：法兰孔阵守卫未覆盖相邻孔重叠，重叠时下游 Pieces 报错

**分类**：已复现的示例缺陷（示例/验证契约层，非 SDK 内核缺陷）。
**承接**：公共候选 [MV-01](../../../opportunities/modeling-validation.md)。

## 现有实现

法兰盘的参数可行性守卫（[`flange_plate.py:96-121`](../../../../SimpleCADAPI/examples/flange_plate/flange_plate.py#L96-L121)）检查四条 G1–G4：中心孔<凸台、孔到**外缘**的轮辐宽下限与禁相切、孔与凸台根部圆角不干涉、根部圆角≤凸台高。**没有任何一条用 `BOLT_COUNT` 求相邻孔中心距** `PCD × sin(π/N)`。

## 根因

守卫关心「孔↔外缘/凸台」的关系，缺「孔↔孔」的相邻中心距检查。当相邻中心距 < 孔径（11 mm）时，`radial_pattern_rsolidlist` 产生互相重叠的孔刀，`cut_rsolid` 把 body 切成多个不相交的 piece，返回 `Pieces`（`list` 子类）；下游 `fact_card` 把结果当单个 `Solid` 调 `get_volume()` → `AttributeError`。

## 证据（本轮运行时复现）

脚本：`E:/CAD/rt02-scratch/mv01-case/driver.py`，`run_notebook(cache=False, overrides={BOLT_D:11.0, BOLT_PCD:84.5, BOLT_COUNT:N})`。

| 孔数 N | 相邻中心距 | 结果 |
| --- | --- | --- |
| 24 | 11.029 mm（> 11） | 成功，24 个独立孔壁，体积 81850.015 |
| 25 | 10.591 mm（< 11） | 守卫不拦截；`AttributeError: 'Pieces' object has no attribute 'get_volume'` |

## 触发场景

用户只提高 `BOLT_COUNT` 想增加紧固点。需求明确要求「不可行参数在建模前显式失败」（[`REQUIREMENTS.md:7`](../../../../SimpleCADAPI/examples/flange_plate/REQUIREMENTS.md#L7)）。

## 验证结果

**已复现**。是示例前置验证与诊断的缺陷，**不是** OCCT 布尔错误，也没有静默交付成功——`Pieces` 是设计保留的 notebook 值（[`part-holds-one-solid.md:81-82`](../../../../SimpleCADAPI/design-docs/part-holds-one-solid.md#L81-L82)），SDK 让切分显式可见符合设计。

## 改善思路（候选，未实施）

1. 守卫增加 G5：相邻孔中心距 `PCD × sin(π/N) > BOLT_D`（保持独立通孔），与其它 G 一样显式失败。
2. `fact_card` 区分 `Solid`/`Pieces`（或建模路径上显式处理切分）。
3. 通用化：为「孔阵/阵列是否保持独立实体」这类业务意图提供可复用的前置检查，而非每个示例手写。

## 预期工作量

小（改示例守卫 + `verify.py` 补一条 25 孔探针；通用化则中等）。

## 课程相关性

中-高：几何参数可行性、边界条件（相邻中心距 == 孔径的临界相切/重叠）、B-Rep 切分的拓扑后果，都是图形学与几何建模的典型主题。

## 验收指标

25 孔在建模前显式失败并给出可读错误（含依据数值）；24/25 与相邻距 == 孔径的边界处行为确定、可复现。
