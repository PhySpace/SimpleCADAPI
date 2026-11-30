# 系统架构：使用者与进程边界

## 系统上下文

```mermaid
C4Context
  title SimpleCADAPI 系统上下文
  Person(user, "课程组或 CAD 使用者", "描述需求、查验模型和调整参数")
  System_Ext(agent, "编码 Agent 宿主", "读取 Skill，编写并执行建模代码")
  System(sca, "SimpleCADAPI", "本地参数化 CAD SDK、CLI 和 Web 编辑器")
  System_Ext(consumer, "下游 CAD 或其他工具", "消费交换文件或读取交付包")
  Rel(user, agent, "交付建模需求")
  Rel(user, sca, "打开模型并检查几何")
  Rel(sca, agent, "提供 Skill、API 文档和验证线索")
  Rel(agent, sca, "写入 Python notebook 并调用 SDK 或 CLI")
  Rel(sca, consumer, "交付 STEP、STL、OBJ 或产品包")
```

**边界说明**：这里的 Agent 是外部工具。Skill 的路由表指导 Agent 怎么组织工作，不替它推理，也不是 CAD 几何执行器。[README.md:58–91](../../SimpleCADAPI/README.md#L58-L91)、[Skill 设计契约](../../SimpleCADAPI/docs/skill-design.md#L3-L28) 给的是使用方式；实际几何调用通过 Python 和原生引擎完成。

## 容器视图

见[本地执行与浏览器容器图](system-containers.md)。模块内部的依赖见[模块关系](module-relationships.md)，模型从代码到预览与导出的变换见[数据流](data-flow.md)。
