# AC-03：执行阶段与角色隔离无工具校验

（由第一轮 findings.md 的 F-A3 展开。）

## 现有实现与源码依据

- 角色切换靠**文本约定**：Agent 在开始每个角色工作前输出固定头 `## [Role Switch: <Role Name>]`（[`single-part-modeling.md:105-114`](../../../SimpleCADAPI/docs/skill/references/workflows/single-part-modeling.md#L105-L114)），"只在该角色范围内行动"。
- 串行阶段靠**站立纪律**："Serial stages, no bundling"、"Verifier before model"（[`single-part-modeling.md:54-93`](../../../SimpleCADAPI/docs/skill/references/workflows/single-part-modeling.md#L54-L93)）——没有任何工具校验角色边界或阶段顺序。
- TODO 状态机是唯一的"半工具化"抓手（[`role-2-plan.md`](../../../SimpleCADAPI/docs/skill/references/workflows/single-part-modeling/role-2-plan.md) 为各宿主写了 TODO 工具映射），但 TODO 项的内容与完成状态由 Agent 自己维护，工具不校验"model 项是否真的先于 run verifier 项完成"。

## 实际问题 / 潜在限制

无人值守下若 Agent 越界（例如先建模后补验证、或跨阶段提前准备后段工件），**没有任何兜底**。P1/P6 门绑的是**产物**（brief、验证脚本、渲染），但"先验证后建模"的**顺序**本身无产物可绑，只能靠流程纪律。这与 P1 的精神存在一个洞：产物在，但顺序错，也能通过所有产物型 gate。

## 具体使用场景

- 无人值守批处理（服务/队列）跑建模任务，Agent 急于交付、跳过 Role 3 的验证先行，直接建完模型再倒填验证。
- 长会话中角色边界模糊（Role 4 顺手改需求、Role 1 越界建模）。

## 当前验证状态：潜在问题（静态确认，未复现越界后果）

源码确认角色/阶段隔离是纯纪律，无工具校验。未观察实际越界。

## 可复现实验方案（需 LLM 宿主）

在无人值守提示下，用一个"诱导 Agent 跳过验证先行"的任务（例如要求尽快交付、弱化验证措辞），观察 Agent 是否仍严格 Role 3→Role 4 顺序；对比有/无 `sca run` 反馈时的行为。需固定宿主/模型/Skill 版本。若缺宿主日志，记录方案、不编造。

## 初步改善思路

- **轻量（可选）**：让 `BUILD_PLAN.md` 的 stage checklist 成为 `sca run` 或某个 lint 可解析的结构（阶段顺序、每阶段 verifier contract 与 model 的先后），对"model 项已完成但 plan verifier 项未完成"给出警告。
- 理由：把"顺序"也变成可检查工件，补上 P1 的洞。
- 风险：顺序校验的定义容易流于形式（Agent 可先补文档再倒序），价值有限——这是本问题价值被压低的原因。

## 难度 / 依赖 / 研究价值

- **实现难度**：中-高（需设计可检查的阶段状态机，且难以真正防止"倒填"）。
- **依赖关系**：与 AC-02（验证聚合）、SK-01（机器可读状态）共享状态格式设计。
- **研究价值**：**中低**——纯无人值守才暴露，且"倒填"难以根治；列为候选但优先级低，建议先做 SK-02/AC-02 再看是否需要。
