# 模块 A 候选问题清单（第二轮）

按主题组织的候选问题索引，供小组任务分配参考。证据层级沿用 [opportunities/README.md](../../../opportunities/README.md)：**已确认缺陷**（具体版本+触发条件下观察到错误）/ **功能缺口**（指定路径未提供所需能力）/ **设计限制**（已知取舍或接口边界）/ **潜在问题**（有源码线索未复现后果）。

| 编号 | 主题 | 候选问题 | 证据状态 | 价值 | 文档 |
| --- | --- | --- | --- | --- | --- |
| **SK-02** | Skill 知识完整性 | [标准件 API 签名页缺口：fastener/chain 无页](SK-02-standard-parts-doc-gap.md) | 已确认缺陷（本轮实测） | 高 | ⭐ 首选 |
| **AC-01** | 编辑器协作 | [实例绑定与共享快照口径不一致](AC-01-instance-binding-vs-snapshot.md) | 设计限制（静态确认） | 中 | 已有，本轮补充 HTTP 细节 |
| **SK-01** | 任务接续 | [跨会话/路线不一定接续已确认约束](SK-01-cross-session-handoff.md) | 潜在问题 | 高（正确性） | 已有，本轮补充接续协议缺口 |
| **AC-02** | 执行与验证 | [`sca run` 成功 ≠ 验收通过，验证不可追踪](AC-02-run-vs-acceptance.md) | 功能缺口（静态确认） | 中高 | 新增 |
| **AC-03** | 执行与验证 | [阶段/角色隔离无工具校验](AC-03-stage-role-isolation.md) | 潜在问题 | 中低 | 新增 |
| **SK-03** | Skill 加载 | [渐进加载实际读量无观测](SK-03-reading-observability.md) | 设计限制（研究缺口） | 低 | 新增 |

## 排序依据

1. **SK-02 最强**：本轮用已装 SDK 实测——`catalog`/`sca ops` 注册了 200 个操作，其中 `make_bolt_rsolid`、`make_nut_rsolid`、`make_roller_chain_sprocket_rsolid` 三个标准件工厂（`std.fastener`/`std.chain`）在整套 Skill 签名页里**没有页面**。这直接与 Skill 自己的 R13（"页上没有的方法不存在"）和 R10（"标准件优先"）冲突。根因是 `auto_docs_gen.py` 的 stdlib 源清单只含 `std/bearing.py` + `std/gear.py`。修复成本低、无跨模块依赖、证据硬。
2. **SK-01 / AC-02** 涉及正确性与交付可靠性，价值高，但需实验复现（跨会话对照 / 验证失败案例），本轮保持"潜在/缺口"层级。
3. **AC-01** 是设计限制且作者在文档中已知情，是否立项取决于双编辑器协作是否真实发生。
4. **AC-03 / SK-03** 价值较低或偏研究，列为候选但非优先。

## 与既有公共文档的关系

- 直接承接 [opportunities/README.md](../../../opportunities/README.md) 的 AC-01 / SK-01，编号不变。
- 新增 SK-02/03、AC-02/03 为本模块专属稳定编号（SK=Skill 知识/加载，AC=Agent 上下文/编辑器/执行）。
- 本目录只维护本模块的问题，不覆盖其它会话的模块问题（MV/RT/IR/ED）。

## 本轮实际执行过的验证（非编造）

- `tools/skillbuild.py --read-budget`：7 条路线 × 7 目标的首读批实测 530–893 行，均低于 1200 预算（详见 [research-log](../research-log.md)）。
- `catalog.operations()` 计数 200 与 `docs/skill/references/docs/{api,stdlib,core}` 页面做集合差 → 3 个 op 无页（SK-02）。
- `sca ops --json` 确认 200 op 含这 3 个（目录层存在、Skill 页缺失）。
- `import simplecadapi.std.fastener/chain` 确认 3 个函数真实可导入。

未运行：双编辑器实例对照（AC-01）、跨会话 LLM 对照（SK-01）、验证失败案例（AC-02）。这些均记录了**可复现实验方案**，未编造数据。
