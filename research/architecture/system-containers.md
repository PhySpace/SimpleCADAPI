# 系统容器图：本地执行与浏览器

```mermaid
C4Container
  title SimpleCADAPI 本地运行容器
  Person(user, "CAD 使用者", "编辑模型、调整参数、检查几何")
  System_Ext(agent, "编码 Agent 宿主", "读取 Skill 及 notebook")
  System_Boundary(sca, "SimpleCADAPI") {
    Container(cli, "无界面命令进程", "Python CLI", "运行 notebook、捕获产品或导出")
    Container(server, "本地编辑器服务", "Python ASGI", "管理工作区、转发控制消息和预览")
    Container(kernel, "Notebook 执行进程", "marimo / Python", "运行 notebook，调用原生引擎并生成预览")
    Container(browser, "浏览器编辑器", "React / TypeScript / Three.js", "显示代码、参数和可拾取场景")
  }
  Rel(user, browser, "查看、改参、拾取")
  Rel(agent, cli, "运行和验证模型", "命令行")
  Rel(browser, server, "提交编辑与交互", "HTTP / WebSocket")
  Rel(server, browser, "发送事件与预览资源", "WebSocket / HTTP")
  Rel(server, kernel, "启动并控制 notebook 执行", "本机 HTTP / WebSocket")
  Rel(kernel, server, "发布预览", "本机 HTTP")
```

- 无界面 `sca run` 在自己的 Python 进程里执行；`sca edit` 启动本地服务，再由服务[启动独立的 headless marimo 进程](../../SimpleCADAPI/src/simplecadapi/editor/kernel.py#L198-L219)执行。两条路径共享 Python SDK 与运行时实现；原生扩展在执行几何的 Python 进程内加载，并非再起一个 OCCT 服务（[pyproject.toml:79–95](../../SimpleCADAPI/pyproject.toml#L79-L95)、[原生引擎架构](../../SimpleCADAPI/src/cpp/ARCHITECTURE.md#L1-L7)）。
- 项目以本地 notebook 或工作区组织模型；几何输出交给下游工具，不需要先发往云端几何服务。前端技术栈见 [editor-web/package.json](../../SimpleCADAPI/editor-web/package.json)，编辑器依赖见 [pyproject.toml:50–56](../../SimpleCADAPI/pyproject.toml#L50-L56)。

返回[系统上下文](system-architecture.md)或查看[模块关系和证据](module-relationships.md)。
