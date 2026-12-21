"""Hood extraction tunnels, door shuts, sill, exhausts, mirrors and roundels."""
import math

import numpy as np
import simplecadapi as s

from surface import SIDES, bezier, block, cubics, cylinder, ribbon, rod, side, skin


def emblem(model, name, origin, axis):
    n = np.asarray(axis, float)
    n /= np.linalg.norm(n)
    u = np.array([0., 1., 0.])
    v = np.cross(n, u)
    for i, (radius, mat) in enumerate([(42, "chrome"), (39, "trim"), (28, "pearl")]):
        model.add("Trim", mat, cylinder(name+f".rim{i}", np.add(origin, i*n), n, radius, 1.5))
    for i in (0, 2):
        c = origin + 4*n
        def point(k):
            theta = (i+k)*math.pi/2
            return c+27*(math.cos(theta)*u+math.sin(theta)*v)
        key = name+f".quad{i}"
        wire = s.make_wire_from_edges_rwire(edges=[
            s.make_line_redge(start=c, end=point(0), op_id=key+".u"),
            s.make_three_point_arc_redge(start=point(0), middle=point(.5), end=point(1), op_id=key+".arc"),
            s.make_line_redge(start=point(1), end=c, op_id=key+".v")], op_id=key+".wire")
        model.add("Trim", "blue", s.make_face_from_wire_rface(wire=wire, normal=n, op_id=key))


def hood(model, body, solid):
    for sign in SIDES:
        key = "bonnet."+side(sign)
        # A real pocket with a sloping outlet floor, below the original bonnet surface.
        cutter = block(key+".tool", (911, sign*386, 788), (668, 322, 363), 36)
        solid = s.cut_rsolid(solid, cutter, clean=False, on_split="error", op_id=key+".vent")
        def across(x, z, slope=0):
            return [(x, sign*218, z), (x, sign*554, z+slope)]
        model.add("Intakes", "graphite", bezier([across(574, 622), across(725, 637),
                    across(1095, 732, -8), across(1250, 778, -10)], key+".ramp"))
        model.add("Intakes", "intake", bezier([across(584, 609), across(589, 701)], key+".screen"))
        for i in range(4):
            z = 679+i*19
            x = 858+77*i
            model.add("Intakes", "carbon", bezier([across(x,z), across(x+42,z+22)], key+f".vane{i}"))
        pts = [(x, y*sign, body.roofline(x,y)+3) for x,y in
               [(389,792), (625,782), (868,765), (1080,741), (1286,722), (1463,707)]]
        model.add("Trim", "trim", ribbon(key+".shut", pts, [(x,y+sign*4,z) for x,y,z in pts]))
    return solid


def build(model, body):
    emblem(model, "nose.roundel", (109,0,573), (-.78,0,.63))
    emblem(model, "rear.roundel", (4833,0,673), (1,0,0))
    for sign in SIDES:
        key = "flank."+side(sign)
        # Door shut line fitted to the waist. Position the cap and shoulder separately.
        def at(x,z, offset=5):
            return (x,sign*(body.flank(x,z)+offset),z)
        for i, curve in enumerate([[(1691,759),(1656,724),(1631,663),(1610,525),(1615,374),
                                    (1631,268),(1653,241)],
                                   [(1653,241),(1940,240),(2420,242),(2751,249),(2960,258)],
                                   [(2960,258),(3009,308),(3042,412),(3041,555),
                                    (3032,699),(2972,776),(2907,826)]]):
            pts = [at(x,z) for x,z in curve]
            a, b = (1,0) if i != 1 else (0,1)
            model.add("Trim", "trim", ribbon(key+f".seam{i}", pts,
                      [at(x+5*a,z+5*b) for x,z in curve]))
        y = body.flank(2750,710)
        model.add("Trim", "pearl", block(key+".handle", (2750, sign*(y+1),710), (189,42,35),16))
        # Fluted fender gill and its horizontal foil.
        pts = [(1350,510), (1390,527), (1437,512), (1482,475), (1505,444)]
        gill = [at(x,z,9) for x,z in pts]
        bottom = [at(x,z,12) for x,z in [(1362,431),(1390,370),(1438,308),(1486,313),(1510,321)]]
        model.add("Trim", "trim", ribbon(key+".gill", gill, bottom))
        model.add("Trim", "chrome", ribbon(key+".strake", [at(x,438,18) for x,z in pts],
                                             [at(x,454,22) for x,z in pts]))
        # Carbon rocker with twin hot side pipes.
        rails = [(1296,991,134), (1440,963,163), (1750,932,171),
                 (2400,908,186), (2960,935,201),(3236,982,248),(3414,1006,270)]
        sidewall = [(x, sign*y,z) for x,y,z in rails]
        ground = [(x,sign*(y+9),52) for x,y,z in rails]
        model.add("Aero", "carbon", ribbon(key+".sill", ground, sidewall)
                  + ribbon(key+".inset",sidewall,[(x,sign*(y-130),z-6) for x,y,z in rails]))
        for i in range(2):
            p = np.array([2690+i*120, sign*895, 128])
            ax = np.array([.38,.925*sign,0])
            model.add("Trim", "bronze", cylinder(key+f".pipe{i}", p, ax, 49, 62))
            model.add("Trim", "intake", cylinder(key+f".pipeOpening{i}", p+ax*62, ax, 43, 2))
        # Mirror stalks are supported on the A-pillar foot.
        model.add("Mirrors", "trim", [rod(key+".stalk", (1850, sign*789, 810),
                                         (1782, sign*982, 870), 17),
                                      rod(key+".mount", (1782, sign*982,870),
                                          (1772,sign*1008,920), 15)])
        sections = [(886,1811,1853,957,927), (929,1744,1856,980,888),
                    (1035,1695,1844,992,872), (1095,1737,1827,983,889),
                    (1112,1778,1814,967,916)]
        rows = []
        for y, x1, x2, h, l in sections:
            rows.append([[(x2, sign*y,l), (x1, sign*y,l-8), (x1-26, sign*y,h-5), (x2,sign*y,h)],
                         [(x2, sign*y,l), (x2+2, sign*y,l+8), (x2+2, sign*y,h-9), (x2,sign*y,h)]])
        nets = list(cubics([t[0] for t in sections],rows))
        for i, mat in enumerate(("carbon","chrome")):
            model.add("Mirrors", mat, skin(key+f".mirror{i}", [n[:, i] for n in nets]))
