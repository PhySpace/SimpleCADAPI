"""Longitudinal master sections, sewn exterior and the four machined wheel openings."""
import numpy as np
import simplecadapi as s
from simplecadapi import ql
from scipy.interpolate import CubicSpline
from scipy.optimize import brentq

from surface import FRONT, REAR, SIDES, WIDTH, bezier, close, cubics, join_report, section, side

# Fuselage centre x, side x, half-beam, hood/deck z, fender crown z, shoulder z, rocker inset.
# Stations cluster near the nose roll-under, each axle and the rear cutoff.
STATIONS = np.array([
    [  86,  377,  958,  532,  629,  540,  4],
    [ 129,  418,  975,  585,  660,  562,  6],
    [ 245,  492,  991,  640,  691,  591,  9],
    [ 477,  627, 1008,  692,  738,  634, 12],
    [ 850,  920, 1017,  738,  774,  677, 19],
    [1220, 1245, 1000,  778,  790,  669, 43],
    [1510, 1516,  962,  806,  785,  645, 71],
    [1850, 1850,  907,  819,  785,  638, 47],
    [2410, 2410,  895,  842,  821,  664, 35],
    [2900, 2900,  912,  869,  856,  692, 48],
    [3350, 3350,  972,  891,  886,  733, 50],
    [3750, 3800, 1023,  901,  906,  768, 11],
    [4090, 4130, 1009,  912,  902,  762, 12],
    [4450, 4380,  978,  923,  880,  726, 28],
    [4700, 4545,  939,  922,  859,  702, 33],
    [4800, 4610,  907,  904,  838,  684, 35],
    [4830, 4643,  879,  866,  800,  646, 38],
], float)
TIMES = STATIONS[:, :2].mean(axis=1)
FLOOR = 116.
TOP = 4


def transverse(row):
    xc, xs, w, c, f, shoulder, recess = row
    def p(y, z, sweep=None):
        return np.array([xc + (xs-xc)*(y**2.65 if sweep is None else sweep), w*y, z])

    # Piecewise transverse rails place the concave hood valley inboard of the wheel crown.
    center = p(0, c)
    crease = p(.51, .81*c+.19*f-14)
    peak = p(.793, f)
    roll = p(.942, .69*f+.31*shoulder)
    flank = p(1, shoulder)
    bottom = np.array([xs, w-recess, FLOOR])
    c1 = np.array([(xs-xc)*.093, .130*w, 4.])
    c2 = np.array([(xs-xc)*.113, .073*w, 0.])
    c3 = np.array([(xs-xc)*.070, .033*w, .182*(shoulder-f)])
    turn = np.array([0., .0008*w, .245*(shoulder-f)])
    # Two side spans add a shallow waist below the upper character line.
    waist = np.array([xs, w-recess*.46-7, FLOOR+.36*(shoulder-FLOOR)])
    ctrl = np.array([0., -recess*.15, -.112*(shoulder-FLOOR)])
    return np.array([
        [center, p(.17, c, 0), crease-c1, crease],
        [crease, crease+c1*.70, peak-c2, peak],
        [peak, peak+c2*.84, roll-c3, roll],
        [roll, roll+c3*.77, flank-turn, flank],
        [flank, flank+turn*2.3, waist-ctrl*1.35, waist],
        [waist, waist+ctrl, bottom+[0, -4, 56], bottom],
    ])


def end_net(row, band, half):
    """Four-sided transom, bounded by the same side curves as the upper surface."""
    net = row[band]
    flank = row[TOP, 0]
    profiles = []
    for sx, sy, sz in row[TOP+half]:
        f = (sz-FLOOR)/(flank[2]-FLOOR)
        layer = net.copy()
        layer[:, 1] *= sy/flank[1]
        layer[:, 2] = FLOOR + f*(net[:, 2]-FLOOR)
        profiles.append(layer)
    return np.array(profiles)


