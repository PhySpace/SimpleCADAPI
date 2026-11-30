# Agent 上下文与编辑器协作

## AC-01：多编辑器并存时，快照与被指定的编辑实例可能不一致

- **模块与现有实现**：`sca cell ls/get` 可按编辑器实例读取 cell，不需每轮通读 notebook。`sca snapshot` 返回活动 notebook、参数、选择、cell 状态/错误和预览修订；代码与选区仍能从 notebook 查到。课程组需求与决定主要由 brief、计划和验收文件保存，宿主负责对话压缩和记忆。没有证据表明每次修改都必须把所有代码放入模型上下文。
- **背景与局限**：磁盘快照方便 Agent 不进入浏览器也能读状态，但固定为工作区下的 `.sca-editor/snapshot.json`。同工作区不同实例各有自己的发现记录，却写同一快照；绑定到 A 的 `sca cell` 不会让下一次 `sca snapshot` 自动绑定 A。快照含 notebook 路径，核对路径可发现不同文件；两个窗口打开同一文件时，路径不等于实例。
- **具体场景**：一位同学用一个窗口查装配，另一个查零件。Agent 收到“修改刚选中的面”，如果混用窗口 B 的状态和窗口 A 的代码，可能理解错对象。
- **证据与状态**：[`_snapshot`](../../SimpleCADAPI/src/simplecadapi/editor/cli.py#L397-L406) 直接读共享磁盘文件；[`snapshot()`](../../SimpleCADAPI/src/simplecadapi/editor/server.py#L1672-L1709) 提供状态；[独立记录和共享写入](../../SimpleCADAPI/src/simplecadapi/editor/server.py#L1717-L1757)、[CLI 实例选择](../../SimpleCADAPI/src/simplecadapi/editor/cli.py#L501-L527) 确认两种读取口径。**设计限制，源码确认**；没有启动双实例或观察到实际误改。当前还有实例对应的 [HTTP 状态接口](../../SimpleCADAPI/src/simplecadapi/editor/server.py#L2345-L2346)，并非整个工程都无法区分实例。
- **最小验证**：同一工作区开 A/B，轮流切换文件或选择面，固定 `sca cell` 到 A，按顺序记录磁盘快照、A 的 HTTP 快照、实际目标，统计来源不一致和在一次显式路径核对后仍无法消歧的次数。
- **影响、研究价值与边界**：影响多窗协作中状态和意图的可靠性，可以只测编辑器实例与 Agent 读取协议，不必改变宿主上下文机制或 CAD 核心。对单实例是否值得改善尚无证据；实例内对应面的区分另见 [ED-01](editor-interaction.md#ed-01普通拾取写入-ql-时不绑定装配实例)。
