# 模块 C 第二轮：潜在改善问题索引

本目录是第二轮调研（特征语义保持与跨平台可编辑性）的成果。每个问题文档按统一字段记录：原始建模意图、当前表示、丢失/降级环节、源码依据、实际影响与验证状态、初步改善路径、涉及结构/模块、实现难度与风险、评价指标与验收方法。

**源码基线**：`master` / `389d430667679d5fda3188956b023542aa4237f2`。本轮纯静态阅读 + 能力声明分析，**未运行任何命令**（本地无 FreeCAD/SolidWorks/Fusion，CADIR 论文网络不可达）。不将已知能力降级直接视为 Bug。

## 问题总表

| 编号 | 主题 | 信息丢失/降级环节 | 验证状态 | 改善路径 | 难度 |
| --- | --- | --- | --- | --- | --- |
| [P1](p1-composite-feature-semantics.md) | 复合特征（圆周/线性阵列）语义保持 | 记录层（`patterns.cpp` 会话内展开）+ 表达式资格（`is_discrete_param_name("count")`） | 功能缺口已确认（第三阶段实测）；翻译侧无阵列 emitter 已静态确认 | A 记录层保留阵列节点 / B 翻译层从 `solid.pattern.*` 痕迹反推 | 中 |
| [P2](p2-parameter-expression-and-sketch.md) | 参数表达式与草图约束可编辑性 | 翻译层（`_OP_EXPRESSION_BINDINGS` 部分覆盖 / 草图 op `METADATA_ONLY` / 扭曲扫掠无动态绑定） | 源码 + 能力声明已确认；未真机验证 | 扩展绑定表 + 草图约束重建 | 中–高 |
| [P3](p3-cross-platform-rebuild-verification.md) | 跨平台重建保真验证 | 无信息丢失，是**验证缺口**（脚本通过语法 ≠ 重建成功） | 待验证（缺目标软件/许可证） | 五级成功阶梯的真机验收 | 低（工作量在环境） |
| [P4](p4-topology-matching-and-downstream.md) | 下游特征（圆角/倒角）拓扑稳定性 | 选择解析（多级回退：节点引用→GSM→topo_id→索引→几何提示）在真正拓扑变化下的边界 | 机制已静态确认；健壮性待最小对照 | 记录层稳定引用 + 翻译层 GSM 加固 | 中 |
| [P5](p5-other-representation-gaps.md) | 重放/缓存几何一致性、装配约束跨平台、特征依赖 | 双源真（缓存 B-Rep vs 重放）数值差异；装配约束 SW/Fusion/STEP `METADATA_ONLY` | 架构事实 + 能力声明已确认；差异量级待测 | 一致性校验 + 约束原生化 | 中–高 |

## 五个调研方向与问题的映射

| c.md 方向 | 对应问题 |
| --- | --- |
| 1. 复合特征的语义保持（IR-01） | P1 |
| 2. 参数表达式与草图约束（F1/F2/F4） | P2 |
| 3. 跨平台重建验证（IR-02） | P3 |
| 4. 拓扑匹配与下游特征稳定性（F3） | P4 |
| 5. 其他表示与转换问题（F5/F6/特征依赖） | P5 |

## 关键术语（避免误判）

- **信息丢失 vs 能力降级 vs 验证缺口**：P1 是「丢失」（阵列参数未进图）；P2 是「降级」（部分参数/约束降到字面量或元数据）；P3 是「验证缺口」（代码已有能力，缺真机证据）；P4 是「边界风险」（机制已健壮，极端拓扑变化下的稳定性未验）。
- **`NATIVE`/`EMULATED`/`METADATA_ONLY`/`UNSUPPORTED`**：能力声明（[`translator/types.py`](../../../../SimpleCADAPI/src/simplecadapi/translator/types.py)），`EMULATED` 不自动等于「无原生特征」，但明确不承诺等价原生树。
- **表达式资格（`is_discrete_param_name`）**：记录层判定哪些参数「离散、永不承载表达式」（[`expr_graph.cpp#L274-L287`](../../../../SimpleCADAPI/src/cpp/src/reactive/expr_graph.cpp#L274-L287)）。这是「参数能否可编辑」的第一道闸门。

## 与第一轮文档的关系

- 第一轮 [findings.md](../findings.md)、[open-questions.md](../open-questions.md) 是线索来源；本目录把线索落成结构化问题。
- 机制细节复用 [mechanisms/](../mechanisms/) 与 [cases/flange-radial-pattern.md](../cases/flange-radial-pattern.md)，不重述。
- 证据边界沿用 [research-log.md](../research-log.md) 的分层（源码事实 / 测试阅读 / 实测 / 推测）。
