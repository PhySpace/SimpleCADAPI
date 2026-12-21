"""Slicks, centre-lock bronze split spokes, ventilated discs and calipers."""
import math
import numpy as np
import simplecadapi as s

from surface import FRONT, REAR, SIDES, bezier, block, cylinder, side


def lathe(name, center, hand, curves):
    """Curves in radius/axial coordinates, revolved around the transverse spindle."""
    def world(pt):
        r, d = pt
        return tuple(np.add(center, (r, d*hand, 0)))
    edges = []
    for i, pts in enumerate(curves):
        p = [world(v) for v in pts]
        if len(p) == 2:
            e = s.make_line_redge(start=p[0], end=p[1], op_id=f"{name}.edge{i}")
        else:
            e = s.make_spline_redge(control_points=p, degree=len(p)-1, op_id=f"{name}.curve{i}")
        edges.append(e)
    rim = s.make_wire_from_edges_rwire(edges=edges, op_id=name+".section")
    return s.revolve_rsolid(profile=rim, axis=(0, hand, 0), origin=center, op_id=name+".turn")


def ring(name, center, hand, radius, bore, outer, back):
    loop = [(bore, back), (radius, back), (radius, outer), (bore, outer)]
    return lathe(name, center, hand, list(zip(loop, loop[1:]+loop[:1])))


def tire(name, center, hand, r, w):
    return lathe(name, center, hand, [
        [(224, -w+11), (224, w-11)],
        [(224, w-11), (241, w-1), (258, w+2), (281, w+2)],
        [(281, w+2), (r-19, w+2), (r, w-6), (r, w-29)],
        [(r, w-29), (r, -w+29)],
        [(r, -w+29), (r, -w+6), (r-19, -w-2), (281, -w-2)],
        [(281, -w-2), (258, -w-2), (241, -w+1), (224, -w+11)],
    ])


def wheel(model, axle, hand, x, r, w, track):
    name = "wheel."+axle+"."+side(hand)
    c = np.array([float(x), hand*track/2, float(r)])
    axis = (0, hand, 0)

    def disc(key, mat, radius, depth, length, dx=0., dz=0.):
        model.add("Wheels", mat, cylinder(name+"."+key, c+[dx, hand*depth, dz],
                                          axis, radius, length))

    def hoop(key, mat, *args):
        model.add("Wheels", mat, ring(name+"."+key, c, hand, *args))

    tyre = tire(name+".slick", tuple(c), hand, r, w)
    model.add("Tires", "rubber", tyre)
    for i, rr in enumerate((269, 285, r-27)):
        hoop(f"mould{i}", "tireEdge", rr, rr-1.7, w+2.5 if i < 2 else w+1, w-4)
    hoop("lip", "bronze", 231, 210, w-4, w-18)
    hoop("bead", "bright", 230, 226, w-3, w-5)
    hoop("barrel", "gunmetal", 225, 209, w-18, -w+15)
    hoop("rotor", "alloy", 183, 90, w-68, w-101)
    hoop("rotor.edge", "gunmetal", 187, 151, w-102, w-109)
    disc("hub", "graphite", 100, w-104, 38)
    disc("boss", "bronze", 61, w-70, 45)
    disc("lock", "trim", 42, w-25, 21)
    hoop("centre", "bright", 34, 30, w-1, w-6)
    disc("nut", "intake", 29, w-5, 5)
    model.add("Wheels", "crimson", block(name+".caliper", c+[-152, hand*(w-68), 14],
                                         (53, 47, 170), 18))
    for i in range(6):
        angle = (i*60+12)*math.pi/180
        def point(radius, advance, tangent):
            co, si = math.cos(angle), math.sin(angle)
            return c+[co*radius-si*tangent, hand*(w-advance), si*radius+co*tangent]
        # Each arm is a hollow-looking U section. The axial sweep carries the hub into the rim.
        for branch in (-1, 1):
            rails, deep = [], []
            for radius, inset, spread, thickness in ((46, 31, 9, 13),
                    (115, -1, 15, 10), (155, -4, 29, 8), (208, 13, 60, 7)):
                rails.append([point(radius, inset, branch*spread+k*thickness) for k in (-1, 1)])
                deep.append([point(radius, inset+21, branch*spread+k*(thickness+1)) for k in (-1, 1)])
            tag = name+f".arm{i}_{branch}"
            faces = [bezier(rails, tag+".front"), bezier(deep, tag+".back")]
            for k in (0, 1):
                faces.append(bezier([[a[k], b[k]] for a, b in zip(rails, deep)], tag+f".web{k}"))
            model.add("Wheels", "bronze", faces)
        for j in range(4):
            a = angle+j*math.pi/12
            disc(f"drill{i}_{j}", "gunmetal", 5.6, w-69, 1.7, 155*math.cos(a), 155*math.sin(a))
        disc(f"stud{i}", "bright", 5, w-66.5, 3, 79*math.cos(angle), 79*math.sin(angle))
    return tyre


def build(model):
    return [wheel(model, label, hand, x, radius, half, track)
            for label, x, radius, half, track in [("front", FRONT, 340, 150, 1682),
                                                  ("rear", REAR, 355, 155, 1670)]
            for hand in SIDES]
