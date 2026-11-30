# 几何处理：已有防线与暂不立项的范围

本轮没有定位到可以单独立项的曲线曲面、布尔或网格内核缺陷，也没有新的性能瓶颈测量。代表性证据如下：

| 检查面 | 当前证据 | 结论范围 |
| --- | --- | --- |
| 布尔、圆角和有效性 | [Issue #88](https://github.com/PhySpace/SimpleCADAPI/issues/88) 曾报告同域面拆分干扰圆角。现 baseline 版本的[变更](../../SimpleCADAPI/CHANGELOG.md#L47-L53)默认清理 cut/intersect，清理失败保留原结果；[圆角检查](../../SimpleCADAPI/src/cpp/src/ops/features/blend_diagnosis.cpp#L517-L529)针对有效输入拒绝无效输出。 | 不将历史复现当现行缺陷。法兰盘 25 孔暴露的是[需求预检与诊断](modeling-validation.md)，不是已证实的 OCCT 运算错误。 |
| B-Rep 往返与浮点边界 | [Issue #87](https://github.com/PhySpace/SimpleCADAPI/issues/87) 在 2.2.7 报告指纹量化错位；[当前版本说明](../../SimpleCADAPI/CHANGELOG.md#L58-L59)记录抗噪量化修复，并明确旧拓扑快照可能不兼容。 | 先区分老产物迁移与当前数值稳定性，没有重跑原附件，不能宣称所有边界都已验证。 |
| 曲面离散与索引 | [`mesh.cpp`](../../SimpleCADAPI/src/cpp/src/io/mesh.cpp#L32-L113)在副本上调用 OCCT 网格化，项目管理容差、坐标/绕序、法线和 B-Rep 面映射；[原生测试](../../SimpleCADAPI/src/cpp/tests/python/test_io_mesh.py#L64-L87)包含离散误差和输入不变性。编辑器另已有 LOD 和 BVH，见[交互笔记](editor-interaction.md)。 | 不把三角化误差直接归为项目自研算法缺陷。若后续确需定位大模型慢处，应先拆测 OCCT 三角化、数组打包/传输、浏览器上传与拾取，分别对照三角形数和误差。 |
| 曲线曲面与查询 | 本轮核对[曲面编辑测试](../../SimpleCADAPI/test/test_surface_editing.py#L51-L79)及 [QL 解析入口](../../SimpleCADAPI/src/cpp/src/ql/resolve.cpp#L105-L175)，只用来确认能力和归属，未做高曲率、近退化几何或复杂查询压测。 | 暂无直接证据，不为了覆盖模块硬写候选。 |

源码与测试阅读不等同于执行这些测试；更多边界见[调研日志](../progress/research-log.md)。
