# 模块 B 开放问题与下一轮方向

以下按「已确认事实」与「尚待验证」分层。本模块不擅自选定下一轮方向，只给依据。

**第二轮进展**：RT-01 与 MV-01 已运行时复现（含 RT-01 本地模块场景、MV-01 24/25 孔边界），性能做了 cProfile 初步归因，落进 [problems/](problems/README.md)。下表是据此更新后**仍**未厘清的问题。

## 1. 尚未厘清的问题

| # | 问题 | 现在知道什么 | 尚待什么 | 依据 |
| --- | --- | --- | --- | --- |
| Q1 | RT-01 的真实发生频率与边界 | 已确认同戳等长替换在单进程热缓存下漏失效（`file_digest` 按 (mtime,size) 记忆）；影响面含本地模块与声明 inputs；产品定义快照路径（`read_stable_file`）是健壮的 | 长期编辑器进程、不同文件系统（Windows/网络盘）、真实同步工具场景的复现频率；「缓存 digest 与定义快照口径不一致」是否值得统一 | [findings](../findings.md) RT-01 |
| Q2 | MV-01 守卫与错误模型的脱节 | 守卫用裸 `assert`，失败是 `AssertionError` 且可被 `python -O` 剥离；SDK 操作符都用结构化 `SimpleCADError` | 示例/验证契约是否应改用结构化错误或显式声明 assert 的适用前提；这属于示例层，不涉 SDK | [findings](../findings.md) MV-01 |
| Q3 | 大装配耗时分布 | C++ 侧认为时间在 digest/cache/pickle 而非建模；缓存注释给出「百 MB pickle、restore 约 1 秒」 | 几何 / 摘要 / 序列化 / 网格 / 传输的分段测量，确认是否真有可优化点 | [serialization-mesh-digest](mechanisms/serialization-mesh-digest.md)、公共 open-questions |
| Q4 | 稳定引用解析的扩展成本 | `resolve_by_history` 逐节点扫 delta，O(N²)；设计预算 < 1ms/ref@200 节点，但那是预算不是实测 | 大历史（多特征、多孔切）下的解析耗时是否成瓶颈；per-node 索引未实现 | [`stable-refs-design.md:358-372`](../../../SimpleCADAPI/design-docs/stable-refs-design.md#L358-L372) |
| Q5 | `_CellMemory` 语义版本依赖 | 内存缓存靠 `_semantic_revision` 检测原地修改；新增原地改语义的操作若忘 bump 会交旧对象 | 属维护风险线索，是否值得加约束/测试钩子 | [findings](../findings.md) 新线索 3 |

## 2. 下一轮值得重点探索的问题及理由

1. **RT-01 的最小扩展对照（最高性价比）**：用同一声明文件在「编辑器长进程」与「headless 单进程」各跑一次「正常修改 / 同戳等长替换 / 冷进程」对照，比较实际尺寸、缓存状态与依赖监听。理由：RT-01 已确认根因，只差「真实发生频率」这一环，且边界清晰（`runtime/deps`、缓存、文件监听，不涉 OCCT）。这与 [parametric-runtime](../../opportunities/parametric-runtime.md) 的后继验证一致。

2. **MV-01 的边界等号对照 + 守卫/错误模型一致性**：把需求固定为「独立通孔」，在 24/25 与相邻中心距 == 孔径 的边界附近对照前置拒绝、实体个数、孔壁数量与可读错误；顺带确认守卫改用结构化错误（或显式声明 assert 前提）是否更贴合 SDK 错误模型。理由：MV-01 已确认是示例缺陷，边界附近表现 + 错误归因是它能落成组员任务的最后一块。

3. **性能分段测量（如课程时间允许）**：对一个大装配拆测「OCCT 建模 / digest / 序列化 / 网格 / 传输」，用三角形数与耗时分别归因。理由：公共 [open-questions](../../progress/open-questions.md) 与 C++ 自述都指向「时间不在建模」，但缺实测；这是唯一能把「几何处理无内核缺陷」从「没有测量」升级为「有测量证据」的路径。**不建议**为覆盖模块硬造候选。

## 3. 暂不立项的范围（本轮结论，与公共口径一致）

- **几何内核**：未发现现行版本可单独立项的曲线曲面/布尔/网格内核缺陷；圆角出口检查、cut/intersect 自动清理、抗噪量化均有实现与测试。见 [geometry-processing](../../opportunities/geometry-processing.md)。
- **拓扑引用**：稳定引用已有 ok/split/merged/lost 状态机与全套历史测试，未发现普遍误绑；普通视口选区是模块 D 的独立问题。
