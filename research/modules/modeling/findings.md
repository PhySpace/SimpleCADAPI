# 模块 B 调研发现与问题线索

本轮以源码级确认与边界分析为主，未做新的运行时复现（MV-01 / RT-01 的最小复现已由[第三阶段](../../progress/research-log.md#第三阶段横向探索)完成）。以下分「对已有候选的深化」和「新线索」两部分。证据术语沿用公共约定：已确认缺陷 / 潜在问题 / 设计限制 / 功能缺口。

## 一、对已有候选问题的进一步认识

### MV-01：孔阵守卫未覆盖相邻孔重叠（已确认，属示例/验证契约缺陷）

**根因（源码定位）**：法兰盘的守卫 cell 只检查四条参数可行性守卫 G1–G4（[`flange_plate.py:96-121`](../../../SimpleCADAPI/examples/flange_plate/flange_plate.py#L96-L121)）：

- G1 中心孔 < 凸台、环形壁厚 > 根部圆角；
- G2a/G2b 螺栓孔到**外缘**的轮辐宽下限与禁相切；
- G3 螺栓孔与凸台根部圆角不干涉；
- G4 根部圆角 ≤ 凸台高出盘面高度。

没有任何一条用 `BOLT_COUNT` 求相邻孔中心距 `PCD × sin(π/N)`。守卫关心的是「孔与外缘/凸台」的关系，而不是「孔与孔」的关系。

**失败路径（机制）**：当 `N` 使相邻中心距 < 孔径 11 mm 时，`radial_pattern_rsolidlist` 产生互相重叠的孔刀，`cut_rsolid` 把 body 切成多个互不相交的 piece，返回 `Pieces`（`list` 子类）。下游 `fact_card("bolt-holes", bolt_holes)` 把结果当作单个 `Solid` 调 `body.get_volume()`（[`flange_plate.py:34-38`](../../../SimpleCADAPI/examples/flange_plate/flange_plate.py#L34-L38)），`Pieces` 无此方法 → `AttributeError`。

**为什么不是 SDK 缺陷**：`Pieces` 是「notebook 值」而非产品项，切分后仍可逐 piece 继续建模（[`_glue/pieces.py:1-11`](../../../SimpleCADAPI/src/simplecadapi/_glue/pieces.py#L1-L11)）；单实体 `Part` 决策明确保留它（[`part-holds-one-solid.md:81-82`](../../../SimpleCADAPI/design-docs/part-holds-one-solid.md#L81-L82)）。SDK 让切分显式可见，符合设计；缺陷在示例的守卫没拦截「孔重叠」这一业务意图，以及下游 `fact_card` 未区分 `Solid`/`Pieces`。

**本轮新增的深化点（守卫用裸 assert）**：守卫全部用 Python `assert`（[`flange_plate.py:104-120`](../../../SimpleCADAPI/examples/flange_plate/flange_plate.py#L104-L120)），而非 SDK 的结构化 `SimpleCADError`。两点后果：(1) `assert` 可在 `python -O` 下被整体剥离，守卫会静默消失；(2) 失败时抛 `AssertionError`，不带 SDK 错误模型的 what_happened / possible_causes / how_to_fix 等面向 LLM 的修复指引（该模型见 [`_cpp/errors.py`](../../../SimpleCADAPI/src/simplecadapi/_cpp/errors.py) 与 [`ARCHITECTURE.md`](../../../SimpleCADAPI/src/cpp/ARCHITECTURE.md) 的 Errors 约定）。这构成「示例验证契约」与「SDK 错误模型」之间的一致性缺口——SDK 的操作符都走结构化错误，而示例的可行性守卫退回裸 assert。

### RT-01：同时间戳等长替换得到旧几何（已确认，属缓存失效缺陷）

**根因（源码定位）**：`file_digest`（[`runtime/deps.py:712-737`](../../../SimpleCADAPI/src/simplecadapi/runtime/deps.py#L712-L737)）以 `(st_mtime_ns, st_size)` 为 key 记忆内容摘要；当 `settled`（`mtime_ns` 距今 > 2 秒）且签名命中时直接返回缓存摘要，**不重读文件**。等长替换 + 用 `os.utime` 恢复原 mtime → 摘要不变 → `dependency_digest` 不变 → cell 命中旧缓存几何。

**本轮新增的边界扩展**：`file_digest` 不只用于声明的 `inputs`，还用于：

1. **本地模块依赖摘要**：`cell_module_files` → `cell_digest` → `dependency_digest` → `file_digest`（[`deps.py:698-705`](../../../SimpleCADAPI/src/simplecadapi/runtime/deps.py#L698-L705)），所以同戳等长替换一个本地 `.py` 模块也会漏失效；
2. **本地模块重载判断**：`refresh_local_modules`（[`deps.py:221-245`](../../../SimpleCADAPI/src/simplecadapi/runtime/deps.py#L221-L245)）用 `file_digest` 判断模块是否变化，摘要返回旧值时不会 drop 旧模块（尽管它另有 `.pyc` 清理逻辑）。

即 RT-01 的影响面比原候选描述的「声明的 input 文件」更宽，同样触及本地 Python 模块。

**本轮新增的对照（健壮路径存在）**：产品定义的声明 inputs 走的是另一条读文件路径 `read_stable_file`（[`build/dependencies.py:43-112`](../../../SimpleCADAPI/src/simplecadapi/build/dependencies.py#L43-L112)）：每次完整读、校验前后 `fstat` 身份一致以拒绝并发修改、不缓存 (mtime,size)。所以「产品定义里的文件快照」是健壮的，漏失效只发生在「cell 缓存摘要」这一侧。这划清了 RT-01 的影响边界：它污染缓存命中判断，但不污染最终定义快照的正确性。

**失效口径的其余组成**：`dependency_digest`（[`deps.py:676-695`](../../../SimpleCADAPI/src/simplecadapi/runtime/deps.py#L676-L695)）还拼入 `generator_profile()`（SDK/OCCT 版本、python abi、platform、semantic registry version，[`build/keys.py:237-246`](../../../SimpleCADAPI/src/simplecadapi/build/keys.py#L237-L246)）与 marimo 版本，软件升级会全量失效——这是「宁可粗、不可旧」的设计，与 `settled` 2 秒阈值「宁可多读、不可读错」同一取向。

## 二、新问题线索（本轮发现，未展开验证）

1. **守卫与 SDK 错误模型的脱节（示例/验证层）**：见 MV-01 深化点。可候选的最小方向：示例的可行性守卫改用结构化错误，或至少把「assert 可在 -O 下消失」的约束写进验证契约；不涉及改动 SDK 或布尔算法。

2. **两条文件摘要路径口径不一致（缓存 digest vs 定义快照）**：`deps.file_digest` 用 (mtime,size) 记忆、`build.dependencies.read_stable_file` 用完整读 + 并发校验。两者本意不同（一个为缓存失效、一个为可复现快照），但同戳等长替换会让两者对「文件是否变化」给出相反结论。这是 RT-01 的机制背景，是否值得统一口径取决于真实文件同步场景的发生频率（仍是开放问题）。

3. **编辑器内存缓存的语义版本依赖（维护风险，非当前缺陷）**：编辑器 kernel 的 `_CellMemory` 靠 `AnyShape._semantic_revision` 计数判断 shape 是否被原地修改（`apply_tag`/`set_metadata`/`auto_tag_faces`），据此决定是否复用内存对象（[`cache.py:242-261`](../../../SimpleCADAPI/src/simplecadapi/runtime/cache.py#L242-L261)）。若未来新增一个原地修改语义状态的操作而忘记 bump revision，内存会交出过期对象。目前有 [`test_cell_memory.py`](../../../SimpleCADAPI/test/test_cell_memory.py) 覆盖。属维护风险线索，不是已确认缺陷。

4. **性能归因仍缺分段测量（延续公共开放问题）**：`cache.py` 注释指出 assembly 是「百 MB pickle、zlib 压缩约 10 倍、restore 约 1 秒」；[`ARCHITECTURE.md`](../../../SimpleCADAPI/src/cpp/ARCHITECTURE.md) 也指出 arm6 模型的时间在 digest/cache/pickle 而非建模。本轮与既有调研均未做「几何 / 摘要 / 序列化 / 网格 / 传输」的分段测量，无法确认任何新性能瓶颈，与公共 [open-questions](../../progress/open-questions.md) 一致。

> C++ 侧子调查（core/topo/semantic、operators/sketch/ql、reactive/io）发现的机制细节并入 [architecture.md](architecture.md) 与 mechanisms/；其是否产生新的独立问题线索，待全部子调查完成后在 [open-questions.md](open-questions.md) 汇总。

## 三、第二轮更新（运行时验证）

第二轮对 RT-01 / MV-01 做了运行时复现，并新增两个候选，全部落进 [problems/](problems/README.md)，要点：

- **RT-01 已运行时复现**，且发现**本地模块场景比声明输入更严重**（`cache=False` 也失效，因 `refresh_local_modules` 同样吃旧摘要）。见 [problems/rt01](problems/rt01-cache-invalidation.md)。
- **MV-01 已运行时复现**（24 孔 11.029mm 成功 / 25 孔 10.591mm `Pieces.get_volume` 报错）。见 [problems/mv01](problems/mv01-flange-hole-overlap.md)。
- **新增 MV-02**：参数守卫用裸 `assert` 是多个示例的普遍模式，与 SDK 结构化错误脱节。见 [problems/mv02](problems/mv02-guard-assert.md)。
- **新增 PF-01**：cProfile 显示冷启动耗时由 `validate_graph_ownership`（投影 lineage）+ `prefetch` + 依赖摘要主导，非几何内核；标「尚待验证」。见 [problems/pf01](problems/pf01-projection-lineage-cost.md)。
