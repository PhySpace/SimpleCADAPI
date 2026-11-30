# AC-01：编辑器实例绑定与共享快照口径不一致

（承接 [opportunities/agent-context.md](../../../opportunities/agent-context.md)，编号不变，本轮补充 HTTP 接口细节与可复现实验方案。）

## 现有实现与源码依据

写路径（实例感知）：

- [`_find_editor`](../../../SimpleCADAPI/src/simplecadapi/editor/cli.py#L557-L624) 按 `.sca-editor/editors/<instance>.json` 记录 + `/api/health` 应答发现实例；多实例报错并列出候选。
- [`_pinned`](../../../SimpleCADAPI/src/simplecadapi/editor/cli.py#L512-L529) 用 `--editor URL --instance ID`（或 `SCA_EDITOR_URL`/`SCA_EDITOR_INSTANCE`）固定，二者必须成对；`_check_editor`（L543-554）校验 workspace 与 instance 都匹配。
- `sca cell`/`sca feature`/`sca sketch`/`sca new` 都走这条发现/pin 路径。

读路径（实例不感知）：

- [`_snapshot`](../../../SimpleCADAPI/src/simplecadapi/editor/cli.py#L397-L406) **直接读** `<workspace>/.sca-editor/snapshot.json`，无 `--editor/--instance` 参数。
- [`_viewport`](../../../SimpleCADAPI/src/simplecadapi/editor/cli.py#L415-L443) 同理读 `<workspace>/.sca-editor/viewport.png`。
- 快照由服务端 [`write_snapshot`](../../../SimpleCADAPI/src/simplecadapi/editor/server.py#L1750-L1758) / [`save_viewport`](../../../SimpleCADAPI/src/simplecadapi/editor/server.py#L1760-L1767) 写到 workspace 级共享路径，多实例 last-write-wins。

**本轮新增细节**：服务端**已经**有实例化的读接口——[`GET /api/snapshot`](../../../SimpleCADAPI/src/simplecadapi/editor/server.py#L2345-L2347) 返回内存态 `state.snapshot()`（天然按实例），[`GET /api/health`](../../../SimpleCADAPI/src/simplecadapi/editor/server.py#L1994-L2003) 返回 `instance/workspace/notebook/kernel`。**但 CLI 的 `sca snapshot` 没有用它们**，也没暴露 pin。

## 实际问题 / 潜在限制

同工作区开多个编辑器（一个查装配、一个查零件）时，Agent 若用 `sca snapshot` 读"人刚选中的面"，拿到的是**最后写入共享文件的那个实例**的状态，而 `sca cell` 又可能固定到另一个实例——混用窗口 B 的状态和窗口 A 的代码，理解错对象。`sca cell` 能消歧，`sca snapshot`/`viewport` 不能。

## 具体使用场景

- 一位同学开两个 `sca edit` 窗口分别看装配和零件，Agent 接到"修改刚选中的面"。

## 当前验证状态：设计限制（静态确认，未运行时复现）

- 代码层确认读写两套口径（上引行号）。
- 文档 [`editor-collaboration.md:72-73`](../../../SimpleCADAPI/docs/skill/references/domains/editor-collaboration.md#L72-L73) 已写明"`sca snapshot`/`viewport` 按 workspace 读，不按 editor，last-write-wins"——作者知情，属**有意的设计取舍**，不是未发现的 bug。
- **未启动双实例**，未观察到实际误改。

## 可复现实验方案（本轮未运行，因需双编辑器 + 内核，成本高且易 flaky）

1. 工作区放一个含模型的 notebook（如 `sca example u_link` 的 workspace）。
2. 开 A：`sca edit ws --no-browser --port 0`，记下 `SCA_EDITOR_READY {"url":A,"instance":A_id,...}`；开 B 同法，得 `B_id`。
3. 在 A 里打开 notebook N1、选一个面；在 B 里打开 notebook N2、选另一个面（或改不同参数）。
4. 依次记录：`sca snapshot ws`（共享磁盘，last-write-wins）→ A 的 `curl A/api/snapshot` → B 的 `curl B/api/snapshot` → `curl A/api/health`/`curl B/api/health`。
5. 统计：磁盘快照与"实际目标实例"不一致的次数；`sca cell ls --editor A --instance A_id` 能否正确读 A 的 cell。
6. 关键断言：`sca snapshot` 无法区分 A/B（与 B 的 HTTP 快照一致与否取决于谁最后写），而 HTTP `/api/snapshot` 与 `sca cell --editor/--instance` 能。

## 初步改善思路

- **最小改**：给 `sca snapshot`/`sca viewport` 增加 `--editor/--instance` pin，并在有 pin 时改走 `GET /api/snapshot`（HTTP、按实例）而非共享磁盘；无 pin 时维持现状。
- 理由：实例化的 HTTP 读接口已存在，改造是把"读路径"对齐"写路径"，不引入新概念，风险低。

## 难度 / 依赖 / 研究价值

- **实现难度**：低-中（CLI 层加参数 + 走 HTTP；服务端无需改）。
- **依赖关系**：仅编辑器 CLI/HTTP，不碰几何内核与宿主上下文机制。
- **研究价值**：**中**——多窗协作的可靠性；但单实例场景无需改，值不值得做取决于双实例是否真实发生。可先做上节实验再决定是否立项。
