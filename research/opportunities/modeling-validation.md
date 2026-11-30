# 建模规划、执行与需求验证

## MV-01：高孔数法兰穿过可行边界才在下游报错

- **模块与现有实现**：法兰盘用圆柱加减、旋转孔刀和最后倒圆。其前置守卫 G1–G4 检查中心孔壁、外缘筋宽、根部间隙和凸台高度；事后验证另查孔缘、孔位、完整圆柱孔壁等。示例需求明确要求「不可行参数在建模前显式失败」，但守卫没有用 `BOLT_COUNT` 求相邻中心距。这不是缺少 SDK 校验能力：单件 Skill 已要求先有验证契约再建模，失败应回到所属阶段检查。[需求](../../SimpleCADAPI/examples/flange_plate/REQUIREMENTS.md#L3-L13)、[守卫及孔阵](../../SimpleCADAPI/examples/flange_plate/flange_plate.py#L83-L168)、[外置验孔](../../SimpleCADAPI/examples/flange_plate/verify.py#L86-L107)、[Skill 角色](../../SimpleCADAPI/docs/skill/references/workflows/single-part-modeling.md#L95-L129)。
- **应用场景与证据**：用户只提高螺栓孔数，希望增加紧固点。固定孔径 11 mm、PCD 84.5 mm，相邻中心距为 `84.5 × sin(π/N)`。使用原样 notebook 副本、安装版 `2.3.0.post1`、`cache=False`，8 孔和 24 孔成功，分别有 8 和 24 个完整孔壁，原生 B-Rep 有效性检查均为真；24 孔的中心距 `11.029463 mm`。25 孔中心距 `10.590658 mm`，守卫未拦截，直到 `bolt-holes` 的 `fact_card` 将切割返回的 `Pieces` 当作单个 Solid（调用 `get_volume()`）才出现 `AttributeError`。这是**示例前置验证和诊断的已确认缺陷**，不是已确认的 OCCT 布尔错误，也没有静默交付成功。SDK 允许切割分片，可见[单实体设计的说明](../../SimpleCADAPI/design-docs/part-holds-one-solid.md#L68-L82)。
- **背景、影响与价值**：几何内核只知道切割结果，不知道「25 个互不相交的圆孔」的业务意图。例中独立验孔比“生成了实体”更贴近验收；已记录的 PCD 85 相切案例也说明了这一点，但当前示例已有 G2b，不能再当作新缺陷。[历史相切与守卫](../../SimpleCADAPI/examples/flange_plate/REQUIREMENTS.md#L48-L60)。
- **后续最小验证与边界**：把需求固定为独立通孔，在 24/25 与边界等号附近对照前置拒绝、实体个数、孔缘/孔壁数量和可读错误。若比较不同建模路线（例如圆柱分步切割与截面构造），先冻结同一几何和独立验收，另外记录源参数与目标特征映射；本轮未比较路线速度，也未做加工或强度判断。候选只涉及示例/Agent 验证契约和错误归因，不等于重写布尔算法。孔阵参数能否带到其他 CAD 是 [IR-01](interoperability.md#ir-01孔阵参数在记录图里变成已求值的操作) 的独立问题。
