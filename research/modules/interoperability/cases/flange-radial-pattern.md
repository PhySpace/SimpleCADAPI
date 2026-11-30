# 案例：孔阵参数在录制图中被展开（IR-01 调用链）

## 场景

法兰盘示例（`examples/flange_plate/flange_plate.py`）用 `scad.var` 声明 `BOLT_COUNT`，传给径向孔阵 `radial_pattern_rsolidlist`，想交付给供应商后「像改 `flange_od` 一样把孔数 8 改成 6」。第三阶段实测原样八孔 notebook 的 Feature Graph 有 1 个平移、7 个旋转，无阵列节点，表达式列表也没有 `bolt_count`（见 [`../../opportunities/interoperability.md#ir-01`](../../../opportunities/interoperability.md)）。

## 调用链

1. **示例参数**：`BOLT_COUNT` 是 `scad.var`，传给孔阵时显式转 `int`（[`examples/flange_plate/flange_plate.py#L156-L168`](../../../../SimpleCADAPI/examples/flange_plate/flange_plate.py#L156-L168)）。
2. **Python 绑定**：`radial_pattern_rsolidlist(shape, center, axis, count, total_rotation_angle)` → `bind_ops_features.cpp#L794-L802`，`count` 是 `Count`（离散标量）、`total_rotation_angle` 是 `Angle`。
3. **原生实现**（[`src/cpp/src/ops/features/patterns.cpp#L68-L109`](../../../../SimpleCADAPI/src/cpp/src/ops/features/patterns.cpp#L68-L109)）——**关键**：

```cpp
const bool in_session = recording_session_active();
for (int i = 0; i < count; ++i) {
  // A session records every copy; its first is a (zero) move of its own, not the input.
  copies.push_back(in_session && i == 0 ? translate_shape(shape, scalar3(0,0,0))
                                        : rotate_shape(shape, Scalar(step * i), axis, center));
}
...
if (!in_session) {
  FeatureRecord rec("radial_pattern");
  rec.param("count", Value(count)).param("total_rotation_angle", Value(total));
  record_operation(...);
}
```

- **会话内（录制）**：`count` 个副本被展开成逐副本的 `translate_shape`（第 1 个）与 `rotate_shape`（`step*i`，第 2..N 个）。`count` 与 `total_rotation_angle` 以**求值后常量** `step*i` 进入各节点，**不写**任何 `count` 表达式或单一阵列节点。
- **会话外（非录制）**：才 `record_operation` 成单条 `radial_pattern`（带 `count`/`total_rotation_angle` 参数）。

4. **意图痕迹**（`patterns.cpp#L13-L21`）：每个副本被 `mark_pattern_member` 打上 `solid.pattern.radial` tag 与 `geo.pattern={type:"radial", index:i+1}` 元数据。所以图里**有**「这些是阵列成员」的痕迹，但**没有**「孔数 N、总转角」这个可编辑参数。

## 翻译侧后果

FreeCAD/SolidWorks/Fusion 都读的是「展开后的图」（`read_product_package_translation_units` → 特征图的 `graph`）。FreeCAD 的 `TransformEmitterMixin` 把 `make_translate_rshape`/`make_rotate_rshape` 折叠/生成 `App::Link`（[`emitters/transforms.py#L50-L123`](../../../../SimpleCADAPI/src/simplecadapi/translator/freecad_translator/emitters/transforms.py#L50-L123)）；三个后端都没有 `PatternEmitterMixin`。因此**没有任何后端能把孔阵重建为原生阵列特征**（FreeCAD 的 `Draft::PolarArray`/`PartDesign::PolarPattern`、SolidWorks 的 Circular Pattern、Fusion 的 CircularPattern 都不会被生成），只能得到 N 个独立的变换/Link。

## 结论与边界

- **确认的功能缺口**：此示例的图中未保留「孔数」这个编辑语义；阵列被展开为逐副本操作。这与第三阶段实测一致。
- **边界**：不表示「改不了」——上一轮 notebook 执行已实测 8→6 成功（改的是源参数重跑）；也不断言任何后端都绝无可能从几何或源码推断出阵列。缺口落在「记录层把阵列展开、翻译层无阵列节点可映射」这条链上。
- 相关历史：[`examples/SDK_DEFECTS.md#L49-L59`](../../../../SimpleCADAPI/examples/SDK_DEFECTS.md#L49-L59)（历史文档，以本 commit 原生实现为准）。
