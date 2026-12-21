# %% 01
"""A three-port pipe junction with a saddle fillet and two connected bores."""
import simplecadapi as s
from simplecadapi import ql

def tee(r, branch, extra, name):
    run = s.make_cylinder_rsolid(
        r, 140+2*extra, (-70-extra, 0, 0), axis=(1, 0, 0)
    )
    outlet = s.make_cylinder_rsolid(branch, 78+extra)
    return s.union_rsolid(run, outlet, op_id=name)

outer = tee(26, 19, 0, "outer")
saddle = [e for e in ql.edges().resolve(outer)
          if 12 < e.get_center().z < 26 and abs(e.get_center().x) < 21]

# %% 02
rounded = s.fillet_rsolid(outer, saddle, 9, op_id="saddle")

# %% 03
core = tee(22, 15, 2, "passage")
result = s.cut_rsolid(rounded, core, op_id="bore")
assert isinstance(result, s.Solid)

# %% 04
cutter = s.make_box_rsolid(160, 52, 140, (0, -26, -35))
section = s.cut_rsolid(result, cutter, op_id="section")

# Probe the actual B-rep, along the three axes and across both walls.
from simplecadapi._cpp import _occt as occ

def state(point):
    return occ.BRepClass3d_SolidClassifier(
        result.wrapped, occ.gp_Pnt(*point), 1e-6
    ).State()

path = [(x, 0, 0) for x in range(-69, 70)]
path += [(0, 0, z) for z in range(1, 78)]
assert all(state(p) == occ.TopAbs_OUT for p in path)
for x, z, r in [(-60, 0, 26), (60, 0, 26), (0, 67, 19)]:
    assert state((x, r-4.1, z)) == occ.TopAbs_OUT
    assert state((x, r+.1, z)) == occ.TopAbs_OUT
    assert state((x, r-3.9, z)) == state((x, r-.1, z)) == occ.TopAbs_IN
