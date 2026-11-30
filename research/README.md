# SimpleCADAPI 调研知识库

**当前状态**：已完成整体架构调研、第三阶段的[横向探索](opportunities/README.md)，以及四模块（A/B/C/D）的两轮深入调研，各模块均已产出候选问题清单（`modules/*/problems/`）。未选定优化方向。源码基线：`master` / `389d430667679d5fda3188956b023542aa4237f2`。源码、上游报告与本地运行证据见[调研日志](progress/research-log.md)。

| 主题 | 文档 | 回答的问题 |
| --- | --- | --- |
| 概览 | [项目定位与场景](overview/project-positioning.md) | 面向谁、为什么用代码建模？ |
| 概览 | [仓库结构](overview/project-structure.md) | 下一次从哪个目录或入口读起？ |
| 概览 | [能力与依赖边界](overview/capabilities.md) | 能做什么、哪些工作由外部工具承担？ |
| 架构 | [系统上下文](architecture/system-architecture.md) | 使用者、外部 Agent、项目和下游工具如何分工？ |
| 架构 | [本地容器](architecture/system-containers.md) | CLI、编辑器服务和浏览器如何部署与通信？ |
| 架构 | [模块关系](architecture/module-relationships.md) | Python、OCCT、runtime、Skill 和编辑器怎样连接？ |
| 架构 | [数据结构与数据流](architecture/data-flow.md) | 代码、B-Rep、预览、产品定义和交换文件之间怎样转换？ |
| 案例 | [法兰盘建模工作流](cases/modeling-workflow.md) | 从 Agent 编写、建模和显示，到改参、导出的路径是什么？ |
| 横向探索 | [候选问题索引](opportunities/README.md) | 七个候选分别有什么证据，还缺哪些验证？ |
| 横向探索 | [Agent 上下文](opportunities/agent-context.md)、[Skill 加载](opportunities/skill-loading.md) | 编辑器状态和既有约束能否传给后续会话？ |
| 横向探索 | [建模验证](opportunities/modeling-validation.md)、[参数化运行时](opportunities/parametric-runtime.md) | 失效边界在哪里，怎样检查旧缓存与几何意图？ |
| 横向探索 | [跨平台可编辑性](opportunities/interoperability.md) | 记录图、产品包和目标 CAD 各能保留什么？ |
| 横向探索 | [几何处理](opportunities/geometry-processing.md)、[编辑器交互](opportunities/editor-interaction.md) | 哪些能力已经具备，普通选区仍缺什么信息？ |
| 模块深入 | [模块 A：Agent 系统与 Skill](modules/agent/README.md) | Agent/Skill 的架构、机制、案例与调研日志 |
| 模块深入 | [模块 A：候选问题清单](modules/agent/problems/README.md) | 6 个候选问题（SK-02/AC-01/SK-01/AC-02/AC-03/SK-03）的证据与改善思路 |
| 模块深入 | [模块 B：CAD 建模、几何计算与运行时](modules/modeling/README.md) | 建模 API、C++ 原生引擎、OCCT、cell 缓存与产品投影 |
| 模块深入 | [模块 B：候选问题清单](modules/modeling/problems/README.md) | RT-01/MV-01/MV-02/PF-01（含已复现缺陷与待验证性能问题） |
| 模块深入 | [模块 C：数据表示与跨平台可编辑性](modules/interoperability/README.md) | 操作图、表达式、产品包、STEP 与三后端翻译器 |
| 模块深入 | [模块 C：候选问题清单](modules/interoperability/problems/README.md) | P1–P5（复合特征语义、参数/草图可编辑性、重建验证、拓扑稳定性） |
| 模块深入 | [模块 D：Web 编辑器、渲染与几何交互](modules/editor/README.md) | 预览管线、拾取、LOD/BVH、选择写回与 Agent 协作 |
| 模块深入 | [模块 D：候选问题清单](modules/editor/problems/README.md) | P01–P09（几何交互/渲染性能/用户体验，含无头实测） |
| 进度 | [调研日志](progress/research-log.md) | 查阅了什么、实际跑了什么、证据强度如何？ |
| 进度 | [开放问题](progress/open-questions.md) | 后续可查哪些问题、为什么值得查？ |

本目录与 `SimpleCADAPI/` 并列，独立于源代码仓库；源码引用仍通过相对链接指向本地 checkout。

建议按「定位 → 模块关系 → 法兰盘」阅读。后续先更新对应主题文档，同时在日志追加基线与验证范围；新主题再增设文件，并更新此索引。本文库的「官方描述／源码与测试阅读／实际运行／未验证」是不同层级，不能互相替代。
