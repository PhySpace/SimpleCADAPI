# 调研日志：模块 A — Agent 系统与 Skill

## 基线

- **源码基线**：Git `master`，commit `389d430667679d5fda3188956b023542aa4237f2`（`ci(release): accept a .postN tag`）。开始时 `git status --short --branch` 为 `## master...origin/master`，无文件变更。本轮未拉取、未切换分支、未修改源仓库。
- **工作区**：`E:/CAD`，仓库在 `E:/CAD/SimpleCADAPI/`，知识库在仓库外同级 `E:/CAD/research/`。本模块目录 `E:/CAD/research/modules/agent/` 为新增。
- **环境**：Windows 11；已装 `E:/CAD/.venv` 中的 `simplecadapi 2.3.0.post1`（`site-packages`），Python `3.13.9`、marimo `0.25.0`。安装版与 `pyproject.toml` 版本号一致，未验证原生二进制与本地 checkout 逐字节一致。
- **本轮方式**：纯源码/文档/测试/示例阅读，**未运行任何 smoke test**（区别于第一轮的法兰盘实跑与第三阶段的三个小验证）。所有结论基于静态证据，未做运行时复现。

## 阅读范围与证据来源

| 主题 | 阅读的文件（关键） |
| --- | --- |
| Skill 目录与编译 | `skillproj.toml`、`skills-lock.json`、`docs/skill/`（全树 515 文件，见 `references/README.md` 的分层索引）、`src/simplecadapi/skill/{compiler,lint,runtime,cli,__init__}.py` |
| Skill 契约 | `docs/skill-design.md`、`docs/skill/SKILL.md`（路由）、`docs/skill/references/README.md` |
| 工作流与角色 | `references/workflows/single-part-modeling.md` + 其 `role-1..4`、`requirements-template.md`、`verifier-contract-patterns.md`；`references/discipline/{core-rules,operating-modes,failure-and-repair,requirement-and-cad-brief}.md`；`references/domains/{requirement-refinement,editor-collaboration}.md` |
| Agent↔编辑器 | `src/simplecadapi/editor/cli.py`（884 行全读）、`src/simplecadapi/editor/server.py`（关键段 1640–1819、1994–2111、2335–2535） |
| Agent↔运行时 | `src/simplecadapi/runtime/cli.py`（`sca run/ls/params`）、`src/simplecadapi/cli.py`（`sca` 入口） |
| API 知识获取 | `src/simplecadapi/catalog.py`（`sca ops`）、`tools/auto_docs_gen.py`、`test/test_auto_docs_gen.py` |
| 状态与交接工件 | `examples/u_link_motor_mount/{REQUIREMENTS.md,BUILD_PLAN.md,session_transcript.md}`、`examples/ap242_gmsh_volume_mesh/{REQUIREMENTS.md,BUILD_PLAN.md}`、`examples/SDK_DEFECTS.md` |
| 测试覆盖 | `test/test_skill_lint.py`、`test/test_skill_cli.py`、`test/test_editor.py`、`test/test_editor_features.py` 等（列表见本目录 findings.md） |
| 上游缺陷清单 | `examples/SDK_DEFECTS.md`（58 条，官方迁移 example 时记录的缺陷，含"跨 session 工具构造踩坑"等 Agent 相关条目） |

## 已建立的证据要点（供各文档引用）

1. Skill 是**编译产物**：`docs/skill` 是一份源树，通过 `sca skill install --target <harness>` 用 `skill/compiler.py` 的 `<!-- skill:if -->` 条件编译成目标宿主的目录，无运行时"发现/加载"逻辑——宿主按自己的 skill 机制读取编译产物。安装目的地解析在 `addon/home.py::resolve_paths`（flag > env > config > 默认 `~/.agents/skills`）。
2. 渐进加载是**文档契约 + 构建期 lint**，不是运行时机制：`lint.py` 强制 `SKILL.md≤130`、手写页≤300、首读批 ≤1200 行（每 route × 每 target）、路由表与 workflow 的 `Read now` 集合一致、页面可达性。真正的"读多少"由宿主 Agent 依 `SKILL.md` 路由表自取，SDK 不观测。
3. 状态管理**全部落在文件**：`REQUIREMENTS.md`（需求 + 假设账本）、`BUILD_PLAN.md`（阶段计划 + Verifier contract + Hypothesis 结果）、notebook 源码、`verify/` 脚本、`session_transcript.md`（宿主侧会话记录）。没有机器可读的约束账本或验收账本。
4. Agent↔编辑器有**两套读取口径**：`sca cell`/`feature`/`sketch`/`new` 走 `_find_editor` 实例发现 + `--editor/--instance` 固定（写路径），`sca snapshot`/`viewport` 直接读共享磁盘 `.sca-editor/snapshot.json`/`viewport.png`（读路径），不支持 pin；但服务端其实已有实例化的 `GET /api/snapshot`、`GET /api/health`。

