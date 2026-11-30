# AC-02：`sca run` 成功 ≠ 验收通过，验证结果不可追踪

（由第一轮 findings.md 的 F-A1 展开，本轮补源码依据。）

## 现有实现与源码依据

- `sca run` 的报告 [`runtime/cli.py:125-152`](../../../SimpleCADAPI/src/simplecadapi/runtime/cli.py#L125-L152) 只包含：`notebook` 路径、每个 cell 的 `{name, key, status}`（`ran/cached/skipped`）、`definition_id/definition_kind/revision/content_hash`、`--out` 包路径。**不含 cell 错误、输出、也不含任何验证结果**。
- 运行时对"成功"的判定是**细胞无异常 + 能投影出产品**，不做几何正确性校验：[`runner.py:147`](../../../SimpleCADAPI/src/simplecadapi/runtime/runner.py#L147) "Errors raised by a cell propagate unchanged"（cell 异常原样抛出），`NotebookRun.product` 非空即成功。
- 验证是**独立**的：Role 3/4 自己写 `verify/*.py` 并单独跑（[`role-3-verifier.md`](../../../SimpleCADAPI/docs/skill/references/workflows/single-part-modeling/role-3-verifier.md)），`sca run` 不触发、不汇总。u_link 示例的 `verify/` 目录就是证据：`sN_verify.py`、`sN_hypothesis.py`、`render_check.py` 与 `sca run` 完全解耦。

## 实际问题

1. **"能跑通"被误当"验收过"**：`sca run` 返回 exit 0 + `content_hash` 只说明"cell 都执行了、产品投影出来了"，不说明模型符合需求。SDK_DEFECTS 里就记录过"构建成功但几何错"的案例（如 #54 走线口工具双重平移导致 cut 静默无效果、切出错误位置）。无人值守时 Agent 可能把 `sca run` 的绿字当验收。
2. **验证结果、失败原因、修复过程无聚合**：P1"门绑工件"要求 gate 只认命名工件，但"哪些 verify 脚本跑过、结果如何、哪些 check 没跑"没有工具层记录，全凭 Agent 自觉。跨会话后无法可靠追踪"某次失败的原因 + 已尝试的修复"（呼应 failure-and-repair 的停止规则）。

## 具体使用场景

- 无人值守交付：Agent 跑完 `sca run` 得到内容哈希就交付，但验收 check 其实没跑或跑挂了。
- 多轮修复：会话 A 发现"tag 经 fillet 断裂"，会话 B 接手后无法从任何工具产出得知这个失败已被记录、修复方式是什么。

## 当前验证状态：功能缺口（静态确认）

- 源码确认 `sca run` 报告结构与验证解耦。
- 未构造"建模成功但验证失败"的运行案例（属可复现实验，见下）。

## 可复现实验方案（本轮未运行）

1. 构造/复用一个 notebook，让它能构建出**合法但不符合需求**的模型（如法兰盘 `BOLT_COUNT=24` 孔距过近仍能出实体，但按需求孔应独立——SDK_DEFECTS #MV-01 相邻孔重叠的方向）。
2. `sca run` → 观察 exit 0 + `content_hash`（"成功"信号）。
3. 单独跑一个 verify 脚本 → 观察验收失败。
4. 结论：`sca run` 的成功信号与验收脱节，需要 Agent 自行补上 verify 步骤——这正是要量化的 gap。

## 初步改善思路

- **轻量**：在 `sca run` 报告或新增 `sca verify` 命令里聚合"本 notebook 对应的 verify 脚本是否跑过、结果如何、缺哪些 check"，把"验证"从纪律变成可检查工件。
- 理由：直接服务 P1（门绑工件），且与 `sca run` 的现有报告结构自然衔接（追加一个 `verification` 字段即可）。
- 风险：verify 脚本没有统一的命名/返回契约（现在是约定俗成的 Python 脚本），聚合需要先定一个小契约（如脚本约定输出 JSON 的 pass/fail）。

## 难度 / 依赖 / 研究价值

- **实现难度**：中（需定义 verify 脚本的返回契约 + 汇总逻辑；不碰几何内核）。
- **依赖关系**：依赖 Skill 侧"verifier contract"约定的落地，可能与 SK-01 的"机器可读状态"共享同一格式设计。
- **研究价值**：**中高**——把"验收"从口头纪律变成工具可查，直接提升无人值守交付的可靠性。
