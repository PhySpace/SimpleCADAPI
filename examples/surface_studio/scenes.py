"""Presentation metadata. All samples and displayed model dimensions come from the SDK runs."""

import simplecadapi as s


def step(name, description, objects, *, edges=(), facts=(), joins=(), metric="angle_deg", sections=None):
    traces = []
    for label, join in joins:
        rows = join["samples"]
        traces.append(dict(label=label, points=[r["point"] for r in rows],
                           **{k: [r[k] for r in rows] for k in ["gap", "angle_deg", "curvature_jump"]}))
    return dict(name=name, description=description, objects=objects, edges=edges, facts=facts,
                traces=traces, metric=metric, sections=sections)


def numbered(label, checks):
    return [(f"{label} {i+1}", v) for i, v in enumerate(checks)]


def scene(title, label, subtitle, eye, start, before, steps, *, density=10, angle=25):
    return dict(title=title, label=label, subtitle=subtitle, eye=eye, start=start, before=before,
                steps=steps, density=density, angle=angle)


def volume(body):
    return f"{body.get_volume():,.2f} mm³"


def area(face):
    return f"{face.get_area():,.3f} mm²"


def corner(m):
    limits = [p.edge for loop, cap in [m.left, m.right] for p in loop]
    checks = numbered("角部 G1", m.final_caps) + numbered("长边 G2", m.final_band)
    return scene("交叉圆角", "CORNER", "从滚圆到重建过渡面", [1.25, -1.7, 1.05], 5, 1, [
        step("选边", "沿上沿和四条竖边选取圆角路径。打开橙色标记可以检查选边范围。", [m.stock], edges=m.seeds,
             facts=[("选中边", len(m.seeds)), ("毛坯体积", volume(m.stock))]),
        step("滚圆", "用 R14 同时滚圆。前侧有一条圆柱带和两块球角，下一步将这三张面一起移出。", [m.rounded],
             edges=[e for f in m.removed for e in m.edges(f)],
             facts=[("滚圆半径", "14 mm"), ("待移除", f"{len(m.removed)} 张面")]),
        step("移除面", "保留原支撑面，把顶面和前壁的两条自由边用作新过渡面的边界。旋转模型可查看开口。",
             [m.skin], edges=[m.a, m.b],
             facts=[("剩余面", len(m.faces(m.skin))), ("自由边界环", len(s.free_boundaries_rwirelist(m.skin)))]),
        step("边过渡", "五次截面从两条边向外生长。在两端分别匹配支撑面的切平面和曲率，只留下左右两个角孔。",
             [m.skin, (m.band, "accent")], edges=[m.a, m.b], joins=numbered("长边 G2", m.band_joins),
             metric="curvature_jump"),
        step("补角", "每个角孔由三条边限定，对三张邻面分别约束 G1。观察条纹能否接上，再看曲率跳变量。",
             [m.skin, m.band, *((f, "accent") for f in m.caps)], edges=limits,
             joins=numbered("角部 G1", m.cap_joins)),
        step("缝合实体", "长边与平面达到 G2。两端的三边补面按 G1 接回，条纹接通后仍可见弯曲变化。沿实体八条共享边复测，移动图表指针可定位采样点。",
             [m.result], edges=limits+[m.a, m.b], joins=checks,
             facts=[("自由边界环", len(s.free_boundaries_rwirelist(m.closed))), ("实体体积", volume(m.result))])
    ], density=10, angle=150)


def door(m):
    def measurements(rows):
        return [("下接缝", rows[0]), ("上接缝", rows[1])]

    parts, rails = [m.lower, m.upper], [m.a, m.b]
    return scene("车门外板", "DOOR", "同一组边界，三种连续性", [.22, -1.8, .42], 4, 1, [
        step("双曲面", "上下两张面都有纵向拱度和横向弯曲。用各自靠近腰线的一条边限定过渡带。",
             parts, edges=rails, facts=[("下边长", f"{m.a.get_length():.1f} mm"), ("上边长", f"{m.b.get_length():.1f} mm")]),
        step("G0 接触", "两端只对齐位置。点位误差接近零，反射条纹却在边界发生明显错位。",
             parts+[m.g0], edges=rails, joins=measurements(m.gaps)),
        step("G1 相切", "让两侧切平面对齐。条纹连起来了，仍能看见转折。切换曲率图可以量出这个变化。",
             parts+[m.g1], edges=rails, joins=measurements(m.tangent), metric="curvature_jump"),
        step("G2 曲率", "加入两端曲率约束。保持同一视角来回切换 G1 和 G2，观察腰线上的反射带宽度和走向。",
             parts+[m.g2], edges=rails, joins=measurements(m.smooth), metric="curvature_jump"),
        step("车门总览", "外板由三块曲面缝合。车窗、框架和把手用来定位腰线，测量只覆盖外板的两条接缝。",
             [m.result, (m.glass, "glass"), *((f, "trim") for f in m.frame), (m.handle, "metal")],
             edges=rails, joins=measurements(m.smooth), metric="curvature_jump")
    ], density=15, angle=65)


