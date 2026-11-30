# 尚待验证的问题

第一轮留下的方向与第三阶段验证结果如下。已记录的候选和最小验证方法集中在[候选问题索引](../opportunities/README.md)；以下不另起重复的问题编号，也不代表已选题。

| 可继续看的模块 | 现在已知什么 | 尚待验证及价值 |
| --- | --- | --- |
| 拓扑引用与历史传播 | 项目通过 QL、标签和 `ElementRef` 区分“满足条件的边/面”和“某次特征生成的边/面”；设计文档承认分裂、合并和引用丢失。 | 实际参数跨过拓扑变化（孔数变化、边相切）时，哪些引用能续用、哪些必须提示用户？适合图形学课程：可直接关联 B-Rep 拓扑、几何事件和拾取对象。入口：[稳定引用设计](../../SimpleCADAPI/design-docs/stable-refs-design.md)、[引用回归测试](../../SimpleCADAPI/test/test_element_ref_history.py)。 |
| Notebook runtime 缓存 | 小法兰示例确认部分 cell 可以复用；单元依赖、输入摘要、跨 notebook 子依赖共同影响执行。 | 大装配编辑后耗时主要在几何、摘要、序列化、网格还是传输？脚本/子零件变化和多种参数值下命中率如何？这些需要分段测量，而不是套用 README 的历史延迟数字。入口：[模块关系](../architecture/module-relationships.md)、[运行时测试](../../SimpleCADAPI/test/test_notebook_runtime.py)。 |
| 预览网格与浏览器拾取 | 浏览器拿的是派生网格与实体映射，不是 B-Rep 内核。 | 未实测复杂模型的 LOD 加载切换、选择一致性及交互延迟；这是可把三角化、空间索引和拓扑选取串起来的图形学切入点。入口：[数据流](../architecture/data-flow.md)、[LOD 测试](../../SimpleCADAPI/test/test_preview_lod.py)。 |
| 导出及重建边界 | 小示例导出可生成 AP242 和网格；代码来源、交换文件和产品包不是同一表达。 | 未在独立 CAD 重新打开或验证装配、标签和特征历史保真；也未验证扫描/图纸流程在复杂输入上的覆盖率。这能判断哪些信息只能通过原代码、包元数据或目标后端重建保留。入口：[能力索引](../overview/capabilities.md)。 |

第三阶段补充了三条区分：

- [运行时](../opportunities/parametric-runtime.md) 已复现同时间戳等长替换的缓存正确性问题，但实际发生频率、大装配耗时分布和浏览器热更新仍未知。
- [跨平台互操作](../opportunities/interoperability.md) 已确认一个法兰孔数参数在记录图里没有保留；三个脚本通过语法检查，目标 CAD 上的原生可编辑树、改参后几何与装配约束仍待验证。
- [Agent/Skill](../opportunities/skill-loading.md) 与[实例选区](../opportunities/editor-interaction.md) 有静态线索，仍缺跨会话和双实例的端到端证据；待课程组决定是否做最小对照。

第三阶段也未构建该 commit 的原生模块、运行全量测试、复现 README 基准或浏览器编辑／拾取。详见[调研日志](research-log.md#第三阶段横向探索)。
