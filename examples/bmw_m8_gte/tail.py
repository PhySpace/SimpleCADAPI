"""Rear lights, cut-off transom, diffuser and the suspended two-pylon rear aerofoil."""
import numpy as np
import simplecadapi as s
from simplecadapi import ql

from surface import SIDES, bezier, block, cubics, join_report, ribbon, sew, side, skin


def wing(model):
    # Upper skin. Bridge the two chordwise support surfaces across the span at G2.
    def span(x, z):
        return [(x+v, y, z+d) for y, v, d in
                [(-949, 24, 12), (-350, -8, -4), (350, -8, -4), (949, 24, 12)]]
    leading = bezier([span(4620, 1128), span(4635, 1111), span(4672, 1109), span(4710, 1110)],
                     "wing.leading")
    trailing = bezier([span(4890, 1138), span(4930, 1147), span(4985, 1164), span(5040, 1180)],
                      "wing.trailing")
    first = max(ql.edges().resolve(scope=leading), key=lambda e: e.get_center().x)
    last = min(ql.edges().resolve(scope=trailing), key=lambda e: e.get_center().x)
    bridge = s.make_face_blend_rface(
        s.SurfaceBoundary(first, "G2", leading), s.SurfaceBoundary(last, "G2", trailing),
        tension=(1., 1.), tolerance=1e-5, angular_tolerance=2e-5, curvature_tolerance=1e-6,
        op_id="wing.camber")
    for label, face, edge in [("wing entry", leading, first), ("wing exit", trailing, last)]:
        model.joins[label] = join_report(face, bridge, tuple(edge.get_center()), samples=101)
    model.add("Wing", "carbon", sew([leading, bridge, trailing], "wing.suction"))
    model.add("Wing", "trim", [
        bezier([span(4620, 1128), span(4720, 1139), span(4900, 1166), span(5040, 1180)], "wing.back"),
        bezier([span(5040, 1180), span(5040, 1195)], "wing.gurney")])
    for hand in SIDES:
        prefix = "wing."+side(hand)
        y = hand*949
        model.add("Wing", "carbon", skin(prefix+".fence", cubics([4585, 4650, 4820, 4980, 5082], [
            [(x, y, z), (x, y, h)] for x, z, h in [(4585,1090,1143), (4650,1071,1183),
                (4820,1061,1192), (4980,1061,1196), (5082,1067,1201)]])))
        pylon = [(4300, 843, 4450, 843), (4330, 970, 4462, 976),
                 (4397, 1128, 4514, 1097), (4495, 1180, 4560, 1124),
                 (4630, 1170, 4626, 1137), (4810, 1148, 4780, 1122)]
        def bracket(d):
            return [[(a, hand*(513+d), b), (c, hand*(513+d), e)] for a,b,c,e in pylon]
        pair = [list(cubics(np.arange(len(pylon)), bracket(d))) for d in (-10, 10)]
        for k, rows in enumerate(pair):
            model.add("Wing", "carbon", skin(prefix+f".support{k}", rows))
        for k in range(2):
            model.add("Wing", "graphite", skin(prefix+f".return{k}",
                [np.stack([a[:, k], b[:, k]], axis=1) for a,b in zip(*pair)]))


def build(model):
    wing(model)
    for hand in SIDES:
        prefix = "tail."+side(hand)
        # Bottom fascia returns around the side into the rear arches.
        sweep = [(4850, 0), (4841, 252), (4810, 486), (4747, 690), (4690, 811),
                 (4625, 910), (4420, 974), (4223, 1003)]
        half = [(x, y*hand, 498 if y < 700 else 452) for x, y in sweep]
        lip = [(x-4, y*hand*.996, 135) for x, y in sweep]
        model.add("Diffuser", "graphite", ribbon(prefix+".valance", half, lip))
        model.add("Diffuser", "intake", ribbon(prefix+".outlet",
            [(x+4, y*hand, 524) for x,y in sweep[:5]], [(x+8, y*hand, 594) for x,y in sweep[:5]]))
        # Rings of the tail lamp turn the corner into the rear fender.
        blade = [(4819, 313, 670, 695), (4811, 393, 610, 714), (4777, 596, 616, 715),
                 (4736, 713, 625, 720), (4689, 818, 641, 736), (4632, 899, 665, 743),
                 (4534, 948, 710, 777), (4420, 974, 759, 793)]
        def light(style, key, low, high, out):
            rows = [[(x+out, hand*(y+out*.36), a+f*(b-a)) for f in (low, high)] for x,y,a,b in blade]
            model.add("Lighting", style, skin(prefix+key, cubics(np.arange(len(rows)), rows)))
        light("wine", ".lens", 0, 1, 0)
        light("red", ".light", .17, .45, 6)
        light("chrome", ".reverse", .78, .88, 5)
        edge = [(x+4, hand*y*.92, h) for x,y,h in [(4660,0,951), (4665,310,947),
                (4640,625,923), (4520,900,872), (4300,1015,862)]]
        model.add("Coachwork", "pearl", ribbon(prefix+".kicker", edge,
                  [(x-100,y,z-45) for x,y,z in edge]) + ribbon(prefix+".return", edge,
                  [(x+25,y,z-60) for x,y,z in edge]))
        model.add("Diffuser", "carbon", bezier([[(4150, 0, 52), (4150, hand*934, 52)],
            [(4510, 0, 57), (4510, hand*933, 52)], [(4740, 0, 115), (4740, hand*907, 60)],
            [(4980, 0, 187), (4980, hand*899, 70)]], prefix+".ramp"))
    for i, y in enumerate((-886,-722,-601,-460,-260,-115,115,260,460,601,722,886)):
        z = 193-115*abs(y)/900
        model.add("Diffuser", "carbon", bezier([[(4220,y,41), (4220,y,100)],
            [(4978,y,44), (4978,y,z+65)]], f"diffuser.strake{i}"))
    model.add("Lighting", "red", block("tail.rain", (4866, 0, 432), (27, 138, 60), 8))
