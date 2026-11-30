# P02：几何 QL 固定 ±0.1mm 容差导致亚毫米对称面冲突

- **类别**：几何交互
- **合流自**：F-04（[findings.md](../../findings.md)）
- **验证状态**：无头 SDK 实测确认（`probes/round2-headless.py` T3）

## 1. 现有机制

`selector_conditions`（[selection.py:43-72](../../../../../SimpleCADAPI/src/simplecadapi/editor/selection.py#L43-L72)）把实体几何量转成 QL 条件：`geom.center.{xyz}` 用 `±0.1mm` 窗口（`_POSITION_TOLERANCE`），`geom.area/length/volume` 用 `±1%` 相对窗口（`_RELATIVE_TOLERANCE`），再加 `geom.type`。容差是**固定绝对值**，不随模型尺度缩放。

## 2. 源码依据

- 固定常量 `_POSITION_TOLERANCE = 0.1`、`_RELATIVE_TOLERANCE = 0.01`（[selection.py:43-44](../../../../../SimpleCADAPI/src/simplecadapi/editor/selection.py#L43-L44)）。
- 中心条件 `>= center - 0.1 && <= center + 0.1`（[selection.py:62-65](../../../../../SimpleCADAPI/src/simplecadapi/editor/selection.py#L62-L65)）。
- 尺寸条件 `>= size*0.99 && <= size*1.01`（[selection.py:66-71](../../../../../SimpleCADAPI/src/simplecadapi/editor/selection.py#L66-L71)）。

## 3. 触发场景

对称/镜像的小尺寸几何：两个同类型、同面积、中心仅差不到 0.1mm 的面（亚毫米薄片、精密小件、对称微特征）。QL 用固定 0.1mm 窗口无法区分它们。

## 4. 实际表现（无头实测）

`probes/round2-headless.py` T3，对 `make_box_rsolid(width, 10, 10)` 的 +X 面生成 QL 再解析：

```
box width=10.0 : +X face QL -> 1 face
box width=0.1  : +X face QL -> 1 face（边界）
box width=0.05 : +X face QL -> ERR: expected exactly 1 face(s), got 2
```

完整错误（width=0.05）：

```
What happened: QL selector expected exactly 1 face(s), got 2
Measurements: matched_count: 2, candidate_count: 6, expected_count: 1
```

即：±X 两面中心距 0.05mm，都落在 0.1mm 窗口内，`.exactly(1)` 解析出 2 个而失败。

## 5. 验证状态

- ✅ 亚毫米对称面冲突复现（width=0.05 → got 2）。
- ✅ 正常尺度（10mm）不冲突。
- ❌ 未测「大面积但中心极近」的其它对称形态（同心圆柱面、镜像曲面）；未测 bspline 面（实际也会带 center/area 条件，F-04 早先「bspline 只按 type」的猜测**不成立**，本轮已更正）。

**问题定性**：设计取舍（固定容差换取「位置不变就能选到」），但在**跨尺度**场景下退化为可观察缺陷——同一个 0.1mm 对 1m 件和 1mm 件意义完全不同。

## 6. 初步改善思路（不实施）

1. **尺度相对化**：把 `_POSITION_TOLERANCE` 改为「模型包围盒对角线 × 小比例」或按被选实体自身尺寸缩放。
2. **补充判别量**：面加 `geom.normal`（法向）条件（镜像面法向相反，可区分）；边加端点/方向。
3. **冲突回退**：`.exactly(1)` 失败时，回退用 `ElementRef`/`scad.ref` 稳定引用（若在记录图内），或至少把冲突作为可读诊断而不是裸报错。

## 7. 图形学相关知识

- 几何查询的**判别力**与**尺度**关系：固定绝对容差在跨尺度下失效（数值精度/公差分析）。
- 面/边特征：中心 + 面积/长度 + 类型是弱指纹；法向、主曲率、边界拓扑是更强指纹。
- 对称性与退化：镜像/旋转对称几何使「几何位置」不再是单射。

## 8. 实现难度与验收指标

- **难度**：低（改 `selection.py` 纯 Python，或补一条法向条件）。
- **验收**：构造一对称亚毫米件 + 一正常件，分别拾取对称面，写回 QL 均能 `exactly(1)` 唯一解析；跨尺度（1mm、1000mm）行为一致。
