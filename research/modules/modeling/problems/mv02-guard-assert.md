# MV-02：参数守卫用裸 `assert`，与 SDK 结构化错误脱节

**分类**：已复现的示例缺陷（模式性问题，示例/验证契约层）。

## 现有实现

示例的参数可行性守卫全部用 Python 裸 `assert`，而非 SDK 的结构化 `SimpleCADError`：

- 法兰盘 cell 守卫 G1–G4（[`flange_plate.py:104-120`](../../../../SimpleCADAPI/examples/flange_plate/flange_plate.py#L104-L120)）；
- BLDC 执行器 `dimensions.py:204-216`（空气隙、定子/壳体半径相等、环形嵌件半径、腹板凸台-紧固孔间距等）；
- L 形电机座 `dimensions.py:310-317`（`d_motor/2 < D`、`r_corner > r`、`plate_t ≥ 5` 等，带中文消息）。

而 SDK 的操作符统一走结构化错误：`ErrorSpec` + `guarded`（[`core/error.hpp:155-196`](../../../../SimpleCADAPI/src/cpp/include/scad/core/error.hpp#L155-L196)），失败时给出 what_happened / possible_causes / how_to_fix / measurements / evidence / repair / inventory，Python 侧变成 `SimpleCADError(ValueError)`（[`_cpp/errors.py`](../../../../SimpleCADAPI/src/simplecadapi/_cpp/errors.py)）。

## 根因

「几何操作」与「参数可行性检查」用了两套错误语义：前者是 SDK 的 LLM 友好结构化错误，后者退回裸 `assert`。守卫是示例作者手写的业务校验，未接入 SDK 错误模型。

## 证据

- 静态：三处示例均用 `assert`；SDK 无「参数可行性守卫」的一等 API，示例只能自己写。
- 两个具体后果：(1) `python -O` 会整体剥离 `assert`，守卫静默消失（未运行验证，但属 Python 语义事实）；(2) 失败是 `AssertionError`，无 SDK 的修复指引字段，Agent 拿到的信息比操作符失败时少。

## 触发场景

Agent 改参触发守卫失败；`-O` 优化运行；任何想复用「可行性检查」诊断的宿主。

## 验证结果

静态确认（多示例模式）；未运行 `python -O` 剥离对照。

## 改善思路（候选，未实施）

1. 示例守卫改用结构化错误（或提供一个 `scad.check(...)` / `require_feasible(...)` 辅助，把 `assert` 语义换成 `SimpleCADError`）。
2. 至少明确：守卫不可依赖会被 `-O` 剥离的机制；或提供 lint/验证脚本检查守卫是否使用可剥离结构。

## 预期工作量

小-中（示例改造 + 可能的 SDK 辅助 API + 测试）。

## 课程相关性

中：错误模型一致性、契约式验证；不如几何本身「图形学」，但直接关系「Agent 能否据此自动修复」。

## 验收指标

守卫失败抛结构化错误（或明确拒绝 `-O` 场景）；失败信息含数值依据与修复指引。
