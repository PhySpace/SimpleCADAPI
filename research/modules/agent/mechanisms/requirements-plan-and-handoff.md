# 机制：需求、计划、状态管理与跨会话接续

## 要解决什么问题

参数化建模是长任务：需求要澄清、计划要分阶段、每个阶段要先写验证再建模、失败要回到"拥有该失败的人/工件"而不是打补丁。而且课程/协作场景中常换会话、换 Agent、换宿主。需要一套**不依赖宿主对话记忆**的状态载体，让任何一个新会话接手时都能重建"需求 → 计划 → 已验证的模型 → 尚待验收"的完整链路。

## 角色模型：Role 1–5

单件建模把工作拆成 5 个角色（[`single-part-modeling.md`](../../../SimpleCADAPI/docs/skill/references/workflows/single-part-modeling.md#L95-L103)）：

| 角色 | 读 | 产出 | 出口 gate |
| --- | --- | --- | --- |
| 1 Requirement Confirmer | requirement-refinement + requirement-and-cad-brief | `REQUIREMENTS.md` | ⛔ 用户同意 |
| 2 Master Planner | REQUIREMENTS + mechanical-modeling + datums | `BUILD_PLAN.md` + 基础 TODO | 计划呈现 |
| 3 Verifier Planner | REQUIREMENTS + BUILD_PLAN + geometric-validation + 精确 API | 阶段验证契约 + 可执行验证脚本 + TODO 项 | 验证工件先于建模 |
| 4 Detail Modeling Builder | 阶段验证契约 + part-modeling + feature-ordering + 精确 API | 阶段模型 + 假设 + 渲染证据 | 模型跑通 + 验证过 |
| 5 Exporter | REQUIREMENTS 导出行 + export-and-translation | `.scadpkg` + 导出 + 可读性检查 | 工件干净重开 |

角色切换要输出固定头 `## [Role Switch: <Role Name>]`（L105-114），且"只在该角色范围内行动"。Role 3/4 逐阶段交替：`S1: Role3 定验证 → Role4 建模 → Role3 跑/审验证 → S2: …`。

## 核心工件（状态都落在文件）

- **`REQUIREMENTS.md`**：模板见 [`requirements-template.md`](../../../SimpleCADAPI/docs/skill/references/workflows/single-part-modeling/requirements-template.md)。第一行是 `Mode:`；含功能目标、分区几何描述、单位/坐标约定、命名参数（`Var`）、紧固/载荷、导出目标、验证意图、**Ask-or-Record 账本**（交互）/ **Assumption 账本**（无人值守，`item/value/evidence/how to change it/the check that would show it wrong`）。
- **`BUILD_PLAN.md`**：Role 2 写阶段划分 S1..Sn（每阶段"输出边界"与"尚未包含"），Role 3 追加 `Verifier contract: <输出> / Criteria: <…> / Script: <路径>` 与 Hypothesis 结果，Role 4 追加建模假设。u_link 示例的 BUILD_PLAN 一路记录到 S14，是**构建日志**而非一次性计划。
- **TODO 状态机**：Role 2 初始化 `Requirements/Plan/Build & Verify/Export` 四阶段，每阶段建 `plan verifier`/`model`/`run verifier` 稳定项。失败不推进阶段，而是追加 `repair:` 项并重开拥有该失败的工件（[`role-2-plan.md`](../../../SimpleCADAPI/docs/skill/references/workflows/single-part-modeling/role-2-plan.md#L34-L131) 为每个宿主写了 TODO 工具映射：`todo`/`todowrite`/`TodoWrite`/`update_plan`/`BUILD_PLAN.md` 检查清单）。
- **`session_transcript.md`**：宿主侧导出的完整会话记录（u_link 示例 568 条消息）。它证明"同一会话内有交接"，但它是**事后记录**，不是新会话的可编程入口。

## 验证契约与失败修复循环

- **Verifier-before-model**（站立纪律）：每个阶段先定义并演练验证契约，再碰真实 part 源码；模型被接受不是因为"能构建"，而是因为"准备好的检查通过"。
- **P1 门绑工件**：gate 只认命名工件（打印的 QL 事实、目标测量、命名渲染视图、填全的 brief 字段），"感觉成功"不是结果。
- **P5 修 owner**：失败回退到拥有它的工件（参数、brief 字段、上游选区），不补下游症状；**P6 失败的检查只能改设计或公开重定义，绝不削弱**。
- [`failure-and-repair.md`](../../../SimpleCADAPI/docs/skill/references/discipline/failure-and-repair.md) 给失败分类（布尔/多体 union/圆角/loft/比例错/缺特征/选区脆弱/草图求解/装配求解/重建对比/导出）和停止规则：同一原因连败两次就改设计或公开重定义，枚举猜参不是修复。

## 跨会话接续的机制与边界

接续**完全靠文件**：新会话要从 `REQUIREMENTS.md` + `BUILD_PLAN.md` + notebook 源码 + `verify/` 重新扎根（core-rules P3："中断后从拥有工件重新扎根，而不是从对话记忆"）。这是 SK-01 的核心张力点：

- **接续信息是有的**：REQUIREMENTS 记录了用户定向的历史修正（u_link 的 S8/S9/S10/S11 每次"弃 X → 换 Y"都写清了撤销与新增参数）；BUILD_PLAN 记录了验证契约、假设结果、失败修复（如"tag 经 fillet lineage 断裂 n=0 → 模型修复：倒角后重打标"）。
- **但接续是"阅读负担"而非"程序化保证"**：账本是纯 Markdown 表，没有机器可读的"约束/验收"结构；新会话必须**主动**找到并读全这些文件，且要理解跨阶段的修订（如 S6 守卫从 `fr<thickness/2` 收紧到 `fr<thickness/4`，原因埋在 BUILD_PLAN 正文里）。Skill 没有一处说"新会话接手时必须读哪些文件"（首读批只覆盖 workflow 的通用页，不覆盖**上一个任务遗留的具体工件**）。

## 案例佐证

u_link_motor_mount 是官方示例里最完整的"需求→多阶段→交付"轨迹，详见 [cases/u-link-motor-mount.md](../cases/u-link-motor-mount.md)。
