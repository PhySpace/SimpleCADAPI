# SK-01：跨会话 / 路线不一定接续已确认约束

（承接 [opportunities/skill-loading.md](../../../opportunities/skill-loading.md)，编号不变，本轮补充"接续协议缺失"这一根因。）

## 现有实现与源码依据

- 单零件工作流靠文件交接：`REQUIREMENTS.md`（需求 + Ask-or-Record / Assumption 账本）、`BUILD_PLAN.md`（阶段 + Verifier contract + Hypothesis 结果）、notebook 源码、`verify/` 脚本、`session_transcript.md`（宿主侧会话记录）。见 [`requirements-plan-and-handoff.md`](../mechanisms/requirements-plan-and-handoff.md)。
- 首读批（`Read now`）只覆盖 workflow 的**通用**页，不覆盖上一任务遗留的具体工件；`SKILL.md` 路由表没有任何一行指引 Agent"接手旧模型时先读 `REQUIREMENTS.md`/`BUILD_PLAN.md`"。这条纪律只以 process rule 形式存在：core-rules **P3** "After an interruption, re-ground from the owning artifact (source file, brief), not from conversation memory"（[`core-rules.md:68-69`](../../../SimpleCADAPI/docs/skill/references/discipline/core-rules.md#L68-L69)）。
- 账本是**纯 Markdown 表**，不是机器可读结构；跨阶段修订（u_link 的 S6 守卫收紧、S8/S9/S10 弃案）的信息埋在正文里，必须整篇读才能重建约束链。

## 实际问题 / 潜在限制

新会话接手旧模型时，需要重新获取：当前需求（含历史修订）、有效参数与守卫链、已验收的阶段、待跑的 check、命名面/接口标签、导出目标。这些信息**都写在文件里**，但没有：

1. **接续协议**——没有一个明确的"接手清单"告诉新会话该读哪些文件、按什么顺序、哪些字段是当前有效值。
2. **机器可读的状态摘要**——无法程序化查询"某条约束的当前有效值"或"哪些 check 已过"，只能人工通读整篇 Markdown。
3. **约束修订的可发现性**——旧值被新值覆盖（如 S6 `fr<thickness/2`→`fr<thickness/4`），新会话若只读到早期段落会误用旧约束。

无人值守模式下，"新会话只收到一句'把上次模型给我交付'"时，是否复查保留项、是否重读旧假设，完全依赖 Agent 主动性与宿主是否把这些文件带入上下文。

## 具体使用场景

- 新会话接手旧模型并导出（SK-01 原文场景）。
- 多轮修改跨了宿主（如从 Codex 换到 Claude Code）或跨了路线（从 single-part 换到 export-and-translation）。

## 当前验证状态：潜在问题（静态确认，未运行时复现）

- 已确认：接续信息在文件中、信息足够丰富（u_link 示例 14 阶段的修订史完整），但接续协议/机器可读状态缺失。
- 未做：跨会话对照，未观察实际丢失、重复读取或 token 开销。

## 可复现实验方案（本轮未运行，需固定 LLM 宿主与上下文）

按 [opportunities/skill-loading.md](../../../opportunities/skill-loading.md) 的最小验证：固定宿主/模型/Skill 版本/工件/请求，对比"原会话续做" vs "新会话接手"（只给一句交付请求）；用一张预先冻结的事实表记录保留的约束比例、误用的旧值、重复读取行数、遗漏页数。目录结构验证与执行表现分开测。若缺少 API/Token/宿主日志，先记录方案、不编造数据。

## 初步改善思路

- **轻量**：在 `SKILL.md` 路由表或 `single-part-modeling.md` 里加一条"接手已有模型"的路线/规则，明确列出入场必读文件与顺序。
- **中量**：给 `REQUIREMENTS.md`/`BUILD_PLAN.md` 增加一个机器可读的头部块（如 YAML frontmatter）记录当前有效参数、守卫、已验收阶段、待跑 check，作为新会话的可编程入口。
- 本轮不建议引入 RAG 或改写既有渐进加载（沿用 opportunities/skill-loading.md 边界）。

## 难度 / 依赖 / 研究价值

- **实现难度**：中（协议是文档改动，机器可读摘要需定义格式并可能加生成/校验）。
- **依赖关系**：依赖宿主把文件带入上下文的能力（超出 SDK 控制，需先分清问题来自宿主裁剪、工件不可发现还是 Skill 路线切换）。
- **研究价值**：**高（正确性与约束追溯）**，且直接呼应图形学课程的"长任务工程化"。建议先做对照实验确定根因，再决定改协议还是改工件格式。
