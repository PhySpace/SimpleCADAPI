# 模块 A：Agent 系统与 Skill — 研究索引

**负责模块**：Agent 系统与 Skill（`sca skill` 知识树 + Agent↔编辑器/运行时协作协议 + 状态工件）。
**源码基线**：`master` / `389d430667679d5fda3188956b023542aa4237f2`。
**进度**：第二轮完成——已建立候选问题清单（[problems/](problems/README.md)），本轮做了 read-budget、catalog↔签名页覆盖率等低成本实测；尚未选定优化方向，未实施任何改动。

## 一句话结论

SimpleCADAPI 的"Agent 系统"是**面向外部编码 Agent 的知识交付 + 协作协议**，不含自推理代码：一个可编译到 7 种宿主的 Skill（渐进加载靠构建期 lint 保证上限），一组 `sca` CLI/HTTP 命令（运行/读写/验证），一套落在文件里的状态工件（跨会话接续的唯一载体）。Agent 的推理、上下文、记忆都由宿主管，SDK 只给"地图"和"入口"。

## 文档地图

| 文档 | 内容 |
| --- | --- |
| [architecture.md](architecture.md) | 模块三子块（知识层 / 协作层 / 状态层）与责任边界 |
| [mechanisms/skill-build-and-load.md](mechanisms/skill-build-and-load.md) | Skill 目录组织、条件编译、安装、目的地解析、"加载"实为宿主行为 |
| [mechanisms/workflow-routing.md](mechanisms/workflow-routing.md) | 路由表、Read now/Read when、首读预算、双模式、`sca ops` API 发现 |
| [mechanisms/requirements-plan-and-handoff.md](mechanisms/requirements-plan-and-handoff.md) | Role 1–5、REQUIREMENTS/BUILD_PLAN、验证契约、失败修复、跨会话接续 |
| [mechanisms/editor-collaboration.md](mechanisms/editor-collaboration.md) | `sca cell`/`snapshot`/`viewport`、实例发现与 pin、选区写回、partial 状态 |
| [cases/u-link-motor-mount.md](cases/u-link-motor-mount.md) | 官方最完整的 14 阶段跨会话交付轨迹 |
| [findings.md](findings.md) | 对 AC-01/SK-01 的深化 + 新线索 |
| [open-questions.md](open-questions.md) | 未厘清的问题与下一轮优先级 |
| [problems/](problems/README.md) | 候选问题清单（SK-02/03、AC-01/02/03），含证据与改善思路 |
| [research-log.md](research-log.md) | 源码基线、阅读范围、证据层级、两轮实测记录 |

## 与既有公共文档的关系

- 复用而不重复：[系统架构](../../architecture/system-architecture.md)、[模块关系](../../architecture/module-relationships.md)、[数据流](../../architecture/data-flow.md)、[法兰盘案例](../../cases/modeling-workflow.md)。
- 本模块直接承接的两个候选问题：[AC-01](../../opportunities/agent-context.md)（实例绑定 vs 共享快照）、[SK-01](../../opportunities/skill-loading.md)（跨会话约束接续）。

## 关键源码锚点（速查）

- Skill 编译/安装：`src/simplecadapi/skill/{compiler,lint,runtime,cli}.py`、`skillproj.toml`
- 路由与契约：`docs/skill/SKILL.md`、`docs/skill-design.md`
- 工作流/角色：`docs/skill/references/workflows/single-part-modeling*.md`、`discipline/{core-rules,operating-modes,failure-and-repair}.md`
- 编辑器协作：`src/simplecadapi/editor/cli.py`（`_snapshot`/`_viewport`/`_pinned`/`_find_editor`）、`editor/server.py`（`snapshot()`/`write_snapshot`/`/api/snapshot`/`/api/health`）
- 运行时反馈：`src/simplecadapi/runtime/cli.py`、`src/simplecadapi/catalog.py`（`sca ops`）

## 下一轮待定

由用户根据本模块调研结果决定是否进入下一轮（验证 AC-01/SK-01，或探索 findings 中的新线索），本模块不擅自推进。

## 最有价值的候选问题（供分配参考）

1. **SK-02**（标准件签名页缺口）——已确认缺陷、修复成本低、无争议，首选。
2. **SK-01**（跨会话接续）——正确性价值高，建议先做对照实验定根因。
3. **AC-02**（`sca run` 成功≠验收）——交付可靠性，与 SK-01 共享状态格式设计。
4. **AC-01**（实例快照）——设计限制，视双编辑器场景是否真实发生而定。
