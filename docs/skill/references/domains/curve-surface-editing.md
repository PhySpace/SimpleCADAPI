# Editing curves and surfaces

**Read when:** you need to remove faces, rebuild a transition, measure a seam or reshape a spline.
Each modelling operation returns a new shape and keeps its inputs intact.

## Choose the result you need

| Goal | Operation | Check |
| --- | --- | --- |
| Leave an opening | [open_shell_rshell](../docs/api/open_shell_rshell.md) | The retained faces form one connected skin. No thickness is added. |
| Remove a round or pocket and close the solid | [defeature_rsolid](../docs/api/defeature_rsolid.md) | Select the complete feature. The neighbours must extend far enough to meet. |
| Vary a round from one end to the other | [fillet_rsolid](../docs/api/fillet_rsolid.md) with `end_radius` | Use independent open edges. The underlying curve parameter sets the direction. |
| Recover a cutout on a single surface | [make_patch_from_hole_rface](../docs/api/make_patch_from_hole_rface.md) | One rim edge identifies the whole inner loop. The patch reuses the carrier and trims. |
| Span two open edges | [make_face_blend_rface](../docs/api/make_face_blend_rface.md) | Check which ends pair up. Adjust tension independently on each side. |
| Close a gap between several faces | [make_surface_patch_rface](../docs/api/make_surface_patch_rface.md) | Set a constraint on each edge. For simple position-only fills see [fill_holes_rshell](../docs/api/fill_holes_rshell.md). |

Use [SurfaceBoundary](../docs/api/SurfaceBoundary.md) to specify what must match on one edge.
G0 fixes position. G1 also matches the tangent plane. G2 adds curvature matching. G1 and G2 require
the actual owning face. On a shared edge, choose the face you intend to continue into the gap.

## Rebuild an intersecting fillet

This box has a long front round and two three-way corners. Remove those three faces, bridge the
remaining top and front edges at G2, then cap the two triangular gaps at G1. The coordinate tests
below depend on this box's dimensions. For a family of models, select by operation, role or tag
where possible. Keep distinct `op_id` values for the steps you want to reference later.

```python
import simplecadapi as s

faces, edges = s.ql.faces().resolve, s.ql.edges().resolve
stock = s.make_box_rsolid(100, 60, 44, op_id="blank")
rounded = s.fillet_rsolid(stock, [e for e in edges(stock) if e.get_center().z > 1],
                          14, op_id="round")
remove = [f for f in faces(rounded) if f.get_center().y < -16 and f.get_center().z > 30]
assert len(remove) == 3
skin = s.open_shell_rshell(rounded, remove, op_id="open")

front = min(faces(skin), key=lambda f: f.get_center().y)
top = max(faces(skin), key=lambda f: f.get_center().z)
rails = [s.SurfaceBoundary(max(edges(front), key=lambda e: e.get_center().z), "G2", front),
         s.SurfaceBoundary(min(edges(top), key=lambda e: e.get_center().y), "G2", top)]
band = s.make_face_blend_rface(*rails, tension=(1.15, 1.15), op_id="bridge")
assert len(s.free_boundaries_rwirelist(s.sew_faces_rshell([skin, band]))) == 2

settings = s.SurfaceFillingSettings(
    degree=4, points_per_curve=25, iterations=1, tolerance_3d=1e-7,
    tolerance_2d=1e-7, angular_tolerance=1e-5, max_degree=14, max_segments=64,
)
caps, cap_edges = [], []
for side in (-1, 1):
    loop = []
    for face in [*faces(skin), band]:
        for edge in edges(face):
            x, y, z = edge.get_center()
            if side * x > 35.99 and y < -15.99 and z > 29.99:
                loop.append(s.SurfaceBoundary(edge, "G1", face))
    assert len(loop) == 3
    cap_edges.extend(loop)
    caps.append(s.make_surface_patch_rface(loop, settings=settings, op_id=f"cap.{side}"))

closed = s.sew_faces_rshell([skin, band, *caps], tolerance=1e-5)
assert not s.free_boundaries_rwirelist(closed)
result = s.make_solid_from_shell_rsolid(closed, op_id="finish")
```

## Check the seams

1. Before sewing, call [inspect_surface_join_rcontinuity](../docs/api/inspect_surface_join_rcontinuity.md)
   on each support edge and its new face. Use `target_edge` if the opposite trim is ambiguous. Check
   `max_gap` in model units. For G1 and G2 check `max_angle_deg` in degrees. For G2 also check
   `max_curvature_jump` in inverse model units. The blend's `angular_tolerance` is in **radians**.
2. Sweep reflected stripes across each join from several directions. A jump can reveal a normal change.
   A change in stripe direction or spacing can reveal a curvature change. Check the corresponding
   samples on the analytic faces, since coarse display meshes can introduce apparent breaks.
3. [Sew the faces](../docs/api/sew_faces_rshell.md) at a tolerance consistent with the measured gaps.
   Check [free boundaries](../docs/api/free_boundaries_rwirelist.md) and
   [make a solid](../docs/api/make_solid_from_shell_rsolid.md) when the part should enclose a volume.
   Sewing may change the trims. Repeat the measurements on the shared edges of the final body.

The following check continues the example above. The limits are specific to this part in millimetres.
The two rails have a G2 target. The other six joins have a G1 target.

