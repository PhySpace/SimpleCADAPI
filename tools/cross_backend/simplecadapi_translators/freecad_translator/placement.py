"""Identify overall translations that can live outside a native feature tree."""

from ..placement import common_displacement


_ORIGINS = {
    "make_sketch_rsketch": ("plane", "origin"),
    "make_box_rsolid": ("bottom_face_center",),
    "make_cylinder_rsolid": ("bottom_face_center",),
}

_TRANSLATION_EQUIVARIANT = {
    "make_face_from_sketch_rface",
    "make_extrude_rsolid",
    "make_cut_rsolid",
    "make_union_rsolid",
    "make_intersect_rsolid",
    "make_select_redge",
    "make_fillet_rsolid",
    "make_chamfer_rsolid",
}

_WORLD_FRAME = {
    "origin": (0, 0, 0),
    "x_axis": (1, 0, 0),
    "y_axis": (0, 1, 0),
    "z_axis": (0, 0, 1),
}


def _expression_refs(value, path=()):
    if isinstance(value, dict):
        if "expr_id" in value:
            yield path, value["expr_id"]
        else:
            for key, child in value.items():
                yield from _expression_refs(child, (*path, key))
    elif isinstance(value, (list, tuple)):
        for index, child in enumerate(value):
            yield from _expression_refs(child, (*path, index))


def common_result_translation(nodes, expression_nodes):
    """Return proven shared length-variable motion and its local expression IDs.

    Require every independent origin to have the same displacement and guard
    against a simultaneous change to a dimension, direction or constraint.
    """
    if not any(node.op in ("make_fillet_rsolid", "make_chamfer_rsolid") for node in nodes):
        return {}, set()
    expressions = {
        row["expr_id"]: row for row in expression_nodes
        if isinstance(row, dict) and isinstance(row.get("expr_id"), str)
    }
    origins = []
    other_uses = set()
    for node in nodes:
        refs = dict(_expression_refs(node.param_exprs))
        if node.op in _ORIGINS:
            if node.inputs or any(tuple((node.context or {}).get(axis, value)) != value
                                  for axis, value in _WORLD_FRAME.items()):
                return {}, set()
            if node.op == "make_sketch_rsketch":
                plane = node.params.get("plane")
                if not isinstance(plane, dict) or plane.get("workplane"):
                    return {}, set()
            origin = tuple(refs.pop((*_ORIGINS[node.op], axis), None) for axis in range(3))
            origins.append(origin)
        elif not node.inputs or (
            node.op not in _TRANSLATION_EQUIVARIANT
            and not (node.op.endswith("_rsketch") and node.op.startswith(("add_", "make_constrain_")))
        ):
            return {}, set()
        other_uses.update(refs.values())
    if len(origins) < 2:
        return {}, set()

    return common_displacement(expressions, origins, other_uses)