class Body:
    def __init__(self):
        self.rows = np.array([transverse(station) for station in STATIONS])
        # Normalize the interpolated envelope, including its slight crown between stations.
        self.rows[..., 1] *= WIDTH / 2 / 1023.950118275701
        self.curve = CubicSpline(TIMES, self.rows, bc_type="natural")
        self.nets = list(cubics(TIMES, self.rows))

    def point(self, station, span):
        return section(self.curve(station), span)

    def at_x(self, x, span):
        u = brentq(lambda t: self.point(t, span)[0]-x, TIMES[0], TIMES[-1])
        return self.point(u, span)

    def roofline(self, x, y):
        span = brentq(lambda t: self.at_x(x, t)[1]-abs(y), 0., 4.)
        return self.at_x(x, span)[2]

    def flank(self, x, z):
        row = self.curve(brentq(lambda t: self.curve(t)[4, 0, 0]-x, TIMES[0], TIMES[-1]))
        k = brentq(lambda t: section(row, t)[2]-z, 2., 6.)
        return section(row, k)[1]

    def front_x(self, y, z):
        row = self.rows[0]
        # Invert the forward cap or the adjoining hood at a lamp or grille attachment.
        def eval_at(r, yy):
            return section(r, brentq(lambda t: section(r, t)[1]-yy, 0., 4.))
        yy = abs(y)
        p = eval_at(row, yy)
        if z <= p[2]:
            def point(t):
                r = np.stack([section([end_net(row, j, k) for k in (0, 1)], t)
                              for j in range(TOP)])
                return eval_at(r, yy)
            return point(brentq(lambda t: point(t)[2]-z, 0., 2.))[0]
        t = brentq(lambda u: eval_at(self.curve(u), yy)[2]-z, TIMES[0], TIMES[5])
        return eval_at(self.curve(t), yy)[0]

    def build(self, model):
        faces = []
        deck = {}
        for sign in SIDES:
            flip = np.array([1, sign, 1])
            half = side(sign)
            for i, strip in enumerate(self.nets):
                for j in range(6):
                    face = bezier(strip[:, j]*flip, f"body.{half}.s{i}.rail{j}")
                    faces.append(face)
                    deck[sign, i, j] = face
                # Project the four upper spans onto the floor. Its perimeter coincides
                # with the rocker, including the swept nose and rear overhang.
                for j in range(TOP):
                    floor = np.array([end_net(row, j, 1)[-1] for row in strip])
                    faces.append(bezier(floor*flip, f"floor.{half}.s{i}.rail{j}"))
            for front, row in zip(("nose", "tail"), [self.rows[0], self.rows[-1]]):
                for j in range(TOP):
                    for k in (0, 1):
                        faces.append(bezier(end_net(row, j, k)*flip, f"{front}.{half}.{j}.{k}"))
        for label, i, j in [("bonnet", 3, 0), ("front arch", 3, 2), ("door", 7, 4),
                            ("rear quarter", 10, 3), ("deck", 13, 1)]:
            point = self.nets[i][-1, j].mean(axis=0)
            model.joins[label] = join_report(deck[1, i, j], deck[1, i+1, j], point)
        solid = close(faces, "coachwork")
        print("  closed body", len(faces), "faces", flush=True)
        for label, x, radius, high in (("front", FRONT, 362, 718), ("rear", REAR, 374, 746)):
            for sign in SIDES:
                name = "arch." + label + "." + side(sign)
                tool = s.make_box_rsolid(width=2*radius+12, height=575, depth=high+80,
                    bottom_face_center=(x, sign*853, -80), top_face_tag="arch.deck",
                    front_face_tag="arch.forward", back_face_tag="arch.aft", op_id=name+".tool")
                upper = ql.faces().where(ql.tag(pattern="arch.deck")).exactly(count=1)
                ends = ql.faces().where(ql.or_(ql.tag(pattern="arch.forward"), ql.tag(pattern="arch.aft")))
                edges = upper.shared_boundary(other=ends, to_kind="edge").exactly(count=2)
                rounded = s.fillet_rsolid(solid=tool, edges=edges, radius=radius, op_id=name+".corners")
                solid = s.cut_rsolid(solid, rounded, skip_non_intersecting=False, on_split="error",
                                     clean=False, op_id=name+".cut")
        return solid
