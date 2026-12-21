"""Swept kidney intakes, projector recesses, light guides, centre duct and splitter."""
from functools import lru_cache

import numpy as np
import simplecadapi as s

from surface import SIDES, bezier, block, cubics, cylinder, ribbon, rod, side, skin


KIDNEY = [(20, 410), (36, 457), (110, 478), (307, 494), (407, 483), (465, 439),
          (494, 391), (449, 346), (351, 299), (205, 282), (63, 286), (21, 315)]
AIR = [(118, 121), (140, 228), (173, 242), (331, 247), (498, 259),
       (550, 236), (607, 126), (525, 110), (258, 107)]
FOG = [(645, 136), (621, 196), (589, 270), (643, 317), (761, 351),
       (851, 368), (881, 334), (902, 224), (904, 136), (832, 127)]


def profile(name, yz, depth, x):
    wire = s.make_periodic_spline_rwire(points=[(x, y, z) for y, z in yz], op_id=name+".loop")
    y, z = np.asarray(yz).T
    orient = np.sign(y@np.roll(z, -1) - z@np.roll(y, -1))
    face = s.make_face_from_wire_rface(wire=wire, normal=(orient, 0, 0), op_id=name+".profile")
    return s.extrude_rsolid(profile=face, direction=(1, 0, 0), distance=depth, op_id=name+".extrude")


def build(model, body, solid):
    # Resolve the original cap, before cutters remove the reference surface.
    front = lru_cache(None)(body.front_x)
    for sign in SIDES:
        name = "nose."+side(sign)
        def anchor(yz, advance=0):
            return [(front(y, max(z, 116.001))-advance, sign*y, z) for y, z in yz]

        def opening(label, boundary, thickness, back, inside, border):
            nonlocal solid
            key = name+"."+label
            p = np.asarray(boundary, float)
            mid = p.mean(axis=0)
            out = (p-mid)*(1 + np.array(thickness) / np.ptp(p, axis=0)) + mid
            cutter = profile(key, p*[sign, 1], back+92, -80)
            solid = s.cut_rsolid(solid, cutter, clean=False, skip_non_intersecting=False,
                                 on_split="error", op_id=key+".pierce")
            rim = anchor(p, 21)
            inner = [(back, sign*y, z) for y, z in (p-mid)*.83+mid]
            model.add("Intakes", border, ribbon(key+".rim", rim, anchor(out, 5), loop=True))
            model.add("Intakes", inside, ribbon(key+".duct", rim, inner, loop=True))
            model.add("Intakes", "intake", profile(key+".back", out*[sign, 1], 5, back-2))

        opening("kidney", KIDNEY, (32, 36), 296, "crimson", "trim")
        opening("driving_lamp", FOG, (34, 22), 411, "trim", "trim")
        # A continuous bellmouth across each half of the lower valance.
        rim = anchor(AIR, 22)
        mouths = [(0, 251), (104, 250), (281, 256), (472, 272), (543, 280), (602, 276)]
        model.add("Intakes", "intake", ribbon(name+".lower_inlet",
            anchor(mouths, 12), anchor([(y*1.112, 80) for y,z in mouths], 12)))
        duct = [(x-1, y, z*.96+9) for x, y, z in anchor(AIR, 8)]
        model.add("Intakes", "trim", ribbon(name+".lower_lip", rim, duct, loop=True))
        for i, z in enumerate([134, 186, 229]):
            pts = [(y, z) for y in (100, 237, 390, 515, 570 if i else 617)]
            a = anchor(pts, 16)
            b = [(x+4, y, zz+5) for x, y, zz in a]
            model.add("Intakes", "alloy", ribbon(name+f".blade{i}", a, b))

        for i, y in enumerate((75, 125, 175, 225, 275, 325, 375, 425)):
            model.add("Intakes", "graphite", block(name+f".fin{i}", (249, sign*y, 383), (39, 5, 156)))
        # Four independent auxiliary lamps set inside each bumper tunnel.
        for j in range(2):
            for i in range(2):
                y = 700+99*i+18*j
                z = 264-77*j+17*i
                tag = name+f".aux{i}{j}"
                centre = (front(y, z)+23, y*sign, z)
                model.add("Lighting", "amber", block(tag, centre, (25, 86, 56), 9))
                model.add("Lighting", "led", block(tag+".light", np.subtract(centre, (14, 0, 0)),
                                                   (6, 69, 19), 2))
        # The projector cover crosses the hood roll. Interpolate bands at constant lateral stations.
        rows = [(505, 504, 510), (552, 459, 541), (612, 442, 574),
                (729, 464, 622), (832, 503, 654), (890, 569, 661), (904, 616, 646)]
        def lens(y, z):
            return front(y, z)-16, y*sign, z
        samples = [[lens(y, z) for z in np.linspace(a, b, 4)] for y, a, b in rows]
        model.add("Lighting", "lamp", skin(name+".lens", cubics([r[0] for r in rows], samples)))
        # Two angular U-shaped LED guides per side.
        for i, path in enumerate([
            [(557, 513), (589, 478), (652, 479), (686, 508), (685, 552)],
            [(692, 552), (720, 505), (790, 526), (833, 576), (836, 618)],
            [(551, 528), (665, 568), (754, 605), (855, 643)],
        ]):
            pts = anchor(path, 31)
            model.add("Lighting", "led", [rod(name+f".light{i}.{j}", a, b, 6.6 if i < 2 else 5.)
                                          for j, (a, b) in enumerate(zip(pts, pts[1:]))])
        # Inner projector modules.
        for y, z in ((632, 526), (764, 575)):
            x = front(y, z)
            model.add("Lighting", "chrome", cylinder(name+f".projector{y}", (x-27, sign*y, z),
                                                      (1, 0, 0), 24, 14))
            model.add("Lighting", "smoke", cylinder(name+f".optic{y}", (x-29, sign*y, z),
                                                     (1, 0, 0), 20, 8))

    # A central lip with a dropped splitter and raised outer fences.
    model.add("Intakes", "trim", block("nose.vertical", (78, 0, 181), (68, 160, 171), 21))
    for sign in SIDES:
        key = "splitter."+side(sign)
        path = [(0, 0), (18, 380), (83, 660), (178, 860), (309, 985), (424, 1016), (538, 1012)]
        top = np.array([(x, sign*y, 69.) for x, y in path])
        bottom = top-[0, 0, 19]
        # A slight rake keeps the splitter plane off the underside.
        # Fill all the way to the wheel recess. The two halves meet on the centre plane.
        inside = [(528+10*i, y*.965, 78) for i, (_, y, z) in enumerate(top)]
        model.add("Aero", "carbon", ribbon(key+".plane", top, inside)+ribbon(key+".edge", top, bottom))
        model.add("Aero", "carbon", ribbon(key+".apron",
            [(x+33, y*.989, 71) for x,y,z in top], [(x+112, y*.956, 141) for x,y,z in top]))
    return solid
