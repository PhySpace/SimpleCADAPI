# %% 01
"""One inner trim on a cylinder, restored without refitting the surface."""
from math import asin
import simplecadapi as s
from simplecadapi import ql

blank = s.make_cylinder_rsolid(30, 60)
tool = s.make_box_rsolid(40, 30, 24, (0, 30, 18))
cut = s.cut_rsolid(blank, tool)
wall = max(ql.faces().resolve(cut), key=lambda f: f.get_area())
rim = [e for e in ql.edges().resolve(wall) if e.get_center().y > 20]

# %% 02
patch = s.make_patch_from_hole_rface(wall, rim[0], op_id="restore")
assert abs(patch.get_area() - 30 * 2 * asin(2/3) * 24) < 1e-6
checks = [s.inspect_surface_join_rcontinuity(wall, e, patch, samples=101)
          for e in rim]
assert max(d["max_gap"] for d in checks) < 1e-8

# %% 03
result = s.sew_faces_rshell([wall, patch], tolerance=1e-6)
assert len(s.free_boundaries_rwirelist(result)) == 2
