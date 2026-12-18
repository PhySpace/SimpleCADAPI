"""Recognise length variables that translate the whole feature graph without deforming it."""
from ..placement import common_displacement

# World coordinates which anchor the geometry of a node. Local sketch coordinates,
# radii, dimensions, directions and constraints must be independent of the datum.
POINTS = {
    "make_sketch_rsketch": ("plane.origin",),
    "make_box_rsolid": ("bottom_face_center",),
    "make_cylinder_rsolid": ("bottom_face_center",),
    "make_cone_rsolid": ("bottom_face_center",),
    "make_sphere_rsolid": ("center",),
    "make_line_redge": ("start","end"),
    "make_spline_redge": ("control_points",),
    "make_revolve_rsolid": ("origin",),
    "make_rotate_rshape": ("origin",),
    "make_mirror_rshape": ("plane_origin",),
}
RELATIVE = {
    "make_face_from_sketch_rface","make_face_from_wire_rface","make_extrude_rsolid",
    "make_select_redge","make_select_rwire","make_select_rface","make_select_rsolid",
    "make_union_rsolid","make_cut_rsolid","make_intersect_rsolid","make_wire_from_edges_rwire",
    "make_fillet_rsolid","make_chamfer_rsolid","make_loft_rsolid","make_part_rpart",
}


def _inputs(nodes):
    points=[]
    local=set()

    def visit(value):
        if isinstance(value,list):
            for item in value:
                visit(item)
        elif isinstance(value,dict):
            if "expr_id" in value:
                local.add(value["expr_id"])
            else:
                for item in value.values():
                    visit(item)

    for node in nodes:
        op=node["op"]
        if op not in POINTS and op not in RELATIVE and not op.startswith(("add_","make_constrain_")):
            return [],set()
        refs=dict(node.get("param_exprs") or {})
        if op=="make_mirror_rshape" and not refs:
            # Translating in a fixed mirror plane commutes with reflection.
            continue
        for field in POINTS.get(op,()):
            if field=="plane.origin":
                plane=dict(refs.pop("plane",None) or {})
                value=plane.pop("origin",None)
                visit(plane)
            else:
                value=refs.pop(field,None)
            if not value:
                return [],set()
            if field=="control_points":
                if len(node['params'][field])!=len(value):
                    return [],set()
                points.extend(value)
            else:
                points.append(value)
        # The embedded sketch duplicates its construction nodes, including its plane.
        if op=="make_face_from_sketch_rface":
            refs.pop("sketch",None)
        visit(refs)
    return points,local


def datums(nodes, graph):
    """Return only proven axis-aligned translations; reject unknown or nonlinear dependencies."""
    if not any(n["op"] in {"make_spline_redge","make_fillet_rsolid","make_chamfer_rsolid"} for n in nodes):
        return {}
    points,local=_inputs(nodes)
    if len(points)<2 or any(not p or len(p)!=3 for p in points):
        return {}
    rows={n["expr_id"]:n for n in graph.get("nodes",())}
    origins=[tuple((x or {}).get("expr_id") for x in p) for p in points]
    motion,_=common_displacement(rows,origins,local)
    result={}
    for key,direction in motion.items():
        if direction.count(1)!=1 or direction.count(0)!=2:
            continue
        axis=direction.index(1)
        if any(n["op"]=="make_mirror_rshape" and not n.get("param_exprs")
               and abs(n["params"]["plane_normal"][axis])>1e-12 for n in nodes):
            continue
        result[key]=axis
    return result
