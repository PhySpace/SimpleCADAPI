# P4：下游特征（圆角/倒角）的拓扑匹配与稳定性

## 原始建模意图

用户对某条边倒圆角/倒角（`make_fillet_rsolid`/`make_chamfer_rsolid`），然后修改**上游**参数（如孔径、孔数、拉伸高度）使拓扑变化，期望圆角/倒角仍作用于**原本那条边**。

## 当前表示方式

圆角/倒角的选择以三种形态记录在 `params` 里：`selected_edge_node_ids`（选择节点引用）、`selected_edges`（带 `topo_id` 的拓扑引用）、`selected_edge_indices`（原始索引）。解析是一个**多级回退**：

- **重放侧**（[`recording/serializer.py#L2096-L2159`](../../../../SimpleCADAPI/src/simplecadapi/recording/serializer.py#L2096-L2159)）`_resolve_feature_selection` 的优先级：
  1. `selected_edge_node_ids` → 从选择节点输出取实体（最稳）；
  2. `selection_query`（`geo_selector`）→ QL 选择器在 scope 上解析；
  3. `selected_edges`（topo refs）→ `_resolve_edges_from_refs` 按 `topo_id` 匹配；
  4. `selected_edge_indices` → `_resolve_edges_from_indices` 按原始索引；
  5. `selected_edges` → `_resolve_edges_from_selector_hints` 按几何提示。
- **翻译侧（FreeCAD）**（[`emitters/booleans.py#L132-L150`](../../../../SimpleCADAPI/src/simplecadapi/translator/freecad_translator/emitters/booleans.py#L132-L150)）：`Edges = [(idx+1, r, r) for idx in _selected_indices_from_nodes(selected_edge_node_ids, selected_edge_indices, shape, 'edge')]`。`_selected_indices_from_nodes`（[`runtime/selections.py#L780-L806`](../../../../SimpleCADAPI/src/simplecadapi/translator/freecad_translator/runtime/selections.py#L780-L806)）从 `GRAPH_SELECTIONS` 取 `geo_selector`，用 **GSM 几何签名匹配**（[`translator/geometry_signature.py`](../../../../SimpleCADAPI/src/simplecadapi/translator/geometry_signature.py) 的打分 + [`runtime/selections.py`](../../../../SimpleCADAPI/src/simplecadapi/translator/freecad_translator/runtime/selections.py) 的碎片边合并/合并边选择器）**在当前形状上重解析成索引**，再落到 FreeCAD `Edges`（1-based 边名）。

## 信息在哪一环节有边界风险

机制本身已相当健壮（不是纯索引）。剩余边界风险集中在**真正拓扑变化**：

1. **边被分割/合并/删除**：GSM 有碎片边合并（`_fragmented_edge_indices`/`_combined_edge_matches`）与合并边选择器（`_merged_selector_group_candidate`）兜底，但仅在边类型为 LINE/CIRCLE 且端点/几何能拼接时；相切边、被新特征彻底删除的边、几何签名改变（如上游圆角改了这条边自身）时，匹配可能失败或歧义（`_gsm_select` 对歧义/不匹配抛 `RuntimeError`）。
2. **几何签名漂移**：GSM 靠 bbox/类型/长度/面积/中心/法线/端点打分，若上游改参使目标边的几何明显变化（孔径变化不直接改圆角边，但孔数变化会重排/重算边序与相邻边），可能出现「最佳候选」不是原边。
3. **FreeCAD `Edges` 1-based 命名**：即使 `_selected_indices_from_nodes` 返回正确索引，FreeCAD 的 `Part::Fillet.Edges` 用的是 FreeCAD 自身边名（`Edge1`…），与 OCC 的 `_iter_edges()` 顺序未必一致——这是翻译侧的最后一段「按索引绑定」，在形状重算后可能漂移（需真机确认 FreeCAD 边名是否随 OCC 顺序稳定）。
4. **索引回退路径**：当选择没有 `selected_edge_node_ids`（建模代码用裸索引选边而非 QL/select 节点）时，只剩原始 `selected_edge_indices`，拓扑一变必然漂移。

## 源码依据

- 重放解析优先级：[`serializer.py#L2096-L2159`](../../../../SimpleCADAPI/src/simplecadapi/recording/serializer.py#L2096-L2159)、`#L2031-L2076`（refs/indices 解析）、`#L1993-L2029`（selector hints）。
- FreeCAD 边重选 + GSM：[`emitters/booleans.py#L132-L150`](../../../../SimpleCADAPI/src/simplecadapi/translator/freecad_translator/emitters/booleans.py#L132-L150)、[`runtime/selections.py#L780-L806`](../../../../SimpleCADAPI/src/simplecadapi/translator/freecad_translator/runtime/selections.py#L780-L806)、[`geometry_signature.py`](../../../../SimpleCADAPI/src/simplecadapi/translator/geometry_signature.py)。
- 稳定引用（SDK 自带，独立于本问题但同源）：[`design-docs/stable-refs-design.md`](../../../../SimpleCADAPI/design-docs/stable-refs-design.md)、[`test/test_element_ref_history.py`](../../../../SimpleCADAPI/test/test_element_ref_history.py)。

## 实际影响及验证状态

- **边界风险（机制已静态确认，健壮性待最小对照）**：当前实现「比纯索引强」（有 GSM 重解析），但「改上游参数使边分裂/合并/删除」时是否仍命中原边，未经真机验证。
- 与 IR-01/P1 的下游跟随直接相关：阵列孔数变化会改变边的数量与顺序，若下游圆角以裸索引选边，必然漂移；以 select 节点 + GSM 选边，则取决于几何签名是否保持。

## 初步改善路径

- **记录层**：推广稳定引用（`ElementRef`/QL 选择器）作为圆角/倒角的默认选择路径，减少裸索引回退；对裸索引选择在录制时补记几何签名。
- **翻译层**：GSM 失配时**显式失败或标注**（`GRAPH_LIMITATIONS`/`_mark_emulated_translation`），而不是静默绑定到错误的 `Edges`；对 FreeCAD `Edges` 边名与 OCC 顺序不一致的问题做真机核对，必要时改用几何名（`Edge1`）重映射。
- **验证**：用「草图 → 拉伸 → 孔 → 圆角」模型，改孔径/孔数/拉伸高度，检查圆角是否仍落在原边、是否报错/歧义。

## 涉及的数据结构和转换模块

- `recording/serializer.py`（`_resolve_feature_selection` + 各 `_resolve_*`）、`recording/graph.py`（选择节点）。
- `translator/geometry_signature.py`（GSM）、`freecad_translator/{emitters/booleans.py, runtime/selections.py}`、SolidWorks/Fusion 的 `emitters/selections.py` + `runtime/selections.py`。
- 稳定引用：[`ref.py`](../../../../SimpleCADAPI/src/simplecadapi/ref.py)、[`topology/element_ref.py`](../../../../SimpleCADAPI/src/simplecadapi/topology/element_ref.py)。

## 实现难度及风险

- 中。风险在「GSM 失配的判定阈值」（太松误绑定、太严误报错）与「FreeCAD/SolidWorks/Fusion 边名语义差异」。

## 评价指标与验收方法

1. 改上游参数后，圆角/倒角**仍落在原目标边**（用几何中心/端点/相邻面判断）的成功率。
2. 拓扑变化（边分裂/合并/删除）时的行为：正确重解析、显式报错、还是静默错绑。
3. 三个后端各自的边名/索引语义差异是否被正确桥接。
4. 与 P1 的阵列改孔数用例联动：孔数变化后下游圆角是否跟随。
