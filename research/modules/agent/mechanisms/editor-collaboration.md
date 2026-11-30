# 机制：Agent ↔ 参数化运行时 / Web 编辑器的协作

## 要解决什么问题

人用 `sca edit` 在浏览器里看模型、改参数、拾取几何；Agent 要能"看见人看见了什么"并"把改动手递回去"，且不能和人的编辑器抢同一个文件的写权。同时无人值守时 Agent 要能无界面运行并拿到反馈。这里的关键约束是：**编辑器是 notebook 文件的唯一写者**，Agent 必须通过它（`sca cell`）而不是直接改文件。

## 三类协作路径

| 场景 | 命令 | 后端 | 读写 |
| --- | --- | --- | --- |
| 人开着编辑器，Agent 改 cell | `sca cell ls/get/put/insert/rm/run/open` | 运行中的编辑器 HTTP API | 写（唯一通道） |
| 看人选了/调了什么 | `sca snapshot` / `sca viewport` | 磁盘 `.sca-editor/snapshot.json` / `viewport.png` | 读 |
| 无人界面，Agent 自己跑 | `sca run / ls / params` | 独立 Python 进程（marimo 执行器） | 独立执行 |

`editor-collaboration.md` 域的规则（[`domains/editor-collaboration.md`](../../../SimpleCADAPI/docs/skill/references/domains/editor-collaboration.md)）总结：编辑器开着时 `sca cell` 是改常规 cell 的**唯一**方式；文件是共享状态且编辑器自动保存；写冲突时"你的版本赢"（人未保存的输入被丢弃进编辑器日志）。

## `sca cell` 的实例发现与 pin（写路径）

- [`_find_editor`](../../../SimpleCADAPI/src/simplecadapi/editor/cli.py#L557-L624)：从当前目录向上找最近的 `.sca-editor/editors/<instance>.json` 记录，**以 `/api/health` 的应答为准**（不是 pid——沙箱里 pid 不可见）。多个活编辑器是**错误**并列出候选（"静默选一个会写错编辑器"）。
- [`_pinned`](../../../SimpleCADAPI/src/simplecadapi/editor/cli.py#L512-L529)：`--editor URL --instance ID`（或 `SCA_EDITOR_URL`/`SCA_EDITOR_INSTANCE`）固定某个编辑器，二者必须成对；`_check_editor`（L543-554）校验 url 服务的 workspace 与 instance 都匹配，防"重启后 url 被别的进程占用"。
- 报告回显 `editor: {url, workspace, instance}`，让 Agent 知道"哪个编辑器应答了"。

## `sca snapshot` / `sca viewport` 的磁盘读取（读路径，AC-01 关键）

- CLI 的 [`_snapshot`](../../../SimpleCADAPI/src/simplecadapi/editor/cli.py#L397-L406) **直接读** `<workspace>/.sca-editor/snapshot.json`，没有编辑器发现、没有 `--editor/--instance` pin 参数；`_viewport`（L415-L443）同理读 `viewport.png`。
- 这两个文件由编辑器实例写：服务端 [`write_snapshot`](../../../SimpleCADAPI/src/simplecadapi/editor/server.py#L1750-L1758) 和 [`save_viewport`](../../../SimpleCADAPI/src/simplecadapi/editor/server.py#L1760-L1767) 写到 workspace 级共享路径 `.sca-editor/`，**多个实例写同一份**（last-write-wins）。
- 对比：服务端**已经**有实例化的 HTTP 读接口——[`GET /api/snapshot`](../../../SimpleCADAPI/src/simplecadapi/editor/server.py#L2345-L2347) 返回 `state.snapshot()`（内存态，天然按实例），[`GET /api/health`](../../../SimpleCADAPI/src/simplecadapi/editor/server.py#L1994-L2003) 返回 `instance/workspace/notebook/kernel`。**但 CLI 的 `sca snapshot` 没有用它们**。

即：写路径（`sca cell`）实例感知，读路径（`sca snapshot`/`viewport`）实例不感知。这一口径不一致正是 [AC-01](../../opportunities/agent-context.md) 的静态根因，本机制文档确认了它并补充了"实例化 HTTP 读接口已存在但 CLI 未暴露"这一细节。

## 快照内容与选区写回

[`snapshot()`](../../../SimpleCADAPI/src/simplecadapi/editor/server.py#L1672-L1709) 返回：`workspace`、`notebook`、`updated`、`selection`（items + cell，附注"选区 cell 存在 notebook 文件里，去那读"）、`viewport_png`、`cells`（id/title/status/errors）、`parameters`（含滑块保存值）、`modified_parameters`、`model_revision`、`partial`（失败时的 `{failed, skipped, shown}`，模型不完整时非 null）、`tag_splits`。

选区写回：人每次拾取重写 notebook 里的 `# ---- selection ----` cell（`selected_<kind>` 变量 + QL 谓词，不是 id），`.exactly(1)` 在几何移动时 fail-loud；Agent 据此"改刚选中的面"（[`editor-collaboration.md:113-161`](../../../SimpleCADAPI/docs/skill/references/domains/editor-collaboration.md#L113-L161)、[`selection_cell_code`](../../../SimpleCADAPI/src/simplecadapi/editor/selection.py#L75-L110)）。

## 参数改动的两个口径（区别于 `sca run --set`）

滑块调整走 `param.set`：写本地覆盖、重跑声明 cell，**不写回 `.py`**（除非"Write to source"）；`sca run` 只认 `--set NAME=VALUE` 覆盖 Python 绑定，不拾取未提交的滑块值。见 [`editor-collaboration.md:185-201`](../../../SimpleCADAPI/docs/skill/references/domains/editor-collaboration.md#L185-L201) 与 [case 数据流](../../architecture/data-flow.md)。

## 失败时的反馈：`partial` 与错误信息

cell 失败 → 该 cell 之后不运行 → 视口显示"失败步骤之前的模型"（红字提示哪个 cell 失败），快照带 `partial: {failed, skipped, shown}`；导出永远不用 partial 模型。这让 Agent 能从快照区分"模型完整"与"卡在中间态"。

## 测试覆盖（静态线索，未运行）

`test/test_editor.py`、`test/test_editor_features.py`、`test/test_editor_assembly.py`、`test/test_editor_sketch_doc.py` 等覆盖编辑器协议；`test/test_partial_preview.py` 覆盖 partial 语义。本轮未实跑，未验证双实例场景（属 AC-01 的待验证项）。
