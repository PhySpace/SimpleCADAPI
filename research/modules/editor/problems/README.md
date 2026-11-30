# 模块 D 候选问题索引（第二轮）

第二轮对第一轮 findings 中的线索做了源码深挖 + 无头 SDK 实测（`probes/round2-headless.py`，commit `389d4306`、`simplecadapi 2.3.0.post1`）。浏览器/GPU 相关的问题未能运行（见[限制](#运行限制)），只给出可复现实验方案。

按「几何交互 / 渲染性能 / 用户体验」三类组织。每个编号对应一份独立文档，记录：现有机制、源码依据、触发场景、实际表现、验证状态、初步改善思路、图形学相关知识、实现难度、验收指标。

| 编号 | 类别 | 问题 | 验证状态 | 价值 |
| --- | --- | --- | --- | --- |
| [P01](geometry-interaction/P01-assembly-instance-selection.md) | 几何交互 | 拾取写回不绑定装配实例（ED-01/F-01/F-02 合流） | **源码 + 无头实测确认** | 高：装配测量/约束/人–Agent 选区传达 |
| [P02](geometry-interaction/P02-ql-tolerance-collision.md) | 几何交互 | 几何 QL 固定 ±0.1mm 容差导致亚毫米对称面冲突 | **无头实测确认**（got 2） | 中：小尺寸/精密件选择可靠性 |
| [P03](geometry-interaction/P03-geometry-ql-staleness.md) | 几何交互 | 几何 QL 在参数变更后失效（got 0），与 ElementRef 的边界 | **无头实测确认**（got 0） | 中：改参后选区是否续用 |
| [P04](geometry-interaction/P04-preview-source-provenance.md) | 几何交互 | 实时预览缺特征溯源 `source`，无法「点面跳建模 cell」 | **源码 + 无头实测确认** | 中：编辑器内点面定位建模特征 |
| [P05](rendering-performance/P05-lod-resource-budget.md) | 渲染性能 | LOD 只升不降 + 单零件封顶、无全局预算 | 源码确认，需浏览器测量 | 中：大装配长期会话内存/显存 |
| [P06](rendering-performance/P06-lod-refine-kernel-contention.md) | 渲染性能 | LOD refine 与内核建模任务争用 | 源码线索，需测量 | 低-中 |
| [P07](rendering-performance/P07-bvh-first-pick.md) | 渲染性能 | BVH 构建前首帧拾取退化全图元测试 | 源码线索，需浏览器测量 | 低 |
| [P08](rendering-performance/P08-entity-info-linear-scan.md) | 渲染性能 | entity_info 线性扫描 | **无头实测：典型规模可忽略** | 低（记录数据，不建议立项） |
| [P09](user-experience/README.md) | 用户体验 | 交互体验探索（选择/改参/装配/测量/视角） | 未运行浏览器 | 待定 |

**优先级建议**：P01 是唯一「已实测确认、且有明确图形学+交互价值」的问题，建议作为课程选题首选；P02/P03/P04 是 P01 同主题的补充；P05~P07 需浏览器测量后再定；P08 实测结论是不构成问题；P09 待环境允许后探索。

## 证据术语（沿用公共文档口径）

- **已确认缺陷**：具体版本和触发条件下观察到错误（P02/P03 属于此类，但需判断是否为「设计取舍」）。
- **设计限制**：已知取舍或接口边界，不等于错误（P01 的「不绑实例」是设计限制；P03 的「按位置选择」是 docstring 声明的取舍）。
- **潜在问题/线索**：有源码依据、未复现后果（P05/P06/P07）。

## 运行限制

- 后台 `sca edit`（浏览器 + marimo kernel + 预览）在本会话早前被系统因**内存不足**强制终止，之后未重启。故本轮**未运行** Web 编辑器、未做 GPU 帧率/LOD/拾取耗时测量。
- 无头 SDK 实测（P01/P02/P03/P04/P08）不依赖浏览器，已在本机完成，结果可复现（见各文档「验证状态」与 `probes/round2-headless.py`）。

## 与第一轮文档的关系

本目录是 `findings.md` 的「验证 + 分级」产物。第一轮的 F-01~F-08 分别收拢为 P01~P08；每份问题文档里的「现有机制/源码依据」不再重复第一轮机制文档，改用相对链接指向 `../mechanisms/`、`../architecture.md` 与公共文档。
