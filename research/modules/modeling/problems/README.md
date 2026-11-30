# 候选问题索引（第二轮）

按 b.md 第二轮要求建立。每个问题记录现有实现、根因、证据、触发场景、验证结果、改善思路、预期工作量、课程相关性和验收指标，并标注分类。

**源码基线**：`master` / `389d430667679d5fda3188956b023542aa4237f2`。
**运行环境**：Windows 11 / Python `3.13.9` / `simplecadapi 2.3.0.post1`（安装版，**未验证与当前 checkout 的本地构建逐字节一致**，故运行时结论严格限定在安装版单进程探针，与公共 [调研日志](../../../progress/research-log.md) 口径一致）。
**验证脚本**：`E:/CAD/rt02-scratch/{input-case,module-case,mv01-case,perf-case}/`。

| 编号 | 主题 | 分类 | 证据状态 |
| --- | --- | --- | --- |
| [RT-01](rt01-cache-invalidation.md) | 声明输入/本地模块同戳等长替换时缓存失效 | **已复现 SDK/运行时缺陷** | 运行时复现（含 cache=False 的模块场景） |
| [MV-01](mv01-flange-hole-overlap.md) | 法兰孔阵守卫未覆盖相邻孔重叠 | **已复现示例缺陷** | 运行时复现（24/25 孔对照） |
| [MV-02](mv02-guard-assert.md) | 参数守卫用裸 `assert`，与 SDK 结构化错误脱节 | **已复现示例缺陷（模式）** | 静态 + 多示例确认 |
| [PF-01](pf01-projection-lineage-cost.md) | 投影期 lineage 验证 + prefetch + digest 主导冷启动耗时 | **尚待验证的性能问题** | cProfile 初步归因，未充分验证 |
| [not-recommended](not-recommended.md) | 几何内核 / 稳定引用 | **不建议立项** | 静态 |

## 结论速览

- **两个可复现缺陷**：RT-01（缓存失效，根因是 `file_digest` 的 (mtime,size) 记忆；本地模块场景比声明输入更严重，`cache=False` 也失效）与 MV-01（示例守卫缺相邻孔检查，重叠时下游 `Pieces.get_volume` 报错）。
- **一个模式性问题**：示例参数守卫普遍用裸 `assert`，与 SDK 的结构化 `SimpleCADError` 脱节。
- **一个待验证性能问题**：2 部件装配的冷启动中，`validate_graph_ownership`（lineage 解析）、`prefetch` 工作进程、依赖摘要三者合计 ~17s（cProfile），远超实际 OCCT 几何与 BRep pickle；但 cProfile 会放大纯 Python 开销、子进程测量有 OS 冷启动混淆，故标「尚待验证」。
- **不立项**：几何内核与稳定引用未发现现行缺陷（见 [not-recommended](not-recommended.md)）。
