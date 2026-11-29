# Editor wording follows SolidWorks (Chinese UI)

The editor's manual mode is used by people who learned CAD on SolidWorks. Where the editor named a thing differently, they
looked for the SolidWorks word and did not find it. The Chinese translation table (`editor-web/src/i18n/locales/zh-CN.json`)
now uses the SolidWorks Chinese terms. Only words a person reads changed: the SDK, the notebook code, the keys of the table and
everything an agent reads stay as they were, so the kernel stays agent-friendly.

| Thing | Was | Now (SolidWorks) |
|---|---|---|
| A plane to sketch on | 工作平面 | 基准面 |
| Sketch fully determined | 已求解 | 完全定义 |
| Sketch still free to move | 欠约束 N 自由度 | 欠定义（还有 N 个自由度） |
| Sketch over-determined | 冲突 | 过定义 |
| Sketch constraints (as a group) | 约束 | 几何关系/尺寸 |
| Automatic horizontal/vertical | 自动约束 | 自动添加几何关系 |
| Construction geometry | 构造线 | 构造几何线 |
| Mirror | 镜像 | 镜向 |
| Extrude that adds | 拉伸（合并） | 拉伸凸台 |
| Extrude that removes | 拉伸（切除） | 拉伸切除 |
| Push or pull a face | 推拉 | 移动面 |
| Hole on a face | 在此打孔 | 简单直孔 |
| An edge to pick | 边 | 边线 |
| Assembly joints | …约束 | …配合（铰链、滑块、齿轮、齿条小齿轮、皮带/链、锁定） |

Not changed on purpose:

- **基本体** (box, cylinder, …): SolidWorks has no primitives (it sketches and extrudes), so there is no word to copy.
- **组件** for an assembly component: SolidWorks says 零部件 or 组件; both are understood.
- Behaviour that differs from SolidWorks (pick-kind chips instead of hover selection, connectors instead of face mates, no
  rollback bar) is not a wording question; it is listed with the editor's open issues.

The SolidWorks terms are the ones its Chinese releases commonly use; a few may differ slightly between versions.
