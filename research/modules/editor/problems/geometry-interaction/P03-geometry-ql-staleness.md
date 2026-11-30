# P03：几何 QL 在参数变更后失效，与稳定引用的边界

- **类别**：几何交互
- **关联**：F-04 的「时间稳定性」维度、公共文档[开放问题「拓扑引用与历史传播」](../../../../progress/open-questions.md)
- **验证状态**：无头 SDK 实测确认（`probes/round2-headless.py` T4）

## 1. 现有机制

普通拾取写回的是**几何位置 QL**（见 [P02](P02-ql-tolerance-collision.md)），`selection.py` 模块 docstring 自述：选择器表达「几何在哪，不是哪个 id」，所以「模型被编辑、位置不变时仍能选到」。反过来，**位置一变就选不到**。

稳定引用 `ElementRef`（`scad.ref`）才是「跨改模续用」的机制，但它只用于默认关闭的手工建模特征选择，且锚定特征历史、不锚定实例（见 [P01](P01-assembly-instance-selection.md)）。

## 2. 源码依据

- docstring 明确「they keep selecting it while the model is edited, as long as it stays put」（[selection.py:16-17](../../../../../SimpleCADAPI/src/simplecadapi/editor/selection.py#L16-L17)）。
- `ElementRef` 走 `TopoDelta` 历史，可报告 `ok/split/merged/lost`（[element_ref.py:1-28](../../../../../SimpleCADAPI/src/simplecadapi/topology/element_ref.py#L1-L28)）。
- 稳定引用设计见 [stable-refs-design.md](../../../../../SimpleCADAPI/design-docs/stable-refs-design.md)。

## 3. 触发场景

用户点中盘缘，Agent 依 `selected_edge` 写倒角。用户再改孔数/尺寸，盘缘几何移动或尺寸变化，原 `selected_edge` 的几何 QL 失效，`.exactly(1)` 报 0 或多个。

## 4. 实际表现（无头实测）

`probes/round2-headless.py` T4，对 `box(10,10,10)` 某面生成 QL，改参后重解析：

```
height 10->12（面移动 z 5->6）      -> ERR: expected exactly 1 face(s), got 0
width  10->10.2（面积+2%，中心不变） -> 1 face（仍在 ±1% 面积窗口边界内）
```

完整错误（height 变更）：

```
What happened: QL selector expected exactly 1 face(s), got 0
Measurements: matched_count: 0, candidate_count: 6, expected_count: 1
```

即：改参使面移动出 0.1mm/1% 窗口后，几何 QL 解析出 0；改参幅度在窗口内则仍命中。

## 5. 验证状态

- ✅ 面移动出窗口 → got 0（height 变更）。
- ✅ 面移动在窗口内 → 仍命中 1（width 变更）。
- ❌ 未测「拓扑变化」（孔数变化导致面分裂/合并）下几何 QL 与 ElementRef 的对比——那是 P01/P03 与稳定引用设计的更深交叉，需真实 notebook + 改参复现。

**问题定性**：这是几何 QL 的**声明性取舍**（docstring 已写），不是隐藏缺陷。真正的问题是：编辑器默认路径（普通拾取）**没有**提供「跨改模稳定」的选项，用户/Agent 若要稳定引用只能走关闭的手工建模或手写 `scad.ref`。

## 6. 初步改善思路（不实施）

1. **降级链**：普通拾取写回时，若实体在记录图内且有 `topo_ref`，优先写 `scad.ref`；否则回退几何 QL。让「稳定引用」成为默认而非手工建模专属。
2. **失效可见化**：选区失效时在 Inspector 显示「该选区在改参后已失效/已分裂」，引导用户用 `scad.ref` 重选。
3. **混合查询**：几何 QL 作 guard，`scad.ref` 作主判据，二者结合（`features.selection_recipe` 已有「tag 优先、几何兜底」的先例）。

## 7. 图形学相关知识

- 参数化建模的**拓扑历史**（TopoDelta：保留/生成/修改/删除）与**拓扑命名**：稳定引用本质是拓扑命名问题，几何查询本质是几何指纹问题。
- B-Rep 拓扑事件：分裂（cut 穿过面）、合并（fuse 并面）、删除（面被移除）——对应 `ElementRef` 的 `split/merged/lost`。

## 8. 实现难度与验收指标

- **难度**：中（需把 `scad.ref` 接入普通拾取路径，涉及记录图可用性判断）。
- **验收**：真实法兰 notebook，点中盘缘写回；改孔数后：
  1. 几何 QL 路径：观察 `got 0` 或 `got N`（基线）；
  2. 稳定引用路径：盘缘仍 `ok`（或明确 `split/lost` 并给出候选）；
  3. 选区失效时 UI 有可读提示。
