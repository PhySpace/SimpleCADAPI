"""Crowned glasshouse with swept screen edges, body-colour rails and a narrow B-pillar."""
import numpy as np
from surface import HEIGHT, SIDES, bezier, cubics, join_report, rod, side

# Centre and outer x, crown z and reveal, half width of glass, base x/y/z,
# and fractional upper and lower limits of the side glass.
PILLARS = np.asarray([
    (1410, 1560,  771,  30, 733, 1580, 839, 724, .35, .65),
    (1510, 1650,  810,  25, 727, 1680, 839, 742, .35, .65),
    (1670, 1810,  893,  27, 704, 1760, 832, 744, .49, .63),
    (1940, 2030, 1028,  28, 666, 1960, 822, 735, .13, .79),
    (2240, 2280, 1142,  34, 613, 2240, 813, 749, .06, .82),
    (2365, 2390, 1175,  37, 596, 2370, 815, 763, .05, .83),
    (2660, 2668, 1209,  40, 586, 2680, 822, 785, .05, .85),
    (2795, 2803, HEIGHT, 40, 586, 2775, 824, 795, .05, .85),
    (2840, 2848, 1211,  40, 586, 2820, 825, 799, .05, .85),
    (3140, 3130, 1184,  42, 600, 3130, 833, 825, .07, .85),
    (3440, 3400, 1105,  44, 631, 3460, 850, 851, .10, .82),
    (3650, 3580, 1038,  39, 654, 3690, 860, 865, .22, .77),
    (3760, 3680, 1004,  38, 671, 3740, 862, 873, .41, .60),
    (3970, 3890,  941,  34, 716, 3990, 871, 867, .35, .66),
    (4110, 4050,  891,  33, 729, 4130, 885, 842, .34, .66),
], float)


def profile(data):
    x, xe, high, drop, width, xb, yb, zb, head, foot = data
    a = np.array([x, 0., high])
    edge = np.array([xe, width, high-drop])
    rail = edge + np.array([3., 51., -27.])
    sill = np.array([xb, yb, zb])
    crown = [a, a+[0, .34*width, 0], edge-[(xe-x)*.40, .27*width, -drop*.62], edge]
    arc = [edge, edge+[.038*(xe-x), 24., -3.], rail+[-.5, -10., 15.], rail]
    def glass(t):
        return (1-t)*rail + t*sill + [0, 35*t*(1-t), 0]

    def strip(r, t):
        # Elevate a quadratic side section to a cubic for a common longitudinal interpolation.
        start, end = glass(r), glass(t)
        d = sill-rail
        return [start, start+(t-r)*(d+[0, 35*(1-2*r), 0])/3,
                end-(t-r)*(d+[0, 35*(1-2*t), 0])/3, end]

    return [crown, arc, strip(0, head), strip(head, foot), strip(foot, 1)]


def build(model):
    rows = np.array([profile(station) for station in PILLARS])
    # Interpolated roof apex lies just forward of the level station.
    rows[:, :, :, 2] *= HEIGHT / 1212.1057045
    nets = list(cubics(PILLARS[:, 0], rows))
    faces = {}
    for sign in SIDES:
        for i, net in enumerate(nets):
            for j, points in enumerate(net.transpose(1, 0, 2, 3)):
                face = bezier(points*[1, sign, 1], f"canopy.{side(sign)}.s{i}.{j}")
                faces[sign, i, j] = face
                if j == 0:
                    style = "glass" if i < 5 or i >= 9 else "roof"
                elif j == 3 and 2 <= i < 12:
                    style = "trim" if i == 7 else ("smoke" if i > 7 else "glass")
                else:
                    style = "pearl"
                model.add("Canopy", style, face)
    for label, i, j in (("windscreen", 2, 0), ("roof", 6, 0), ("side glass", 5, 3)):
        model.joins[label] = join_report(faces[1, i, j], faces[1, i+1, j], nets[i][-1, j].mean(axis=0))
    # The wiper pivots at the cowl and follows the rake of the windscreen.
    model.add("Trim", "trim", [rod("wiper.lower", (1491, 14, 809), (1738, 10, 946), 10),
                              rod("wiper.blade", (1652, 3, 908), (2150, -5, 1126), 6)])
