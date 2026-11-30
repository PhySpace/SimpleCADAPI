# 案例：从需求到改参、展示和导出的法兰盘

本例追踪仓库自带的 [flange_plate.py](../../SimpleCADAPI/examples/flange_plate/flange_plate.py)。Agent 如何编写与浏览器如何展示来自文档和源码；本轮实跑的是现有安装版的 headless 生成、缓存与导出（见[运行记录](../progress/research-log.md)）。

## 1. 从需求写成可编辑模型

对“做一个有凸台、中心通孔、等角螺栓孔和圆角的法兰盘”，外部 Agent 按 [单件建模 Skill](../../SimpleCADAPI/docs/skill/references/workflows/single-part-modeling.md#L95-L129) 明确尺寸、坐标基准、特征次序和验收，再把参数和特征写成 marimo `.py`。此案例使用仓库现有源码，不是本轮调用大模型新生成的结果；如需看历史 Agent 实际如何加载 Skill，可参考 U 形电机支架的[会话记录](../../SimpleCADAPI/examples/u_link_motor_mount/session_transcript.md#L111-L120)，其中展示的是当时版本的 Skill。

| 源码阶段 | 输入 → 输出 |
| --- | --- |
| [文件头与基准](../../SimpleCADAPI/examples/flange_plate/flange_plate.py#L1-L30) | notebook `id = "flange-plate"`；以轴线与盘底交点为原点、+Z 朝凸台。 |
| [参数与可行性](../../SimpleCADAPI/examples/flange_plate/flange_plate.py#L50-L121) | `scad.var` 声明具名尺寸；例如默认孔数 8、孔径 11 mm、节圆直径 84.5 mm。约束 cell 检查孔壁、相切和凸台空间。 |
| [基体与切孔](../../SimpleCADAPI/examples/flange_plate/flange_plate.py#L124-L168) | 圆柱底盘 → `union_rsolid` 加凸台 → `cut_rsolid` 开中心孔 → `radial_pattern_rsolidlist` 复制孔刀并切除。 |
| [选边、倒圆与成品](../../SimpleCADAPI/examples/flange_plate/flange_plate.py#L171-L218) | QL 用圆边的长度和高度选根部 1 条、盘缘 2 条；`.exactly(n)` 显式检查数量，`fillet_rsolid` 生成带标签的面；最后把一个 Solid 包为 `Part(part_id="flange-plate", ...)`。 |

`run_notebook` 由 marimo 按读写依赖执行这些 cell；`make_cylinder_rsolid` 是 Python API，经 [pybind11 绑定](../../SimpleCADAPI/src/cpp/bindings/python/bind_ops_geometry.cpp#L304) 调到 C++，底层使用 [OCCT 圆柱构造器](../../SimpleCADAPI/src/cpp/src/kernel/builders.cpp#L56)。特征运行还记录来源，不只是输出渲染模型。

## 2. 查看模型、选择和修改参数（源码路径）

在包含笔记本的工作区用 `sca edit flange_plate.py`。本地服务启动 notebook kernel，后端基于当前结果调用 [`live_preview`](../../SimpleCADAPI/src/simplecadapi/runtime/live.py#L294-L337)，把几何离散成浏览器可绘制的网格，保留与面、边、点的映射。人可以在 Web 编辑器里检查模型和拾取几何；这不会让浏览器接管 OCCT 建模。比如人选中盘缘并说“给这条边做倒角”，Agent 能从自动保存的选择 cell 或 `sca snapshot` 了解选中项；编辑器仍打开时，可用 `sca cell put` 通过同一编辑器运行并保存改动，而不是和它同时直接改 `.py`。见[协作 CLI](../../SimpleCADAPI/src/simplecadapi/editor/cli.py#L44-L78)、[拾取与写回数据流](../architecture/data-flow.md)。

编辑器参数操作与 `--set` **不同**：运行中的滑块更新由 [`param.set` 处理](../../SimpleCADAPI/src/simplecadapi/editor/server.py#L1456-L1574)，先写本地覆盖并运行声明 cell、更新下游和预览；用提交参数操作才将默认值写回 `.py`。未提交时，从另一个进程 `sca run` 不会自动拾取滑块状态。CLI 覆盖直接替代 Python binding；被覆盖的定义 cell 不执行，若该 cell 定义多个值，必须一起提供（[`_check_overrides`](../../SimpleCADAPI/src/simplecadapi/runtime/runner.py#L446-L473)）。

## 3. 无界面复现改参与交付（实际运行）

在空临时目录中复制 `flange_plate.py`，使用已装好 `sca` 的环境执行：

```bash
sca run flange_plate.py --out default.scadpkg
sca run flange_plate.py --set BOLT_COUNT=6 --set BOLT_D=11.0 --set BOLT_PCD=84.5 --out six.scadpkg
sca run flange_plate.py --set BOLT_COUNT=6 --set BOLT_D=11.0 --set BOLT_PCD=84.5 --out six_again.scadpkg
sca export six.scadpkg --output-dir .
```

运行时按产品 ID 找到最终 `Part`，投影成 `PartDefinition`，`--out` 把定义及其资料捕获为 `.scadpkg`。`sca export` 校验并读取 **产品包**，不再运行 `.py`；它默认写 AP242 STEP、STL、OBJ。SDK 示例还提供显式 `run_notebook → capture → exporter` 的 [export.py](../../SimpleCADAPI/examples/flange_plate/export.py#L18-L41)。

实测八孔与六孔分别为 17 面、15 面；六孔的最终体积更大（移除的材料更少），重复六孔参数后内容哈希不变，12 个 cell 从缓存恢复。三种导出均非空。几何数量与格式检查不是加工、强度或外部 CAD 往返验证。

## 4. 同一链路怎样扩展到装配

[四杆机构装配](../../SimpleCADAPI/examples/four_bar_linkage/four_bar_linkage.py#L62-L91) 用 `scad.use` 对一个连杆 notebook 赋不同 ID、不同 `CENTER_DISTANCE`；[U 形支架装配](../../SimpleCADAPI/examples/u_link_motor_mount/u_link_motor_mount.py#L27-L70) 则组合两个子零件、加入固定约束并求解。装配结果仍可走同一套预览、捕获和导出路径；本轮未运行它们。
