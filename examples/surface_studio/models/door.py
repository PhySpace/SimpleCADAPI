# %% 01
"""Compare three shoulder transitions on the same crowned outer door panels."""
import simplecadapi as s
from simplecadapi import ql

# Each row is a longitudinal cubic. z rises toward the rear quarter.
def row(z, depth, inset=0):
    return [(-540+inset, depth+40, z),
            (-240, depth-26, z+10),
            (180, depth-38, z+30),
            (510-inset/3, depth+18, z+70)]

lower = s.make_bezier_surface_rface([
    row(0, 35, 28), row(75, -12, 8), row(315, -30), row(424, -29),
], op_id="door.lower")
upper = s.make_bezier_surface_rface([
    row(548, -58), row(577, -54), row(628, -32), row(650, 0),
], op_id="door.upper")
a = max(ql.edges().resolve(lower), key=lambda e: e.get_center().z)
b = min(ql.edges().resolve(upper), key=lambda e: e.get_center().z)

def join(order):
    patch = s.make_face_blend_rface(
        s.SurfaceBoundary(a, order, lower),
        s.SurfaceBoundary(b, order, upper),
        tension=(1., 1.), angular_tolerance=1e-6, curvature_tolerance=1e-7, op_id="shoulder."+order,
    )
    checks = [s.inspect_surface_join_rcontinuity(f, e, patch, samples=101)
              for f, e in [(lower, a), (upper, b)]]
    return patch, checks

# %% 02
g0, gaps = join("G0")
assert max(c["max_angle_deg"] for c in gaps) > 5

# %% 03
g1, tangent = join("G1")
assert max(c["max_angle_deg"] for c in tangent) < .001
assert max(c["max_curvature_jump"] for c in tangent) > .001

# %% 04
g2, smooth = join("G2")
assert max(c["max_gap"] for c in smooth) < 1e-6
assert max(c["max_angle_deg"] for c in smooth) < .001
assert max(c["max_curvature_jump"] for c in smooth) < 1e-5
result = s.sew_faces_rshell([lower, g2, upper], tolerance=2e-6)

# %% 05
# Window, roof rail and handle are separate reference geometry.
roof = [(-209, 128, 966), (-41, 149, 1012),
        (219, 156, 1021), (462, 133, 995)]
sill = row(650, 0)
glass = s.make_bezier_surface_rface([sill, roof])
def shift(points, dx, dy, dz):
    return [(x+dx, y+dy, z+dz) for x, y, z in points]

frame = [
    s.make_bezier_surface_rface([roof, shift(roof, 0, 4, 22)]),
    s.make_bezier_surface_rface([sill, shift(sill, 0, -4, 15)]),
]
for i, dx in [(0, 23), (-1, -42)]:
    side = [sill[i], roof[i]]
    frame.append(s.make_bezier_surface_rface([side, shift(side, dx, -8, 0)]))
blank = s.make_box_rsolid(168, 38, 28, (308, -64, 612))
handle = s.fillet_rsolid(blank, ql.edges(), 12, op_id="handle")
