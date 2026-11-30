# 机制：拾取写回、QL、稳定引用与 Agent 协作

## 1. 两条写回路径

编辑器里「拾取」最终要变成 notebook 里可执行的代码，分两条路径：

| 路径 | 触发 | 写出内容 | 状态 |
| --- | --- | --- | --- |
| **普通拾取**（代码模式默认） | 点击 → `selection.set` | 几何 QL（`scad.ql.<kind>().where(and_(…)).exactly(1)`），组件写成 `repr(node_id)` 字符串 | 活跃 |
| **特征选择**（手工建模） | 操作槽点击 | 优先 `scad.ref` 稳定引用，否则 tag+几何 QL | `MANUAL_MODE = false`，默认关闭 |

## 2. 普通拾取：从点击到 QL cell

前端 `App.handlePick`（[App.tsx:570–615](../../../../SimpleCADAPI/editor-web/src/App.tsx#L570-L615)）：

1. 把 `PickResult` 转成 `SelectionItem{ key: nodeId::entityId, kind, nodeId, entityId, definitionId, properties, geometry, tags }`。
2. 预览的实体无属性：`needsDetails` 为真时置 `pending` 并发 `entity.info`（WS 命令），服务端 `kernel.entity_info(entity_id)` 广播 `entity.info` 回来。
3. 选中的实体变多（Ctrl/Cmd 追加），写回 effect 等所有 `pending` 清空后（40 ms 防抖）发 `selection.set`，600 ms 后截图 `postViewport`（[App.tsx:652–670](../../../../SimpleCADAPI/editor-web/src/App.tsx#L652-L670)）。

服务端 `dispatch_command` 收到 `selection.set` → `_set_selection`（[server.py:1587–1627](../../../../SimpleCADAPI/src/simplecadapi/editor/server.py#L1587-L1627)）→ `selection_cell_code` 生成 cell，找/建 `# ---- selection ----` cell，`emit notebook.cells` + `emit selection`，写快照，`_write_selection` 把代码 `put_cell` 进 kernel（合并写：只落最新一次选择）。

`selection_cell_code`（[selection.py:84–111](../../../../SimpleCADAPI/src/simplecadapi/editor/selection.py#L84-L111)）：
- `face/edge/solid/vertex`：`selector_expression` 用 `geom.type`、`geom.center.{xyz}`（±0.1 mm）、`geom.area/length/volume`（±1%）拼 `scad.ql.prop` 条件，`.exactly(1)`。
- `component`：`repr(str(node_id))`，即节点路径字符串，**不是** QL 也**不是** ElementRef。
- 每条前面有 `# <kind> (of <definition_id>, node <node_id>)` 注释，`selected_item = [...]` 汇总。

## 3. 为什么是「几何位置」而非「身份」

`selection.py` 模块 docstring 自述：选择器表达「几何在哪」，不是「它曾是哪个 id」，这样模型被编辑、实体位置不变时仍能选到。代价正是 ED-01 与对称碰撞（见 [findings.md](../findings.md)）。

`entity_info`（[preview.py:521–612](../../../../SimpleCADAPI/src/simplecadapi/scene/preview.py#L521-L612)）返回 `properties/geometry/tags`，但**不含 `source`**（特征图链接），且坐标是实体在 solid 局部系的毫米值——这与「QL 在定义级解析」一致。

## 4. 稳定引用 ElementRef（仅特征路径）

`selection_recipe`（[features.py:1028–1066](../../../../SimpleCADAPI/src/simplecadapi/editor/features.py#L1028-L1066)）：当拾取项带 `ref` 记录时写 `scad.ref.face/edge/vertex(feature, op, role=…, occurrence=…)`；否则回退「tag 优先、几何兜底」的 QL。`ElementRef` 锚定**生成该实体的特征/操作**，用拓扑历史解析，可报告 `ok/split/merged/lost`（[ref.py:140–372](../../../../SimpleCADAPI/src/simplecadapi/ref.py#L140-L372)、[element_ref 历史测试](../../../../SimpleCADAPI/test/test_element_ref_history.py)）。

关键区分：`ElementRef` 的 `occurrence` 是「同名 op 的第几个」——特征历史里的出现次序，**不是装配实例 occurrence**；`_FACTORY` 里只有 `face/edge/solid/vertex`，没有 `component`。所以稳定引用同样不绑定装配实例。

## 5. Agent 协作面

编辑器把人「看到/选到」的东西转成 Agent 可读的数据：

| 端点 / 命令 | 用途 |
| --- | --- |
| `GET /api/studio/selected` | Agent 读当前视口选区（`{selected, notebook}`） |
| `POST /api/studio/select` | 前端上报视口选区 |
| `POST /api/studio/viewport` | 前端上报视口 PNG（选区变化时） |
| `GET /api/snapshot` | 选区（QL cell 源码）+ cell 状态 + 视口图路径 + 参数 + `partial` + `tag_splits` |
| `GET /api/preview/latest` | 最新完整预览字节 |
| `GET /api/package/latest` | 最近一次导出生成的 `.scadpkg` 字节 |

实现：`snapshot()`（[server.py:1672–1708](../../../../SimpleCADAPI/src/simplecadapi/editor/server.py#L1672-L1708)）、`studio_select/viewport_image/studio_selected`（[server.py:2327–2351](../../../../SimpleCADAPI/src/simplecadapi/editor/server.py#L2327-L2351)）。选区 cell 自动保存进 notebook，Agent 直接读文件；`sca snapshot` 是同一数据的 CLI 出口。

## 6. 与改参/重算的关系

`selection.set`、`param.set`、`export.request` 是不同命令（[server.py:1333–1347](../../../../SimpleCADAPI/src/simplecadapi/editor/server.py#L1333-L1347)）。改参（`param.set`）走本地覆盖 + 重跑声明 cell，预览随之更新；未提交（`param.commit`）时 `sca run` 不拾取滑块值。选择写回是「追加/改写一个 cell」，不触发几何重算（写的是 QL 查询，只在被下游特征消费时才算几何）。

## 7. 测试覆盖

- 选择代码生成：`test_editor.py`（1657 行）覆盖 `selection_cell_code`/`selector_*` 与 `_set_selection` 的服务端行为。
- 场景属性：`test_scene_preview.py:163–207` 覆盖预览属性，**非**「重复实例回写」测试（ED-01 的最小验证仍缺）。
- 前端：`lib/selection.ts` 的 `variableNames`/`selectionPayload` 由 `preview.test.ts` 等覆盖，但端到端「点击→写回→消费」未在浏览器自动化里验证。

## 8. ED-01 的精确定位

普通拾取写回的根因链：`entityId` 定义级（`entity/<definition>/face/<topo>`）→ `selector_expression` 只用几何（中心在局部系）→ 实例信息仅存在于 `node_id`（`node/<root>/<component_id>/…`）且只写入 `# (…, node <node_id>)` 注释。两个同定义实例的对应面共享 `entityId` 与局部属性，`.exactly(1)` 会在装配上解析出两个、失败；能读注释的 Agent 仍有线索，但下游只消费 `selected_item` 可执行值的程序无法区分。详见 [findings.md](../findings.md)。
