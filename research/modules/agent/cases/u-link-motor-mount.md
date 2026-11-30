# 案例：u_link_motor_mount — 从需求到 14 阶段、跨会话交付的完整轨迹

这是官方示例中最完整的"单件建模 → 装配"记录，能同时说明：角色模型、验证契约、失败修复、以及**跨会话状态如何在文件里存活**。源码基线同 [research-log](../research-log.md)。

## 工件布局

```
examples/u_link_motor_mount/
  REQUIREMENTS.md        # 需求 + 假设/Ask-or-Record 账本 + S8..S14 变更记录
  BUILD_PLAN.md          # 阶段 S1..S14 + Verifier contract + Hypothesis 结果 + 失败修复
  session_transcript.md  # 宿主(OpenCode/glm-5.3) 568 条消息的完整会话
  u_link.py, shell.py    # part notebook（每 cell 一个 feature）
  u_link_motor_mount.py  # 装配 notebook（scad.use 组合两个 part）
  dimensions.py, common.py # 共享尺寸/守卫、扫掠/刀具 helper
  verify/                # acceptance.py + sN_verify.py + sN_hypothesis.py + render_check.py
  export.py              # 包、STEP、STL、渲染
```

## 需求侧的轨迹（REQUIREMENTS.md）

- 初版用 prose + 一轮批量 5 问确认；`Ask-or-Record` 账本区分 asked/assumed，每条 assumed 带理由（如 `fillet_r=1.2 ASSUMED`，因 `<thickness/2`）。
- 后续 S8→S14 每轮都**显式撤销前案**并记录新案：S8 背腔+卡扣 → S9 弃卡扣换 boss 柱 → S10 弃方形腔换 75% 剖分+轮廓贴合 shell → S11 两刀工艺修正（用户指出底面错误）→ S12 防割手圆角 → S13 走线窗。每轮写明"新参数/移除参数/守卫更新/验证意图"。

## 计划侧的轨迹（BUILD_PLAN.md）

- Role 2 定 datum（原点=底部圆柱轴线中点，+X 沿连杆，+Y 向上）+ 构造策略（profile-driven：圆截面沿带拐角圆弧路径 sweep）。
- 每阶段：`Verifier contract: <输出> / Criteria: <C1..Cn> / Script: <路径>` + Hypothesis 结果（H1..Hn 采用/known-bad）+ 阶段证据（`verify/sN_verify.py 全 PASS`）。
- 失败修复被记录为可复读的教训，例如：
  - S4 `tag 经 fillet lineage 断裂 n=0 → 模型修复：倒角后重打标（检查不放松）`；
  - S6 参数变体扫描暴露两条缺失守卫 → 收紧为 `fr < thickness/4`；
  - S10 "布尔越界纪律"、"cut vs intersect 语义事故"、"fillet 静默负体积"；
  - S12 矩形口圆角内核崩溃 → 源型圆角（rounded-rect extrude）是唯一稳定方案。

## 一条真实调用链（Role 3/4 的验证先行）

```
Role 3（Verifier Planner）：读 geometric-validation + 精确 API 页
  → 写 S1 的 Verifier contract（C1 体积=Pappus±0.5% / C2 恰2平面端盖 / C3 bbox / C4 源码守卫）
  → 跑 hypothesis（H4 known-bad：体积门拒绝 +5% 扰动 ✓ 证明检查有区分度）
  → 产出 verify/s1_verify.py，更新 BUILD_PLAN.md
Role 4（Builder）：读 feature-ordering + feature-tree-convention + notebook-cell-design
  → 写 u_link.py 的 S1 cell（sweep 生成 U 杆）
  → 跑 verify/s1_verify.py → 全 PASS
Role 3 复跑验证 → S1 关闭，进入 S2
```

## 跨会话接续的观察

- `session_transcript.md` 证明**同一会话内**交接充分（用户定向、失败、修复都在对话里）。
- 但这些对话被**编译进文件工件**（REQUIREMENTS 的修订史、BUILD_PLAN 的教训、verify 脚本）后，才可能被新会话继承——继承的前提是新会话**主动找到并读全**它们。详见 [SK-01](../../opportunities/skill-loading.md) 与 [findings.md](../findings.md)。

## 与本模块机制的对位

| 案例现象 | 对位机制 |
| --- | --- |
| Ask-or-Record 账本、Assumed 理由 | [requirement-refinement 澄清策略](../../../SimpleCADAPI/docs/skill/references/domains/requirement-refinement.md#L91-L124) |
| Verifier contract + Hypothesis 先行 | [role-3-verifier](../../../SimpleCADAPI/docs/skill/references/workflows/single-part-modeling/role-3-verifier.md) |
| 阶段输出边界 + 未包含 | [role-2-plan](../../../SimpleCADAPI/docs/skill/references/workflows/single-part-modeling/role-2-plan.md) |
| 失败分类与修复 | [failure-and-repair](../../../SimpleCADAPI/docs/skill/references/discipline/failure-and-repair.md) |
| tag/fillet lineage 断裂 | SDK_DEFECTS 里 stable-refs 系列（#31/#33/#56…）的 Agent 侧复现 |

> 注：此案例是**官方示例工件**（历史产物），不是本轮调用大模型新生成；它对"工作流如何落地"是强证据，但对"当前版本 SDK 运行时是否如此"仍以源码与测试为准。
