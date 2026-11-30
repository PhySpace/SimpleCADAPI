# 模块 A 调研发现（问题线索）

按证据强度分为「对既有候选的深化」与「新线索」。第一轮为**静态确认**（源码/文档/测试阅读）；第二轮做了**低成本实测**（read-budget、catalog↔签名页覆盖率），并据此建立候选问题清单 [problems/](problems/README.md)。证据层级沿用 [opportunities/README.md](../../opportunities/README.md) 的术语（已确认缺陷 / 功能缺口 / 设计限制 / 潜在问题）。

> **第二轮新增已确认缺陷（SK-02）**：`std.fastener` 的 `make_bolt_rsolid`/`make_nut_rsolid` 与 `std.chain` 的 `make_roller_chain_sprocket_rsolid` 在 `catalog`/`sca ops` 里注册（共 200 op），但整套 Skill 签名页里**没有页面**，`domains/standard-parts.md` 与 stdlib README 也只字未提。与 R13/R10 冲突。详见 [problems/SK-02-standard-parts-doc-gap.md](problems/SK-02-standard-parts-doc-gap.md)。

## 对既有候选的深化

### AC-01（实例绑定与共享快照口径不一致）— 证据更完整，仍属设计限制

- **已确认的静态事实**：
  1. `sca cell`/`sca feature`/`sca sketch`/`sca new` 走 [`_find_editor`](../../SimpleCADAPI/src/simplecadapi/editor/cli.py#L557-L624) + [`_pinned`](../../SimpleCADAPI/src/simplecadapi/editor/cli.py#L512-L529)，支持 `--editor/--instance` 固定实例。
  2. `sca snapshot` 的 [`_snapshot`](../../SimpleCADAPI/src/simplecadapi/editor/cli.py#L397-L406) 与 `sca viewport` 的 [`_viewport`](../../SimpleCADAPI/src/simplecadapi/editor/cli.py#L415-L443) **直接读共享磁盘**，**不注册 pin 参数**。
  3. 快照由 [`write_snapshot`](../../SimpleCADAPI/src/simplecadapi/editor/server.py#L1750-L1758) / [`save_viewport`](../../SimpleCADAPI/src/simplecadapi/editor/server.py#L1760-L1767) 写到 workspace 级共享路径，多实例 last-write-wins。
- **本轮新增的关键细节**：服务端**已经**存在实例化的读接口——`GET /api/snapshot`（[server.py:2345-2347](../../SimpleCADAPI/src/simplecadapi/editor/server.py#L2345-L2347)）返回内存态 `state.snapshot()`，`GET /api/health`（[server.py:1994-2003](../../SimpleCADAPI/src/simplecadapi/editor/server.py#L1994-L2003)）返回 `instance/workspace/notebook/kernel`。也就是说，"能区分实例的读能力"在 HTTP 层是现成的，只是 **CLI 的 `sca snapshot` 没有暴露它**。这使问题从"工程无法区分实例"收窄为"CLI 读路径缺 pin，且未复用现成 HTTP 接口"。
- **性质判断**：仍是设计限制（写路径感知、读路径不感知），不是已确认误改。文档 [`editor-collaboration.md:72-73`](../../SimpleCADAPI/docs/skill/references/domains/editor-collaboration.md#L72-L73) 已写明"`sca snapshot`/`viewport` 按 workspace 读，不按 editor，last-write-wins"——即作者知情。是否需要改，取决于双实例协作是否真实发生。

### SK-01（跨会话/路线接续约束）— 深化为"文件接续 + 阅读负担"，仍属潜在问题

- **已确认**：状态载体全部是文件（REQUIREMENTS / BUILD_PLAN / notebook / verify / session_transcript），且信息足够丰富（见 [case](../cases/u-link-motor-mount.md)）。
- **本轮新增观察**：
  1. 首读批（`Read now`）覆盖的是 workflow 的**通用**页，**不覆盖上一任务遗留的具体工件**。`SKILL.md` 路由表没有任何一行指引 Agent"接手旧模型时先读 `REQUIREMENTS.md`/`BUILD_PLAN.md`"；这条纪律只以 process rule 的形式存在（core-rules P3："中断后从拥有工件重新扎根"）。
  2. 账本是**纯 Markdown 表**，不是机器可读结构。跨阶段修订（如 S6 守卫收紧、S8/S9/S10 弃案）的信息埋在正文里，必须整篇读才能重建约束链；无法按"某条约束的当前有效值"程序化查询。
  3. 无人值守模式下"新会话只收到一句交付请求"时，是否复查保留项、是否重读旧假设，完全依赖 Agent 主动性和宿主是否把这些文件带入上下文——**没有工具强制**。
- **性质判断**：潜在问题。要复现需固定宿主/模型/Skill 版本做"续做 vs 新会话接手"对照（opportunities/skill-loading.md 已给最小验证法）。

## 新线索（本轮首次记录）

### F-A1：`sca run` 的反馈面不承载验证结果

`sca run` 报告（[`runtime/cli.py:125-152`](../../SimpleCADAPI/src/simplecadapi/runtime/cli.py#L125-L152)）只给 cell 状态（ran/cached/skipped）、`definition_id/content_hash`、`--out` 包路径。**验证是独立的**：Role 3/4 要自己写 `verify/*.py` 并单独跑，`sca run` 不触发也不汇总验证结果。因此"验证契约"是文档纪律，没有工具层强制或聚合。对 Agent 而言，跑完 `sca run` 得到 `content_hash` 不等于"验收通过"，这条信息需要 Agent 自己记得（R/P 规则靠自觉）。

### F-A2：渐进加载的"实际读量"无观测

构建期 lint 保证首读批 ≤1200 行（静态上限），但 Agent 实际读了什么、是否漏读、是否重复读，SDK 不观测。`skill-design.md:133-136` 提到的 Langfuse 观测是上游维护方手段，不随 SDK 交付。若想证明"渐进加载有效"或"某些会话重复读取"，需要外部观测，SDK 本身无数据。

### F-A3：角色隔离与串行阶段是纯纪律

`## [Role Switch: ...]` 头、"串行阶段不捆包"、"Verifier-before-model"都由 Agent 自觉执行，没有任何工具校验角色边界或阶段顺序。无人值守下若 Agent 越界（例如先建模后补验证）没有任何兜底。这与 P1/P6"门绑工件"不同——门绑的是**产物**，但"先验证后建模"的顺序本身无产物可绑，只能靠流程纪律。

### F-A4：`Mode:` 判定一次性、可能过期

`Mode` 在开始时定一次写进 brief 第一行（[`operating-modes.md`](../../SimpleCADAPI/docs/skill/references/discipline/operating-modes.md#L15-L25)），之后不再重估。若运行中途编辑器打开（interactive 信号出现）或宿主提问工具失效（unattended 信号出现），已定的 Mode 不会更新。多数场景影响小，但属于状态判定的一次性假设。

### F-A5：`sca skill` 与 `sca addon` 命名易混（文档边界，非缺陷）

`sca skill install` 装的是给编码 Agent 读的 `simplecadapi` skill；`sca addon` 装的是 `.scadpkg` 技能/工具；`skills-lock.json` 锁的是第三方 `marimo-pair` skill。三者都叫 "skill" 但对象不同，边界只在 README/文档里口头区分，新使用者易混淆。**不是缺陷，不立项**，仅供理解。

## 明确不立项的方向

- 渐进 Skill、稳定引用、增量预览、LOD/BVH 等已具备的能力，不当作新功能（沿用 opportunities/README.md 的结论）。
- F-A4/F-A5 影响面小或属文档层，本轮不列为候选优化。
- 其余属模块 B/C/D 范畴的（运行时缓存、几何内核、前端）不在此展开。
