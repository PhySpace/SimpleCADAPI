# 机制：任务识别、工作流路由与渐进式知识加载

## 要解决什么问题

一个编码 Agent 面对"建一个法兰盘"和"从 STEP 重建可编辑模型"是两条完全不同的工作流，需要的页面集合不同；如果每次都全读 400+ 页，既慢又贵。需要：让 Agent 用最少轮次、最少行数，读到当前任务**恰好需要**的那批知识，并且在无人值守时也能自主决策。

## 路由：`SKILL.md` 的任务→路线表

[`SKILL.md`](../../../SimpleCADAPI/docs/skill/SKILL.md) 是入口。Agent 的启动序列（L16-25）：

1. **定模式**：读 `operating-modes.md`，判定 interactive（有人可答 / 编辑器开着）还是 unattended（无人 / 禁止提问 / 无提问工具），写 `Mode: ...` 为 brief 第一行。
2. **选路线**：从路线表（L52-60）匹配。7 条主路线（单件建模 / 装配产品 / STEP 重建 / 扫描重建 / PDF 图纸重建 / GB 工程图 / 导出翻译），另有 3 条"无生命周期"路线（STEP 只读查询、编辑器协作、addon 开发）。
3. **一次并行读整批**：读该行的 `Read now` 集合 + 两个 always-read 页（`core-rules.md`、`operating-modes.md`）。
4. **API 首用前读其签名页**（`docs/api|stdlib|core/<name>.md`），且与同一步其它页面同批读；"页面里没有的方法不存在"（R13）。

并行读取指令按 target 用 `<!-- skill:if -->` 编译出不同措辞（L31-46）：claudecode/zcode 用"一个 message 发所有 Read"，opencode 用"一个 response 发所有 read"，codex 用 `tail -n +1 a.md b.md ...` 单命令打印整批，omp/dsh/kimicode 用通用措辞。

## 渐进加载的契约：`Read now` / `Read when` / 预算

每个 workflow 页有三个固定小节（lint 强制）：

- `## Read now (one parallel batch)`：首读批除 always-read 页之外还要读的文件，**含 workflow 自己的 role-1 页**。
- `## Read when`：触发条件→文件表，"不按需预读任何东西"。
- `## Unattended mode`：每个会向人提问/等待的 gate 的无人值守替代（一 gate 一行）。

路由表的 `Read now` 列与 workflow 页的 `Read now` 集合必须一致（lint 第 6 条：否则报 `differs from its Read now set`）。这样 Agent 可以**不先打开 workflow 页**、直接照路由表发批。

首读预算：`SKILL.md + core-rules.md + operating-modes.md + workflow 页 + 其 Read now` 编译后总行数 ≤ **1200**（每 route × 每 target 分别检查，见 [`lint.py:188-200`](../../../SimpleCADAPI/src/simplecadapi/skill/lint.py#L188-L200)）。`MAX_PAGE_LINES=300`、`MAX_ROUTER_LINES=130`、`READ_BUDGET_LINES=1200` 是硬常量（L15-18）。

## 双模式：interactive / unattended

[`operating-modes.md`](../../../SimpleCADAPI/docs/skill/references/discipline/operating-modes.md) 定义：模式只改变"谁决策"，**不改变"检查什么"**。unattended 下所有提问/等待被替换为"记录假设 + 自评审 + 报告"，报告（`report.md`）取代对话，罗列假设、重建/遗漏/不确定、跑了与没跑的检查、复现命令。模式在开始时定一次并写进 brief 第一行。

## API 知识的两个获取通道（同一签名源）

1. **Skill 签名页**：`references/docs/api/<op>.md` 等，由 `tools/auto_docs_gen.py` 从源码 docstring 生成，页面禁止手改。
2. **`sca ops [NAME] [--json]`**：[`catalog.py`](../../../SimpleCADAPI/src/simplecadapi/catalog.py) 从 pybind 写进原生 docstring 的签名解析出每个操作的参数与语义（`length`/`angle`/`point3`/`enum`/`query`…），与编辑器表单、API 页共用同一来源（catalog.py 文件头注释："a GUI, an agent or the API pages get the same answer"）。

这保证 Agent 至少有三条等价途径查同一个操作：读签名页、跑 `sca ops`、看编辑器表单。

## 关键调用链（以"建单件"为例）

```
Agent 读 SKILL.md 路由表
  → 定 Mode（读 operating-modes.md）
  → 选 single-part-modeling 路线
  → 并行读：workflow 页 + role-1-requirements.md + requirements-template.md
             + domains/requirement-refinement.md + discipline/requirement-and-cad-brief.md
             + core-rules.md + operating-modes.md（always）
  → Role 1 写 REQUIREMENTS.md（含 Ask-or-Record / 假设账本）
  → Role 2 读 requirement 相关页 → 写 BUILD_PLAN.md + TODO
  → Role 3/4 逐阶段：读对应 role 页 + discipline/geometric-validation.md + 精确 API 页
  → Role 5 读 export 页 → sca run --out + sca export
```

## 一个值得注意的事实

渐进加载的**上限**由构建期 lint 保证（页面行数、首读批行数），但"Agent 实际读没读、读了多少、读没读对"SDK **不观测**。`skill-design.md:133-136` 提到用 Langfuse 看"首次写代码前读的行数"——那是上游维护方的手段，不随 SDK 交付。因此"渐进加载"是一项**设计约束 + 文档纪律**，其实际效果依赖宿主 Agent 遵守路由表，而非任何运行时强制。
