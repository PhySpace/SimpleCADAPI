# 项目定位与应用场景

## 解决什么问题

**官方定位**：SimpleCADAPI 是面向编码 Agent 的参数化 CAD SDK，而不是内置大模型的 CAD 聊天应用。它让 Agent 把零件需求写成 Python 模型，用具名参数、明确的几何操作、可读错误和验证步骤迭代；人可以在本地 Web 编辑器检查模型、改参数或选中几何。入口见 [README.md:21–30](../../SimpleCADAPI/README.md#L21-L30)、[README.md:44–72](../../SimpleCADAPI/README.md#L44-L72)。

**源码视角**：核心路径是将可执行 Python 建模代码求值为 OpenCASCADE（OCCT）的 B-Rep（边界表示）；同一结果可投影为浏览器网格，也可作为零件或装配交付。建模代码是可编辑来源，预览和交付包不是它的替代品。示例约定见 [examples/README.md:7–24](../../SimpleCADAPI/examples/README.md#L7-L24)，技术层次见 [原生引擎架构](../../SimpleCADAPI/src/cpp/ARCHITECTURE.md#L26-L46) 与[本轮数据流](../architecture/data-flow.md)。

| 设计目标 | 对使用方式的影响 |
| --- | --- |
| 让建模步骤容易生成和审阅 | 通常把特征拆成 notebook cell，使用显式输入输出，例如“圆柱 → 切孔 → 圆角”。可读性来自代码组织和 Skill 约定，不要求每个 API 调用都对应一个 cell。 |
| 降低参数迭代成本 | notebook 依赖与 cell 缓存避免重复执行部分特征；几何操作还可记录独立的图，用来重放和追溯。两者不是同一个图，见[模块关系](../architecture/module-relationships.md)。 |
| 让失败和选面、选边可检查 | 以几何条件、标签或可追溯的元素引用描述选择，把选不中、选多了、下游几何失败等情况暴露出来，而不是依赖固定的 `Face12`。稳定引用的设计动机见 [stable-refs-design.md:11–31](../../SimpleCADAPI/design-docs/stable-refs-design.md#L11-L31)。 |
| 让普通用户不必先配置一套传统 CAD | 发布物设计为把 Python 包和编译后的 C++ 扩展放进 wheel；源码构建仍需要工具链与 OCCT。见 [pyproject.toml:79–95](../../SimpleCADAPI/pyproject.toml#L79-L95)、[pyproject.toml:122–149](../../SimpleCADAPI/pyproject.toml#L122-L149)。 |

## 适合哪些任务

- **单零件与参数族**：例如法兰盘的孔数、外径和倒圆；或同一连杆 notebook 用不同孔距生成不同零件。[法兰盘](../../SimpleCADAPI/examples/flange_plate/flange_plate.py#L50-L80)、[示例指南](../../SimpleCADAPI/examples/README.md#L9-L17)。
- **装配与机构**：把子 notebook 定义的零件作为组件，添加连接器和约束，再查看或导出装配，如四杆机构和电机支架。[示例分类](../../SimpleCADAPI/examples/README.md#L34-L51)。
- **几何重建与交付**：为 STEP、扫描资料或矢量 PDF 的重建提供工作流；或把已建模型交付为 STEP、三角网格、工程图等。Skill 提供指导不等于已实现一键自动重建，格式与外部工具边界见[能力索引](capabilities.md)。

README 的 CadQuery 对比和编辑器延迟是上游报告结果，包含具体任务、版本和测量条件（[README.md:32–42](../../SimpleCADAPI/README.md#L32-L42)、[README.md:56](../../SimpleCADAPI/README.md#L56)）；本轮没有复现这些基准，不将它们作为性能结论。
