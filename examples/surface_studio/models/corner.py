# %% 01
"""Rebuild both corners and the long front transition on a rounded enclosure."""
import simplecadapi as s
from simplecadapi import ql

faces = ql.faces().resolve
edges = ql.edges().resolve
stock = s.make_box_rsolid(100, 60, 44, op_id="blank")
seeds = [e for e in edges(stock) if e.get_center().z > 1]

# %% 02
rounded = s.fillet_rsolid(stock, seeds, 14, op_id="round")
# Front top band and both three-way caps, leaving the other fillets.
removed = [f for f in faces(rounded)
           if f.get_center().y < -16 and f.get_center().z > 30]
assert len(removed) == 3

# %% 03
skin = s.open_shell_rshell(rounded, removed, op_id="open")
front = min(faces(skin), key=lambda f: f.get_center().y)
top = max(faces(skin), key=lambda f: f.get_center().z)
a = max(edges(front), key=lambda e: e.get_center().z)
b = min(edges(top), key=lambda e: e.get_center().y)

# %% 04
rails = [s.SurfaceBoundary(a, "G2", front),
         s.SurfaceBoundary(b, "G2", top)]
band = s.make_face_blend_rface(
    *rails, tension=(1.15, 1.15), op_id="front.blend"
)
bridged = s.sew_faces_rshell([skin, band])
assert len(s.free_boundaries_rwirelist(bridged)) == 2

# %% 05
settings = s.SurfaceFillingSettings(
    degree=4, points_per_curve=25, iterations=1,
    tolerance_3d=1e-7, tolerance_2d=1e-7,
    angular_tolerance=1e-5, max_degree=14, max_segments=64,
)

def corner(side):
    rim = []
    for face in [*faces(skin), band]:
        for edge in edges(face):
            x, y, z = edge.get_center()
            if side*x > 35.99 and y < -15.99 and z > 29.99:
                rim.append(s.SurfaceBoundary(edge, "G1", face))
    assert len(rim) == 3
    cap = s.make_surface_patch_rface(
        rim, settings=settings, op_id=f"cap.{side}"
    )
    return rim, cap

left, right = corner(-1), corner(1)
caps = [left[1], right[1]]

def check(boundary, patch):
    return s.inspect_surface_join_rcontinuity(
        boundary.support, boundary.edge, patch, samples=101
    )

band_joins = [check(r, band) for r in rails]
cap_joins = [check(r, patch) for rim, patch in (left, right) for r in rim]
assert max(j["max_curvature_jump"] for j in band_joins) < 1e-6
assert max(j["max_gap"] for j in cap_joins) < 1e-5
assert max(j["max_angle_deg"] for j in cap_joins) < .002

# %% 06
closed = s.sew_faces_rshell([skin, band, *caps], tolerance=1e-5)
assert not s.free_boundaries_rwirelist(closed)
result = s.make_solid_from_shell_rsolid(closed, op_id="finish")

# Measure the two actual incident faces of each shared edge after sewing.
from math import dist

def on_result(boundary):
    near = [e for e in edges(result)
            if dist(e.get_center(), boundary.edge.get_center()) < 1e-4]
    assert len(near) == 1
    edge = near[0]
    side1, side2 = edge.get_incident_faces()
    return s.inspect_surface_join_rcontinuity(
        side1, edge, side2, edge, samples=101
    )

final_band = [on_result(r) for r in rails]
final_caps = [on_result(r) for rim, _ in (left, right) for r in rim]
assert max(j["max_gap"] for j in final_caps + final_band) < 1e-5
assert max(j["max_angle_deg"] for j in final_caps + final_band) < .002
assert max(j["max_curvature_jump"] for j in final_band) < 1e-6
