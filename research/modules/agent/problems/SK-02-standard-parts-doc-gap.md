# SK-02：标准件 API 签名页缺口（fastener / chain 无页）

## 现有实现与源码依据

- 操作目录 `catalog.py` 把 4 个标准库模块都注册为操作源：[`STD_MODULES = ("simplecadapi.std.gear", "simplecadapi.std.fastener", "simplecadapi.std.chain", "simplecadapi.std.bearing")`](../../../SimpleCADAPI/src/simplecadapi/catalog.py)（第 36 行附近）。因此 `sca ops` 和编辑器表单能看到全部 200 个操作，包括 `std.fastener` 与 `std.chain`。
- 但 Skill 签名页生成器 [`tools/auto_docs_gen.py`](../../../SimpleCADAPI/tools/auto_docs_gen.py) 的 stdlib 源清单**只含两个文件**：`DEFAULT_STDLIB_SOURCE_FILENAMES = ("std/bearing.py", "std/gear.py")`（第 90-92 行）。`std/fastener.py` 与 `std/chain.py` 不在其中。
- 结果：`make_bolt_rsolid`、`make_nut_rsolid`、`make_roller_chain_sprocket_rsolid` 在 `references/docs/api/`、`docs/stdlib/`、`docs/core/` 三个签名页目录里都**没有页面**。
- [`references/domains/standard-parts.md`](../../../SimpleCADAPI/docs/skill/references/domains/standard-parts.md) 与 [`references/docs/stdlib/README.md`](../../../SimpleCADAPI/docs/skill/references/docs/stdlib/README.md) 只列出齿轮、齿条、摆线盘、轴承，**只字未提**螺栓、螺母、链轮。

## 实际问题

Skill 自己的两条规则相互冲突：

- **R13**："An API that is not on its page does not exist"（页上没有的方法不存在）——Agent 依此会得出"螺栓/螺母/链轮工厂不存在"的结论。
- **R10**："Standard parts first"（标准件优先，手建标准形是缺陷而非回退）——但 Skill 没有告诉 Agent 这些标准件存在。

于是 Agent 面对"做一个带链传动的机构"或"加一个标准螺栓/螺母"时，要么**手建**这些标准形（违反 R10），要么靠 `sca ops` 偶然发现这些操作却**没有签名页可读**（违反 R13"首用前读其页"）。两条路都错。

## 具体使用场景

- 需求里出现螺栓/螺母/链轮（如减速器、链传动机构、紧固件装配）时。
- 无人值守场景下，Agent 没有"问问用户是否接受手建标准件"的余地，会直接手建。

## 当前验证状态：已确认缺陷（本轮实测）

本轮用已装 SDK（`simplecadapi 2.3.0.post1`）执行，非纯读代码：

| 验证 | 命令/方法 | 结果 |
| --- | --- | --- |
| 目录注册了 3 个 op | `catalog.operations()` 计数 | 200 个操作，含 `make_bolt_rsolid`/`make_nut_rsolid`/`make_roller_chain_sprocket_rsolid` |
| 三个函数真实存在 | `import simplecadapi.std.fastener/chain` + `dir()` | 各导出 `make_bolt_rsolid`+`make_nut_rsolid`；`make_roller_chain_sprocket_rsolid` |
| CLI 也列出它们 | `sca ops --json` | 200 op，含这 3 个 |
| Skill 页缺失 | 对 `docs/skill/references/docs/{api,stdlib,core}/*.md` 的 stem 做集合差 | 这 3 个 op **无任何签名页** |
| 生成器根因 | 读 `auto_docs_gen.py` stdlib 源清单 | 只有 `std/bearing.py`+`std/gear.py` |

## 初步改善思路

1. 把 `std/fastener.py`、`std/chain.py` 加进 `auto_docs_gen.py` 的 `DEFAULT_STDLIB_SOURCE_FILENAMES`，重新生成 stdlib 页。
2. 同步更新 `docs/stdlib/README.md`（加 Fasteners / Sprockets 分组）与 `domains/standard-parts.md`（工厂清单 + 关键字参数用法）。
3. **可选加固**：给 `lint.py` 加一条"每个 `catalog.operation()` 都有签名页"的检查，防止再次漂移（现有 lint 9 条规则都不覆盖 catalog↔页 的一致性，这是本轮发现该缺口未被拦截的直接原因）。

## 难度 / 依赖 / 研究价值

- **实现难度**：低（改生成器源清单 + 重跑 `tools/auto_docs_gen.py` + 更新两处文档）。
- **依赖关系**：无跨模块依赖，纯文档/生成器层，不碰几何内核与运行时。
- **研究价值**：**高**——消除"目录与知识树互相矛盾"，直接服务 R10/R13，且是图形学课程里"文档生成/契约一致性"的好切入点；证据硬、可复现、无争议。
