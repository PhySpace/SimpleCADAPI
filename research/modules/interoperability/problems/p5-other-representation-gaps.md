# P5：其他表示与转换问题（重放/缓存一致性、装配约束、特征依赖）

## 5.1 重放与缓存 B-Rep 的几何一致性（对应 F5）

### 原始建模意图

同一个 `.scadpkg`，既可能被 `materialize_definition` 直接物化（用缓存 B-Rep），也可能被 `replay_feature_graph`/翻译器重放（重新求值几何）。用户期望两条路径给出**同一几何**。

### 当前表示方式

- **缓存路径**：`read_part_body` 读 `solid_cache.body_ref` 的 OCCT B-Rep + `restore_topology_snapshot`（[`part_io.py#L102-L108`](../../../../SimpleCADAPI/src/simplecadapi/artifacts/part_io.py#L102-L108)）。
- **重放路径**：`replay_feature_graph` → `_execute_graph` 重新执行操作图（[`serializer.py#L4873-L4915`](../../../../SimpleCADAPI/src/simplecadapi/recording/serializer.py#L4873-L4915)），OCCT 重新求值。
- 二者靠 `interface_hashes.geometry`（`geometry_interface_fingerprint`，量化几何指纹）互相锚定；重放侧还有 `_validate_replayed_topology_roles` 校验拓扑角色。

### 信息丢失/降级环节

无信息丢失，是**潜在数值一致性**问题：同一模型的缓存几何与重放几何可能在浮点/拓扑顺序上有微小差异（OCCT 不同求值路径），可能影响 `interface_hashes`/指纹匹配或下游数值断言。第三阶段未对此做分段测量。

### 依据 / 影响 / 状态 / 路径

- 依据：[`assembly_io.py#L743-L817`](../../../../SimpleCADAPI/src/simplecadapi/artifacts/assembly_io.py#L743-L817)、[`geometry_interface.py#L284-L296`](../../../../SimpleCADAPI/src/simplecadapi/artifacts/geometry_interface.py#L284-L296)（指纹 memo）、[`serializer.py#L2878`](../../../../SimpleCADAPI/src/simplecadapi/recording/serializer.py#L2878)。
- 影响：可能影响「重放/翻译几何与缓存几何是否被视为同一实体」，进而影响稳定引用/连接器绑定/验证通过率。
- 状态：**架构事实已确认，差异量级待测**。
- 路径：做一个「缓存 vs 重放」体积/指纹对照，量化差异；必要时为翻译器/重放补充与缓存的几何一致性校验（如用 `topology_fingerprint` 比对）。

## 5.2 装配约束/耦合的跨平台原生性（对应 F6）

### 原始建模意图

用户用 `make_*_constraint_rassembly`（fixed/revolute/prismatic/gear/belt/rack_pinion）+ `solve_assembly_constraints` 定义装配 mates，期望在目标 CAD 里看到**原生装配约束**并可驱动。

### 当前表示方式

- `AssemblyDefinition.relations` 存约束（`connector_a`/`connector_b` + kind + settings），`solved_snapshot` 存求解后的 component placements + 约束报告（[`assembly_definition.py`](../../../../SimpleCADAPI/src/simplecadapi/artifacts/assembly_definition.py)、[`build/definition.py#L350-L372`](../../../../SimpleCADAPI/src/simplecadapi/build/definition.py#L350-L372)）。
- 跨平台：FreeCAD 声明约束 op `NATIVE`（有 `runtime/assemblies.py` + JointObject）；SolidWorks/Fusion 声明 `METADATA_ONLY`；STEP 把约束/接地/placement 编码为 JSON property（[`exporter/step.py#L44-L47`](../../../../SimpleCADAPI/src/simplecadapi/exporter/step.py#L44-L47)）。

### 信息丢失/降级环节

- SolidWorks/Fusion/STEP：约束关系**降级为元数据**，只转移**求解后的 placement**（`solved_snapshot`），不转移可求解的约束关系。下游拿到的是「摆好的刚体」，不是「可驱动的 mates」。
- FreeCAD：声明 NATIVE 但未真机验证（属 P3 的验证缺口）。

### 依据 / 影响 / 状态 / 路径

- 依据：[`solidworks_translator/capabilities.py#L80-L134`](../../../../SimpleCADAPI/src/simplecadapi/translator/solidworks_translator/capabilities.py#L80-L134)、[`fusion360_translator/capabilities.py#L78-L118`](../../../../SimpleCADAPI/src/simplecadapi/translator/fusion360_translator/capabilities.py#L78-L118)、[`step.py#L44-L47`](../../../../SimpleCADAPI/src/simplecadapi/exporter/step.py#L44-L47)。
- 影响：跨平台装配「二次驱动」能力缺失（SW/Fusion/STEP）。
- 状态：能力声明已确认；FreeCAD 原生性待验证。
- 路径：为 SolidWorks/Fusion 补约束的原生映射（Mate/Joint），或显式把「仅转移 placement」作为交付契约标注；不要用元数据保留冒充原生求解。

## 5.3 特征依赖关系（参考 CADIR 论文边界）

### 原始建模意图

交付物应保留「特征之间的依赖关系」，使目标 CAD 能按正确顺序重建并在改参时正确重算。

### 当前表示方式

- 操作图天然是有向无环图（`OperationGraph.is_dag` / `topological_order`），依赖关系完整（[`graph.hpp`](../../../../SimpleCADAPI/src/cpp/include/scad/reactive/graph.hpp)）。
- 翻译侧 `build_product_graph_view` 按定义依赖顺序合并多定义图（[`product_graph.py#L71-L152`](../../../../SimpleCADAPI/src/simplecadapi/translator/product_graph.py#L71-L152)）。
- 但**复合特征（P1）与草图（P2）的依赖被降级**：阵列展开后依赖变成「N 个变换 + 一次多工具布尔」；草图约束降到元数据后，约束之间的依赖不复存在。

### 信息丢失/降级环节

依赖图本身在**低层 op 之间**完整；丢失的是**高层特征之间的依赖**（阵列→布尔、草图约束→草图几何），因为高层特征在记录层/翻译层被降级了。

### 依据 / 影响 / 状态 / 路径

- 依据：同 P1/P2。
- 影响：目标 CAD 里特征树粒度偏细（逐 op）或偏粗（死几何），高层「改孔数→孔→圆角」的依赖链不可表达。
- 状态：与 P1/P2 同源，是 P1/P2 的「依赖视角」。
- 路径：随 P1/P2 的记录层高层特征保留一起解决；本项作为 P1/P2 的验收维度（「依赖是否可表达」），不单独立项。

### 论文边界

README 将仓库标为 [CADIR 论文](https://arxiv.org/abs/2608.00891)（标题提出「跨后端可编辑中间表示」）的研究工件。本轮与前轮一致：**论文原文网络不可达，未读取**。不据 README/标题推断论文的覆盖率、后端实测结论或哪些功能未公开；上文结论均为对本地 checkout 源码与能力声明的独立证据，与论文能力区分。
