"""Round-2 headless probes for module D (no browser, no kernel).

`resolve_ql` uses eval() on a string returned by the SDK's own
`simplecadapi.editor.selection.selector_expression`. That string is a fixed,
trusted template that interpolates only the QL type name and numeric
tolerances (no user/network data), so eval of it is safe here. It is used only
to run the exact code the editor would write into the notebook cell.
"""
import simplecadapi as scad
import simplecadapi.scene.preview as pv
from simplecadapi.editor.selection import selector_expression
from simplecadapi.scene.compiler import _surface_geometry, _vec

def face_info(face):
    return {
        "geometry": _surface_geometry(face),
        "properties": {"area": face.get_area(), "centroid": list(_vec(face.get_center()))},
    }

def resolve_ql(expr_str, scope):
    sel = eval(expr_str, {"scad": scad})  # see module docstring
    return sel.resolve(scope)

print("=" * 70)
print("T1: two instances of one part share entity_id (definition-scoped)")
print("=" * 70)
part = scad.make_part_rpart(part_id="P", body=scad.make_box_rsolid(10, 10, 10))
asm = scad.make_assembly_rassembly("A")
asm = scad.add_component_rassembly(asm, part, component_id="c0",
                                  placement=scad.make_placement_rplacement(origin=(0, 0, 0)))
asm = scad.add_component_rassembly(asm, part, component_id="c1",
                                  placement=scad.make_placement_rplacement(origin=(50, 0, 0)))
scene = pv.compile_preview(asm)
print("parts keys:", list(scene.parts))
for n in scene.nodes:
    print("  node_id=", n.node_id, " part_key=", n.part_key, " def=", n.definition_id)
key = next(iter(scene.parts))
pp = scene.parts[key]
topos = sorted(g[0] for g in pp.face_groups)
face_ids = [f"entity/P/face/{t}" for t in topos]
print("sample face entity_ids:", face_ids[:3])
print("=> both nodes share part_key, so identical entity ids; only node_id differs")

print()
print("=" * 70)
print("T2: QL from a picked face has no instance; resolves against the SOLID")
print("=" * 70)
solid = part.body
faces = scad.ql.faces().resolve(solid)
print("solid has", len(faces), "faces")
target = next(f for f in faces if abs(f.get_center().x - 5) < 0.01)
expr = selector_expression("face", face_info(target)["properties"], face_info(target)["geometry"])
print("QL expr (trimmed):", expr.strip().replace("\n", " ")[:150])
res = resolve_ql(expr, solid)
print("resolves against solid ->", len(res), "face(s), center=",
      [tuple(round(v, 2) for v in f.get_center()) for f in res])
print("=> QL api has no occurrence/instance concept (Scope is Shape or [Shape])")

print()
print("=" * 70)
print("T3 (F-04): sub-mm symmetric faces collide in the fixed 0.1mm tolerance")
print("=" * 70)
for w in (10.0, 0.1, 0.05):
    b = scad.make_box_rsolid(w, 10, 10)
    fs = scad.ql.faces().resolve(b)
    plus_x = next(f for f in fs if f.get_center().x > 0)
    expr = selector_expression("face", face_info(plus_x)["properties"], face_info(plus_x)["geometry"])
    try:
        res = resolve_ql(expr, b)
        n = len(res)
    except Exception as e:
        n = f"ERR {type(e).__name__}: {str(e)[:100]}"
    print(f"  box width={w}: +X face QL resolved -> {n}")

print()
print("=" * 70)
print("T4 (param change): geometry QL goes stale when the face moves")
print("=" * 70)
b = scad.make_box_rsolid(10, 10, 10)
top = next(f for f in scad.ql.faces().resolve(b) if f.get_center().z > 0)
expr = selector_expression("face", face_info(top)["properties"], face_info(top)["geometry"])
print("top-face QL (trimmed):", expr.strip().replace("\n", " ")[:150])
for label, b2 in (("height 10->12 (top face z 5->6)", scad.make_box_rsolid(10, 10, 12)),
                  ("width 10->10.2 (area +2%, center same)", scad.make_box_rsolid(10.2, 10, 10))):
    try:
        res = resolve_ql(expr, b2)
        print(f"  {label} -> {len(res)} face(s)")
    except Exception as e:
        print(f"  {label} -> ERR {type(e).__name__}: {str(e)[:100]}")

print()
print("=" * 70)
print("T5 (F-03): entity_info has no 'source' (feature provenance)")
print("=" * 70)
info = pv.entity_info(scene, face_ids[0])
print("entity_info keys:", sorted(info.keys()))
print("has 'source':", "source" in info)
