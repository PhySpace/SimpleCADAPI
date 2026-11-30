# Skill 加载与会话交接

## SK-01：切换会话或路线时，已有约束和验收证据是否被接续

- **模块与现有实现**：Skill 已有七条任务路线、`Read now` 首批、`Read when` 触发条件、API 首用按需读取、interactive/unattended，以及构建期的链接、读集合和首批 1,200 行预算检查。不能把“分步加载 Skill”本身当作新功能；源码也未显示需要将所有 400 多个 API 页面读入上下文。[路由](../../SimpleCADAPI/docs/skill/SKILL.md#L14-L25)、[设计契约](../../SimpleCADAPI/docs/skill-design.md#L30-L69)、[lint 检查](../../SimpleCADAPI/src/simplecadapi/skill/lint.py#L144-L212)。
- **背景与潜在局限**：单零件工作流通过 `REQUIREMENTS.md`、`BUILD_PLAN.md`、分阶段验证脚本交接。独立导出路线的首批聚焦包、格式和交付检查，不要求每次读上游 brief/plan，这符合低阅读量目标。构建检查只约束页面结构和首批预算，并不观测 Agent 真实读取路径，也不能保证新会话能找回旧的用户澄清、已排除的方案或未完成的验收。
- **具体场景与证据**：AP242 支架第二轮追加 FCStd 与几何等价证据，原 brief 记录了新增格式、体积阈值与必须保留的接口标签，历史 transcript 显示同一次会话内确有交接；它没有证明陌生会话仅收到“把上次模型给我交付”也会复查保留项。参见[阶段交接](../../SimpleCADAPI/docs/skill/references/workflows/single-part-modeling.md#L95-L129)、[导出路线的读表](../../SimpleCADAPI/docs/skill/references/workflows/export-and-translation.md#L126-L154)、[支架交付要求](../../SimpleCADAPI/examples/ap242_gmsh_volume_mesh/REQUIREMENTS.md#L32-L46)、[历史记录](../../SimpleCADAPI/examples/ap242_gmsh_volume_mesh/session_transcript.md#L672-L685)。
- **状态与最小验证**：**潜在问题**，仅有任务工件和读表证据，未观察跨会话失误、重复读取或真实 token 开销。固定宿主、模型、Skill 版本、工件和请求，对比原会话续做与新会话接手；按一张预先冻结的事实表记录保留的约束比例、误用的旧值、重复读取行数、遗漏页数。目录结构验证和执行表现要分开测。
- **影响、研究价值与边界**：涉及正确性、约束追溯和 Agent 读取效率。若能复现，应区分问题来自宿主上下文裁剪、工作区工件不可发现，还是 Skill 路线切换；本轮不建议引入 RAG 或改写既有渐进加载。
