# 仓库结构与源码入口

路径以 Git 仓库根目录为基准。阅读时先区分 **Python 对外接口**、**真正执行几何运算的 C++** 和 **围绕建模的应用层**；同名接口不代表在两层各实现了一遍。

| 路径 | 主要内容 | 阅读入口 |
| --- | --- | --- |
| `src/simplecadapi/` | Python SDK、CLI、原生绑定适配，以及 runtime、editor、scene、artifacts、exporter、translator 等上层能力 | [`__init__.py`](../../SimpleCADAPI/src/simplecadapi/__init__.py)、[`cli.py`](../../SimpleCADAPI/src/simplecadapi/cli.py)、[`_glue/`](../../SimpleCADAPI/src/simplecadapi/_glue/) |
| `src/cpp/` | C++20 建模引擎与 pybind11 绑定；`include/scad/` 为头文件，`src/` 为实现，`bindings/python/` 为出入口 | [`ARCHITECTURE.md`](../../SimpleCADAPI/src/cpp/ARCHITECTURE.md)、[`src/CMakeLists.txt`](../../SimpleCADAPI/src/cpp/src/CMakeLists.txt)、[`tests/`](../../SimpleCADAPI/src/cpp/tests/) |
| `editor-web/` | 浏览器端编辑器，自带构建配置和前端测试；React、TypeScript、Three.js、CodeMirror | [`package.json`](../../SimpleCADAPI/editor-web/package.json)、[`src/`](../../SimpleCADAPI/editor-web/src/)；发布 wheel 包含构建出的静态资源，见 [pyproject.toml:87–100](../../SimpleCADAPI/pyproject.toml#L87-L100) |
| `scene-contract/` | 场景和资产相关 JSON Schema、TypeScript 类型与跨语言一致性测试；与 Python `scene/` 的实际场景构建分开 | [`schemas/`](../../SimpleCADAPI/scene-contract/schemas/)、[`package.json`](../../SimpleCADAPI/scene-contract/package.json)、[`src/simplecadapi/scene/`](../../SimpleCADAPI/src/simplecadapi/scene/) |
| `docs/`、`design-docs/` | 上手指南、版本说明、Skill 的可编译源文件；设计决策和历史研究记录 | [`docs/skill-design.md`](../../SimpleCADAPI/docs/skill-design.md)、[`part-holds-one-solid.md`](../../SimpleCADAPI/design-docs/part-holds-one-solid.md)、[`stable-refs-design.md`](../../SimpleCADAPI/design-docs/stable-refs-design.md) |
| `examples/` | 零件、装配、工程交换和逆向等示例；notebook + 普通 Python 模块 + 导出或验证脚本 | [`examples/README.md`](../../SimpleCADAPI/examples/README.md)、[法兰盘工作流追踪](../cases/modeling-workflow.md) |
| `test/`、`tests/` | 两个 Python 测试目录，均纳入 pytest。`test/` 有几何、runtime、scene、editor 等回归；`tests/` 有拓扑身份、放置、依赖边界和插件运行用例 | [pyproject.toml:209–210](../../SimpleCADAPI/pyproject.toml#L209-L210)、[`test/`](../../SimpleCADAPI/test/)、[`tests/`](../../SimpleCADAPI/tests/) |
| `tools/`、`pyproject.toml` | 上游开发用脚本、Skill 构建、场景类型生成、Python/C++ 打包 | [`tools/`](../../SimpleCADAPI/tools/)、[pyproject.toml:79–100](../../SimpleCADAPI/pyproject.toml#L79-L100)、[CLI 入口与 marimo 执行器注册](../../SimpleCADAPI/pyproject.toml#L212-L217) |

浏览项目时，优先用当前入口和测试判断哪个实现实际在跑。设计文档可能保留过时方案，例如 [multi-solid-design.md:1–9](../../SimpleCADAPI/design-docs/multi-solid-design.md#L1-L9) 已明确被单实体 `Part` 决策取代；`design-docs/` 整体在 Git 忽略规则中，已有跟踪文件仍是本轮证据。
