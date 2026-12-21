# %% 01
"""An actual disappearing crease or soft emboss on a crowned carrier."""
import simplecadapi as s
from simplecadapi import ql

# The last three equal heights make both derivatives zero at the end.
decay = [1, 1, 1, 0, 0, 0]
base = [0, 0, -8, -24, -48, -80]
span, width, rise = 460, 175, 32

def panel(sign, profile):
    return s.make_bezier_surface_rface([
        [(span*i/5, sign*width*j/5, base[j] + rise*decay[i]*profile[j])
         for j in range(6)] for i in range(6)
    ])

def pair(profile):
    return [panel(sign, profile) for sign in (1, -1)]

plain = pair([0]*6)

# %% 02
sharp = pair([1, .40, .12, 0, 0, 0])
def ridge(face):
    return min(ql.edges().resolve(face), key=lambda e: abs(e.get_center().y))

def seam(parts):
    return s.inspect_surface_join_rcontinuity(
        parts[0], ridge(parts[0]), parts[1], samples=101
    )
crease = seam(sharp)

# %% 03
soft = pair([1, 1, .6, 0, 0, 0])
soft_join = seam(soft)
result = s.sew_faces_rshell(soft)

# %% 04
# End sections coincide with the reference skin over the entire width.
def end(face):
    return max(ql.edges().resolve(face), key=lambda e: e.get_center().x)

checks = [s.inspect_surface_join_rcontinuity(
    f, end(f), original, end(original), samples=101
) for sides in (sharp, soft) for f, original in zip(sides, plain)]

path = s.sample_curve_rcurvature(ridge(sharp[0]), 101)
heights = [p[2] for p in path["points"]]
assert abs(heights[-1]) < 1e-8 and abs(path["tangents"][-1][2]) < 1e-8
assert abs(path["curvatures"][-1]) < 1e-8
assert all(d["max_gap"] < 1e-8 and d["max_angle_deg"] < 1e-7 and
           d["max_curvature_jump"] < 1e-8 for d in checks)
assert crease["samples"][0]["angle_deg"] > 20
assert crease["samples"][-1]["angle_deg"] < 1e-6
assert soft_join["max_angle_deg"] < 1e-6