def fade(m):
    def sections(parts):
        # Actual isoparametric cross sections of the two Bezier supports.
        data = []
        for i in range(6):
            curves = []
            for f in parts:
                surf = s._cpp._occt.BRep_Tool.Surface_s(f.wrapped)
                curves.append([list(surf.Value(i/5, j/40).Coord()) for j in range(41)])
            data.append(dict(height=m.heights[i*20], points=curves[0][::-1]+curves[1][1:]))
        return data

    return scene("渐消棱面", "FADE", "把腰线收回原曲面", [.82, -1.32, .93], 1, 0, [
        step("基面", "两张对称的拱面在中线平顺相接。保持边界和基面不动，只抬高中间的控制点。",
             m.plain, edges=[m.ridge(m.plain[0])], facts=[("渐消长度", f"{m.span} mm"), ("起始抬高", "0 mm")]),
        step("渐消棱", "起点有清晰棱线。向右移动截面，观察中线两侧的夹角从锐利逐渐收平。", m.sharp,
             edges=[m.ridge(m.sharp[0])], joins=[("棱线", m.crease)], sections=sections(m.sharp)),
        step("渐消面", "保持同样的高度变化，把中线相邻控制点抬到同一高度。反射越过中线时切向和曲率都连续。",
             m.soft, edges=[m.ridge(m.soft[0])], joins=[("中线", m.soft_join)], sections=sections(m.soft)),
        step("检查末端", "末端三排控制点回到基面。沿中线测得末端的高度、斜率、曲率均为零。再检查整条末端边界。",
             [m.result], edges=[m.end(f) for f in m.soft], sections=sections(m.soft),
             joins=numbered("末端", m.checks[2:]), metric="curvature_jump")
    ], density=9, angle=62)


def tee(m):
    return scene("三通管道", "TEE", "相贯线滚圆与内腔剖切", [.95, -1.6, .85], 2, 0, [
        step("相贯", "主管与支管先合并为一个实体。标记两段相贯线，避开圆柱自身的参数缝。", [m.outer],
             edges=m.saddle, facts=[("相贯边", len(m.saddle)), ("外形体积", volume(m.outer))]),
        step("鞍形圆角", "沿整个空间交线滚出 R9 圆角。转动光带，观察圆柱之间的鞍形过渡。", [m.rounded],
             facts=[("圆角半径", "9 mm"), ("增加体积", f"{m.rounded.get_volume()-m.outer.get_volume():,.2f} mm³")]),
        step("打通内孔", "合并两条孔芯后一次切出三个管口。旋转观察支管根部，切换剖面可查看内部流道。", [m.result],
             facts=[("外径", "52 / 38 mm"), ("内径", "44 / 30 mm"), ("管壁标称厚度", "4 mm"), ("材料体积", volume(m.result))]),
        step("剖切", "切去前半段，露出连续内腔。内核逐点验证轴线上没有材料，并在三个直管段探测管壁内外。",
             [m.section], facts=[("流道检查", f"{len(m.path)} / {len(m.path)} 点"), ("直管段", "3 处"), ("管壁探针", "4 ± 0.1 mm")])
    ], density=8, angle=30)


def repair(m):
    return scene("变径圆角", "RADIUS", "变半径边圆角与愈合", [1.3, -.92, 1.2], 1, 0, [
        step("选边", "选中顶面右侧的一条独立边。半径沿原始边的曲线参数递增。", [m.box], edges=[m.rail],
             facts=[("边长", f"{m.rail.get_length():.1f} mm"), ("体积", volume(m.box))]),
        step("变径", "从 R2 过渡到 R6，保留圆角面的生成标签。沿边看过去可以看到两端的半径差。",
             [m.rounded], edges=s.ql.edges().resolve(m.patches.resolve(m.rounded)[0]),
             facts=[("起点 → 终点", "R2 → R6"), ("体积", volume(m.rounded))]),
        step("愈合", "用生成标签找回圆角面。让相邻平面自然延伸相交，恢复原始实体。",
             [m.result], facts=[("面数", len(s.ql.faces().resolve(m.result))), ("恢复体积", volume(m.result)),
                               ("体积差", f"{abs(m.result.get_volume()-m.box.get_volume()):.2e} mm³")])
    ], density=7)


def window(m):
    return scene("原面补洞", "RESTORE", "沿圆柱原曲面精确恢复", [.6, 1.65, .7], 1, 0, [
        step("定位缺口", "从圆柱面的内环任取一条边，定位需要恢复的完整窗口。", [m.wall], edges=m.rim,
             facts=[("边界", f"{len(m.rim)} 条边"), ("支撑面", "R30 圆柱")]),
        step("原面补洞", "复用原圆柱面和四条裁剪边，翻转内环成为补片的外环。关闭橙色标记查看条纹。",
             [m.wall, (m.patch, "accent")], edges=m.rim, joins=numbered("窗边", m.checks),
             facts=[("补片面积", area(m.patch))]),
        step("缝合曲面", "窗口已关闭。上下两个圆形端口仍然开放，因此结果是一张完整的圆柱壳。",
             [m.result], edges=m.rim, joins=numbered("窗边", m.checks),
             facts=[("自由边界环", len(s.free_boundaries_rwirelist(m.result)))])
    ], density=8, angle=40)
