# 模块 A 开放问题

以下问题尚未厘清，按主题列出并说明"为什么值得下一轮查"。第二轮部分问题已转为候选问题或得到实测：见 [problems/](problems/README.md) 与 [research-log](research-log.md)。标 **【已实测】** / **【已转 SK-02】** 的为第二轮更新。

## Skill 编译与安装

1. **7 个 target 中 3 个（omp/dsh/kimicode）只有通用措辞**，`skill-design.md:15-16` 说"compiled from the same sources and must pass the checks, with generic wording"。这 3 个宿主实际消费 skill 的体验如何？并行读取、TODO 映射是否真能被它们遵守？——关系到"渐进加载"在非四家宿主的实际效果。
2. **`sca skill install` 之后的版本/更新语义**：安装后 SDK 升级，已装 skill 会过期吗？没有看到"skill 版本 vs SDK 版本"的一致性检查（`skills-lock.json` 只锁 addon 的第三方 skill）。是否该有（类似 SDK_DEFECTS #7 的"SDK 升级后旧缓存过期"问题，但针对 skill 知识树）？
3. **API 签名页与 `sca ops` 的一致性靠生成器保证**，但生成器何时跑？是发布前一次，还是每次安装时？若安装的 wheel 里签名页陈旧于已装 SDK，Agent 可能读到过期签名。**【已转 SK-02】** 第二轮实测发现 3 个 std op（bolt/nut/sprocket）在 catalog 里有、签名页无——根因是 stdlib 生成器源清单漏了 `std/fastener.py`/`std/chain.py`。已确认缺陷，详见 [problems/SK-02](problems/SK-02-standard-parts-doc-gap.md)。

## 渐进加载的真实效果

4. **首读预算 1200 行是编译期上限，不是实测**。真实宿主（尤其 codex 的 `tail -n +1` 批）首读行数分布如何？有没有"为省行数而把关键规则塞进 Read when 导致漏读"的案例？（需外部观测，SDK 无数据——见 [problems/SK-03](problems/SK-03-reading-observability.md)。）**【已实测】** 第二轮 `--read-budget` 测得首读批 530–893 行，远低于 1200；但 R13 的 API 页增量读量仍未观测。
5. **`Read when` 的触发条件完全靠 Agent 判断**。例如"Role 3 选择检查时读 verifier-contract-patterns"，Agent 怎么知道自己"正在选检查"？触发语是自然语言，误触发/漏触发的边界没有工具验证。

## 跨会话接续（SK-01 延伸）

6. **新会话接手的最小可靠入口是什么？** 是 `REQUIREMENTS.md` 一行、`BUILD_PLAN.md` 一行，还是必须整篇 + verify 脚本？Skill 没有定义"接手协议"，只有 P3 的原则句。若要让陌生会话可靠接续，是否需要一份 machine-readable 的"当前状态摘要"（哪些 stage 已验收、哪些约束有效、哪些 check 待跑）？
7. **`session_transcript.md` 在新会话中的角色**：它 568 条消息，新会话读它成本高；不读它则丢失"为什么这样改"的上下文。官方示例保留它是为了可追溯，还是被当作接续依据？两者性质不同。

## 编辑器协作（AC-01 延伸）

8. **`sca snapshot` 是否会改成实例感知？** 现成的 `GET /api/snapshot`（内存态、按实例）与磁盘 `snapshot.json`（共享态、last-write-wins）并存。若课程组要做双实例对照，最省事的路径可能是让 `sca snapshot` 支持 `--editor/--instance` 并改走 HTTP。但作者已在文档里写明"last-write-wins 是人自己的决定"，是否值得改取决于双实例是否真实发生——**待验证，非既定结论**。
9. **`sca viewport` 的磁盘图 vs 内存态**：`viewport.png` 也是共享写，`GET /api/preview/latest` 是内存态。与问题 8 同理。

## 验证/修复工作流（findings F-A1 延伸）

10. **验证结果与 `sca run` 的整合**：现在"验收通过"是 Agent 自己跑 verify 脚本 + 自己判断。是否值得让 `sca run` 或某个命令聚合"哪些 verify 脚本已跑、结果如何"？这会把"验证是纪律"提升为"验证是可检查的工件"，直接服务 P1"门绑工件"。
11. **无人值守的失败修复闭环**：failure-and-repair 的停止规则（同因两败即改设计）依赖 Agent 记住失败原因，跨会话后如何判断"同一个 cause 又败了一次"？没有工具记录 cause，纯靠文本判断。

## 下一轮建议优先级

- 若团队关注**多窗协作/状态可靠性** → 先做问题 8/9 的双实例最小对照（成本低，直接检验 AC-01 是否值得立项）。
- 若关注**长任务接续/约束追溯** → 先做问题 6/7 的"续做 vs 新会话"对照（检验 SK-01，并厘清 session_transcript 的定位）。
- 若关注**Agent 交付可靠性** → 问题 10（验证结果聚合）是把"纪律"变"可检查"的最小切面，且与 P1 直接呼应。