```python
from math import dist

def measured_join(boundary):
    near = [e for e in edges(result)
            if dist(e.get_center(), boundary.edge.get_center()) < 1e-4]
    assert len(near) == 1
    edge = near[0]
    first, second = edge.get_incident_faces()
    return s.inspect_surface_join_rcontinuity(first, edge, second, edge, samples=101)

for boundary in [*rails, *cap_edges]:
    report = measured_join(boundary)
    assert report["max_gap"] < 1e-5
    assert report["max_angle_deg"] < 0.002
    if boundary.continuity == "G2":
        assert report["max_curvature_jump"] < 1e-6
```

A finite set of samples can miss a local defect. Increase the density around suspect regions.
Check the interior of the face under moving stripes too. Boundary continuity alone cannot establish
the fairness of the entire surface. Adjust the [plate settings](../docs/api/SurfaceFillingSettings.md)
or the two blend tensions and repeat the checks when needed.

## When to edit control points

- A freeform face or spline edge is close but must be adjusted locally ("lift this corner", "flatten this edge").
- A surface needs more control in one region: insert a knot there, then move the new poles.
- An analytic face or edge (plane, cylinder, line, arc) must become freeform so it can be bent.

## When to rebuild the construction

- The shape is better rebuilt from its inputs: change the profile / point grid / curve network of the constructor
  instead (parametric intent stays in the constructor's arguments).
- A face that is part of a solid must stay part of a closed body: an edit returns a free face (no shell or solid is
  rebuilt around it). Sew the edited faces again (`sew_faces_rshell`, `make_solid_from_shell_rsolid`) when needed.

## The loop: read, edit, check

1. `inspect_curve_rcurvedata(edge)` / `inspect_surface_rsurfacedata(face)`: degree(s), `poles`, `weights`, knots,
   multiplicities, domain, `editable`, `trimmed`. Pole indices are 0-based; a surface's `poles` are rows along U, each
   row along V (the shape `make_bezier_surface_rface` takes). Coordinates are in the current coordinate system.
2. If `editable` is false (`type` is `line`, `circle`, `plane`, `cylinder`, ...), convert explicitly:
   `convert_to_bspline_redge` / `convert_to_bspline_rface` (recorded; the shape does not change). The edits refuse
   analytic geometry with a message naming the conversion; nothing converts silently.
3. Edit (each recorded, each returns a new shape):

| Goal | Curve (Edge) | Surface (Face) |
| --- | --- | --- |
| Move some poles | `move_curve_poles_redge(e, {1: (x, y, z)})` | `move_surface_poles_rface(f, {(1, 2): (x, y, z)})` |
| Set all poles | `set_curve_poles_redge(e, poles)` | `set_surface_poles_rface(f, grid)` |
| Weights (rational) | `set_curve_weights_redge(e, ws)` | `set_surface_weights_rface(f, ws_grid)` |
| Local control | `insert_curve_knot_redge(e, t, multiplicity=1)` | `insert_surface_knot_rface(f, "U", u)` |
| Smoother / more poles | `elevate_curve_degree_redge(e, 4)` | `elevate_surface_degree_rface(f, u_degree=3)` |
| Refit (degree, pole count or tolerance) | `rebuild_curve_redge(e, 3, 8)` | `rebuild_surface_rface(f, 3, 3, 6, 6)` |

4. Check: `inspect_*` again; `sample_curve_rcurvature(edge, 64)` for a curvature comb (points, normals,
   curvatures, `max_curvature`); `sample_surface_risocurves(face, 5, 5)` for isocurves clipped to the trimming.

Knot insertion and degree elevation never change the shape (only the control net). A knot parameter must lie strictly
inside the edge's `parameter_range` / the surface's `domain`; the knot's total multiplicity is at most the degree.

## Trimmed faces

A trimmed face (holes, an outer loop that is not the surface's own boundary) keeps its trimming exactly: the loops stay
where they are in (u, v), and the 3D boundary edges are recomputed on the edited surface. So a hole moves with the
surface as it bends. `rebuild_surface_rface` keeps the parametrisation for the same reason. An edit that makes the
boundary invalid (folds the surface over itself) fails with the operation's error; nothing is returned half-built.

## Tags and references for control point edits

A control point edit records the face and its boundary edges as `modified` (continuation). A tag assigned with
`apply_tag_rselection` on the face or on one of its edges, and a stable reference (`scad.ref`), follow the
entity through any chain of edits (with or without a `GraphSession`), and `ql.tag(...)` finds it on the result.
`tag_prefix=` only names the result of the operation it is passed to (`<prefix>.face` / `<prefix>.edge`), as for every
other operation: name the entities that must keep their name with `apply_tag_rselection`.

```python
face = scad.make_bezier_surface_rface(grid)
face = scad.apply_tag_rselection(face, [face], "skin")    # a name that follows the face
data = scad.inspect_surface_rsurfacedata(face)            # degrees, poles, knots ...
face = scad.insert_surface_knot_rface(face, "U", 0.5)      # one more row of poles
face = scad.move_surface_poles_rface(face, {(2, 1): (1.0, 1.0, 2.5)})
assert ql.faces().where(ql.tag("skin")).exactly(1).resolve(face)
```

Read the API page of each operation under `references/docs/api/` before the first call.
