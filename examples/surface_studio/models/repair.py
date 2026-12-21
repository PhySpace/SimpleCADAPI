# %% 01
"""A varying round, healed by extending the original neighbouring planes."""
import simplecadapi as s
from simplecadapi import ql

box = s.make_box_rsolid(40, 25, 40, op_id="block")
rail = next(e for e in ql.edges().resolve(box)
            if e.get_center().x > 19 and e.get_center().z > 39)

# %% 02
rounded = s.fillet_rsolid(box, [rail], 2, end_radius=6,
                          generated_faces_tag="taper", op_id="round")
patches = ql.faces().where(ql.tag("taper"))
assert len(patches.resolve(rounded)) == 1

# %% 03
result = s.defeature_rsolid(rounded, patches, op_id="heal")
assert len(ql.faces().resolve(result)) == 6
assert abs(result.get_volume() - box.get_volume()) < 1e-6
assert rounded.get_volume() < result.get_volume()