## 待办 / 未覆盖

- 未做任何运行时复现（AC-01 双实例、SK-01 跨会话对照均未实跑，保持"静态确认/潜在问题"证据层级）。
- 未读 `references/discipline/verifier-scripts.md`、`verifier-contract-patterns.md`、`role-1-ask-bindings.md`、`role-3-host-bindings.md`、`role-4-build.md`、`role-1-requirements.md` 全文（已从工作流大纲与 README 索引掌握其职责，细节留待下一轮）。
- 未读 `addon/` 全量（`sca addon` 是 `.scadpkg` 技能/工具的安装系统，与 `sca skill` 安装 Agent Skill 是两回事，仅读了 `addon/home.py` 的路径解析，作为 `sca skill` 安装目的地链的证据）。
- 未读 `runtime/runner.py`、`runtime/cache.py`、`runtime/projection.py` 全文（运行时细节属模块 B/Runtime 范畴，本轮只在 `sca run` 反馈面相关处引用）。

## 第二轮：候选问题探索（含低成本实测）

- **基线与环境**：同第一轮（`master` / `389d430…`，`simplecadapi 2.3.0.post1`，`sca 2.3.0.post1`）。本轮仍不改源仓库、不实施优化；新增 `research/modules/agent/problems/`。
- **实测 1 — read-budget**：`python tools/skillbuild.py --read-budget`（用 checkout 的 `tools/skillbuild.py`，`.venv` 的 python）。7 条路线 × 7 目标的**首读批**编译后行数：single-part 692–694、assembly 821–823、step-recon 809–811、scan-recon 706–708、drawing-recon 888–893、engineering-drawing 782–784、export-and-translation 530–532。全部 < 1200 预算，余量 307–670 行。→ 预算当前不是瓶颈；但预算只约束首读批，不约束 R13 要求的 API 页增量。
- **实测 2 — catalog↔签名页覆盖率**：`catalog.operations()` 计数 200；对 `docs/skill/references/docs/{api(418),stdlib(14),core(15)}/*.md` 的 stem 做集合差。结果 **3 个 op 无任何签名页**：`make_bolt_rsolid`、`make_nut_rsolid`、`make_roller_chain_sprocket_rsolid`（分属 `std.fastener`/`std.chain`）。根因：`tools/auto_docs_gen.py` 的 `DEFAULT_STDLIB_SOURCE_FILENAMES` 只含 `std/bearing.py`+`std/gear.py`。→ 记为 **SK-02**（已确认缺陷）。
- **实测 3 — 三函数真实存在 + CLI 列出**：`import simplecadapi.std.fastener/chain` 的 `dir()` 各导出对应函数；`sca ops --json` 列出 200 op 且含这 3 个。→ 目录层存在、Skill 页缺失，与 R13/R10 冲突。
- **静态核查（未运行时复现）**：`sca run` 报告结构（`runtime/cli.py:125-152`）不含验证结果，验证由 `verify/` 脚本独立承担（AC-02）；角色/阶段隔离纯纪律（AC-03）；`sca snapshot`/`viewport` 无实例 pin 但服务端已有 `/api/snapshot`、`/api/health`（AC-01 补充）。
- **未运行**（已记录可复现方案，未编造）：双编辑器实例对照（AC-01）、跨会话 LLM 对照（SK-01）、"建模成功但验证失败"案例（AC-02）、Agent 实际读行为观测（SK-03）。原因：需双活编辑器/固定 LLM 宿主/宿主日志，成本高或超出 SDK 可控范围。

## 第二轮产出

`research/modules/agent/problems/`：`README.md`（索引）+ `SK-02-standard-parts-doc-gap.md`、`AC-01-instance-binding-vs-snapshot.md`、`SK-01-cross-session-handoff.md`、`AC-02-run-vs-acceptance.md`、`AC-03-stage-role-isolation.md`、`SK-03-reading-observability.md`。同步更新模块 README、findings、open-questions。
