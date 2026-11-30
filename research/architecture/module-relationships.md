# 核心模块如何配合

## 谁生成、谁执行、谁负责几何

| 模块 | 职责与连接点 |
| --- | --- |
| 外部 Agent + 本项目 Skill | Agent 负责把要求翻译成代码、调用 SDK 和解释测试；[`docs/skill/SKILL.md:14–25`](../../SimpleCADAPI/docs/skill/SKILL.md#L14-L25) 是给宿主阅读的 Markdown 路由，七条主流程列在 [48–60 行](../../SimpleCADAPI/docs/skill/SKILL.md#L48-L60)。项目从同一套页面编译七个目标（[`skillproj.toml`](../../SimpleCADAPI/skillproj.toml)），安装命令按 [`skill/cli.py:25–38`](../../SimpleCADAPI/src/simplecadapi/skill/cli.py#L25-L38) 必须显式给 `--target`；不安装宿主或模型，也不是建模运行时的前置条件。 |
| Python SDK + 原生绑定 | [`simplecadapi/__init__.py`](../../SimpleCADAPI/src/simplecadapi/__init__.py) 统一公开操作、类型和 Python 高层接口；[`_glue/`](../../SimpleCADAPI/src/simplecadapi/_glue/) 补充 Python 适配；[`module.cpp`](../../SimpleCADAPI/src/cpp/bindings/python/module.cpp) 通过 pybind11 注册功能区。典型调用 `scad.make_box_rsolid` → [绑定](../../SimpleCADAPI/src/cpp/bindings/python/bind_ops_geometry.cpp#L267-L281) → [C++ 操作](../../SimpleCADAPI/src/cpp/src/ops/geometry/box.cpp#L20-L68) → [OCCT `BRepPrimAPI_MakeBox`](../../SimpleCADAPI/src/cpp/src/kernel/builders.cpp#L24-L51)。 |
| OCCT + 项目原生层 | OCCT 产生几何和拓扑；项目原生层包装类型、做输入验证、整理错误、记录角色标签与历史，提供草图、QL、产品、装配、标准件等接口。看 [C++ 分层](../../SimpleCADAPI/src/cpp/ARCHITECTURE.md#L26-L46) 及[构建依赖](../../SimpleCADAPI/src/cpp/src/CMakeLists.txt#L37-L66)。核心路径不走 CadQuery/OCP；可选兼容桥另见 [`_glue/bridge.py`](../../SimpleCADAPI/src/simplecadapi/_glue/bridge.py)。 |
| Notebook runtime | [`runtime/runner.py:400–417`](../../SimpleCADAPI/src/simplecadapi/runtime/runner.py#L400-L417) 调用 marimo 的脚本执行器；项目的 `SimpleCadExecutor` 在 cell 中挂接 [`GraphSession`](../../SimpleCADAPI/src/simplecadapi/runtime/executor.py#L338-L358)。cell 缓存之外，运行完成还要[寻找并投影产品](../../SimpleCADAPI/src/simplecadapi/runtime/projection.py#L128-L174)；`scad.use` [运行子 notebook](../../SimpleCADAPI/src/simplecadapi/runtime/runner.py#L185-L214) 并返回零件或装配，不是普通模块 import。 |
| Web 编辑器 | [`editor/kernel.py`](../../SimpleCADAPI/src/simplecadapi/editor/kernel.py) 对接长期运行的 marimo kernel；[`editor/server.py`](../../SimpleCADAPI/src/simplecadapi/editor/server.py) 管理浏览器消息、文档、参数和预览。前端只消费显示数据、提交改动和选择。`param.set`、`selection.set`、`export.request` 是不同请求（[server.py:1333–1347](../../SimpleCADAPI/src/simplecadapi/editor/server.py#L1333-L1347)）。传输与选取见[数据流](data-flow.md)。 |

## 两张图，不是一个运行时

| 对比 | Python cell 依赖图 | CAD 操作图 |
| --- | --- | --- |
| 节点与边 | 节点是 marimo cell，边由读取的 Python 名字指向其定义者。一个 cell 可以调用多个几何操作，也可以只做检查或输出。 | 节点是记录到的 CAD 操作，边由输入引用连到操作输出槽；记录参数、表达式、坐标和可获得的拓扑变化。数据结构见 [`OperationNode`](../../SimpleCADAPI/src/cpp/include/scad/reactive/graph.hpp#L33-L70)。 |
| 何时用 | 编辑器提交改参后排队执行声明 cell 和失效的读者；headless 每次启动一次执行，按依赖顺序扫过适用 cell，命中则恢复结果。 | 每个执行的 cell 使用一个带共享 lineage 的 session；恢复缓存时还要恢复相应节点。模型重放、稳定引用和产品/翻译可用这些记录。原生 [`recompute`](../../SimpleCADAPI/src/cpp/src/reactive/recompute.cpp#L142-L214) 是另一套操作级 API，不是滑块重跑 Python 的实现。 |

**怎样理解「只重跑依赖单元」**：排队与真正执行是两回事。改动可能使一个多输出 cell 和其读者排队，其中部分读者仍可命中缓存。项目在 marimo 缓存之上加入本地导入、声明的输入和子 notebook 等摘要，并保留几何 lineage；它不跟踪任意文件 I/O 或副作用。证据见 [`cache.py:133–213`](../../SimpleCADAPI/src/simplecadapi/runtime/cache.py#L133-L213)、[`children.py:44–105`](../../SimpleCADAPI/src/simplecadapi/runtime/children.py#L44-L105)、[覆盖与缓存测试](../../SimpleCADAPI/test/test_notebook_runtime.py#L357-L386)。法兰盘实测见[案例](../cases/modeling-workflow.md)。
