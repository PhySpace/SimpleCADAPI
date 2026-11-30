# 模块 A 架构：Agent 系统与 Skill

## 一句话定位

SimpleCADAPI 的"Agent 系统"不是一段会自己推理的代码，而是一套**面向外部编码 Agent 的知识交付与协作协议**：一个可编译的 Skill（告诉 Agent 怎么组织工作），一组 CLI/HTTP 命令（让 Agent 能运行、读写、验证模型），以及一套落在文件系统上的状态工件（让 Agent 跨会话接续）。真正的推理、工具调用、上下文管理都在宿主管辖范围内，SDK 只提供"地图"和"入口"。

## 三个子块与它们的边界

```mermaid
flowchart TB
  subgraph SK["Skill 知识层（静态交付）"]
    SRC["docs/skill 源树<br/>SKILL.md 路由 + workflows/domains/discipline/docs"]
    CMP["skill/compiler.py<br/>条件编译 7 个 harness target"]
    LNT["skill/lint.py<br/>结构契约 + 首读预算（构建期）"]
    CLI["sca skill install --target"]
  end
  subgraph COL["协作层（Agent ↔ 编辑器 / 运行时）"]
    CELL["sca cell ls/get/put/insert/rm/run/open<br/>经运行中编辑器读写 cell"]
    SNAP["sca snapshot / viewport<br/>读选区、参数、cell 状态、视图"]
    RUN["sca run / ls / params<br/>无界面运行 + 覆盖参数 + 捕获包"]
    OPS["sca ops / catalog<br/>API 签名与参数语义"]
  end
  subgraph STATE["状态层（文件工件）"]
    REQ["REQUIREMENTS.md（需求 + 假设账本）"]
    PLAN["BUILD_PLAN.md（阶段 + Verifier contract + Hypothesis）"]
    NB["notebook 源码（marimo .py）"]
    VER["verify/*.py（可执行验收）"]
    TR["session_transcript.md（宿主侧会话记录）"]
  end
  SRC --> CMP --> CLI
  SRC --> LNT
  AGENT["外部编码 Agent（宿主，非 SDK）"] -- 读取编译后 Skill --> SK
  AGENT -- 调用 --> COL
  AGENT -- 读写 --> STATE
```

## 责任边界（谁做什么）

| 关注点 | 由谁承担 | 证据 |
| --- | --- | --- |
| 把需求翻译成建模代码、调用 SDK、解释错误 | 外部 Agent（宿主），**不在 SDK 内** | [`docs/skill/SKILL.md`](../../../SimpleCADAPI/docs/skill/SKILL.md) 是"给宿主读的路由"，不替它推理 |
| 告诉 Agent 按什么流程组织工作（角色、阶段、验收） | Skill 的 workflow/discipline 页面 | [`single-part-modeling.md`](../../../SimpleCADAPI/docs/skill/references/workflows/single-part-modeling.md) |
| 每次读多少、何时读 | Agent 依路由表自取；SDK 用 lint 保证**结构上**每个首读批 ≤1200 行 | [`lint.py:15-31`](../../../SimpleCADAPI/src/simplecadapi/skill/lint.py#L15-L31) |
| 上下文压缩、记忆、多轮对话 | **宿主**（Langfuse 观测属上游维护方），SDK 不碰 | [`skill-design.md:133-136`](../../../SimpleCADAPI/docs/skill-design.md#L133-L136) |
| 真正执行几何 | Python SDK + 原生引擎（模块 B/C 范畴） | 见[模块关系](../../architecture/module-relationships.md) |
| 需求/计划/验收的持久化 | 文件工件（本模块状态层） | [`requirements-template.md`](../../../SimpleCADAPI/docs/skill/references/workflows/single-part-modeling/requirements-template.md)、[`role-2-plan.md`](../../../SimpleCADAPI/docs/skill/references/workflows/single-part-modeling/role-2-plan.md) |

## 关键机制总览（详见 mechanisms/）

1. **Skill 编译与安装**（[mechanisms/skill-build-and-load.md](mechanisms/skill-build-and-load.md)）：目录组织、`skillproj.toml`、条件编译、安装目的地解析、`sca skill` 命令组。
2. **工作流路由与渐进加载**（[mechanisms/workflow-routing.md](mechanisms/workflow-routing.md)）：`SKILL.md` 路由表、`Read now`/`Read when`/`Unattended mode`、首读预算、interactive/unattended 双模式、`sca ops` API 发现。
3. **需求/计划/状态与跨会话接续**（[mechanisms/requirements-plan-and-handoff.md](mechanisms/requirements-plan-and-handoff.md)）：Role 1–5 角色模型、`REQUIREMENTS.md`/`BUILD_PLAN.md`、TODO 状态机、验证契约、失败修复循环、跨会话交接的工件依据。
4. **Agent ↔ 编辑器协作**（[mechanisms/editor-collaboration.md](mechanisms/editor-collaboration.md)）：`sca cell` 实例发现与 pin、`sca snapshot`/`viewport` 的磁盘读取、HTTP API、选区写回、`partial` 失败状态。

## 与其它模块的关系

- **运行时（`sca run`）**：Agent 交付建模后用它无界面运行、覆盖参数、捕获 `.scadpkg`；报告给出 cell 状态与 `content_hash`。运行细节（cell 缓存、投影）属模块 B/Runtime。
- **编辑器**：`sca edit` 起的本地服务是 `sca cell`/`snapshot` 的后端；Agent 通过 CLI 走 HTTP/WebSocket 与它协作。前端拾取→选区 cell 的写回属模块 D/Editor。
- **几何/SDK**：Skill 的 `docs/api|stdlib|core` 页面由 `tools/auto_docs_gen.py` 从源码签名生成，与 `sca ops`（`catalog.py`）读同一签名源，保证"文档 = 签名 = 编辑器表单"三处一致。
- **Addon**：`sca addon` 是 `.scadpkg` 技能/工具的安装系统，与本模块的 `sca skill`（安装 Agent Skill）共用 `addon/home.py::resolve_paths` 的路径解析链，但对象不同。
