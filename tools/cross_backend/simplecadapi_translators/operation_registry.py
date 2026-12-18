"""Canonical operation routes shared by the two research adapters.

Each row pairs the FreeCAD route with the SolidWorks route. A declared
capability and a registered emitter describe different things. For example,
an assembly operation can be parsed but have no supported native joint.
"""

from __future__ import annotations

from dataclasses import dataclass

from simplecadapi.recording.serializer import CANONICAL_OP_SET

from .types import OperationCapability, SupportLevel


@dataclass(frozen=True)
class Route:
    method: str | None
    capability: OperationCapability
    evaluated: str | None = None


NATIVE = OperationCapability(SupportLevel.NATIVE)
FC_MISSING = Route(
    None,
    OperationCapability(
        SupportLevel.UNSUPPORTED,
        "The FreeCAD runtime has no implementation for this canonical operation.",
    ),
)
SW_MISSING = Route(
    None,
    OperationCapability(
        SupportLevel.UNSUPPORTED,
        "The SolidWorks runtime has no implementation for this canonical operation.",
    ),
)
SW_COM = OperationCapability(
    SupportLevel.EMULATED,
    "The generated automation script reconstructs this operation through SolidWorks COM "
    "geometry and feature APIs.",
)
SW_PRODUCT = Route(
    "_emit_products",
    OperationCapability(
        SupportLevel.METADATA_ONLY,
        "The generated script preserves or consumes the product semantic data without promising "
        "an equivalent native SolidWorks feature.",
    ),
)
SW_UNSUPPORTED_JOINT = Route("_emit_products", SW_MISSING.capability)
FC_TAG = Route(
    "_emit_selections",
    OperationCapability(
        SupportLevel.METADATA_ONLY,
        "Canonical TagBinding metadata is attached to the traceable geometry and visible result "
        "objects without creating a FreeCAD feature.",
    ),
)
FC_SKETCH = OperationCapability(
    SupportLevel.METADATA_ONLY,
    "The graph node is preserved until a sketch promotion materializes it.",
)
SW_SKETCH = Route(
    None,
    OperationCapability(
        SupportLevel.METADATA_ONLY,
        "SolidWorks builds the solved profile at promotion and recreates supported relations, "
        "driving dimensions and length equations. Unsupported variants retain solved coordinates.",
    ),
)
SKETCH_NODE = (Route("_emit_sketches", FC_SKETCH), SW_SKETCH)
DEFERRED_SKETCH = (Route(None, FC_SKETCH), SW_SKETCH)


def native(domain: str) -> Route:
    return Route("_emit_" + domain, NATIVE)


def emulated(domain: str, reason: str) -> Route:
    return Route("_emit_" + domain, OperationCapability(SupportLevel.EMULATED, reason))


def com(domain: str, evaluated: str | None = None) -> Route:
    return Route("_emit_" + domain, SW_COM, evaluated)


def spline_routes(kind: str) -> tuple[Route, Route]:
    reason = "Rebuild the evaluated B-spline geometry without an editable pole history."
    return (
        Route("_emit_surfaces", OperationCapability(SupportLevel.EMULATED, reason), kind),
        com("geometry" if kind == "curve" else "features", kind),
    )


# Read each pair from left to right as (FreeCAD, SolidWorks).
ROUTES: dict[str, tuple[Route, Route]] = {
    "load_brep_region_rshell": (emulated("geometry", "Import the BREP shell without construction history."), com("geometry")),
    "load_brep_region_rsolid": (emulated("geometry", "Import the BREP solid without construction history."), com("geometry")),
    "make_point_rvertex": (native("geometry"), com("geometry")),
    "make_line_redge": (native("geometry"), com("geometry")),
    "make_circle_redge": (native("geometry"), com("geometry")),
    "make_ellipse_redge": (native("geometry"), com("geometry")),
    "make_three_point_arc_redge": (native("geometry"), com("geometry")),
    "make_angle_arc_redge": (native("geometry"), com("geometry")),
    "make_spline_redge": (native("geometry"), com("geometry")),
    "make_interpolated_spline_redge": (native("geometry"), com("geometry")),
    "make_helix_redge": (native("geometry"), com("geometry")),
    "make_wire_from_edges_rwire": (native("geometry"), com("geometry")),
    "make_face_from_wire_rface": (native("geometry"), com("geometry")),
    "make_face_from_wires_rface": (native("geometry"), com("geometry")),
    "make_workplane_rworkplane": (native("geometry"), com("geometry")),
    "make_workplane_from_face_rworkplane": (native("geometry"), com("geometry")),
    "make_workplane_from_points_rworkplane": (native("geometry"), com("geometry")),
    "make_workplane_from_axis_rworkplane": (native("geometry"), com("geometry")),
    "make_workplane_midplane_rworkplane": (native("geometry"), com("geometry")),
    "make_workplane_normal_to_curve_rworkplane": (native("geometry"), com("geometry")),
    "make_workplane_offset_rworkplane": (native("geometry"), com("geometry")),
    "make_sketch_rsketch": SKETCH_NODE,
    "add_point_rsketch": SKETCH_NODE,
    "add_line_rsketch": SKETCH_NODE,
    "add_circle_rsketch": SKETCH_NODE,
    "add_arc_rsketch": SKETCH_NODE,
    "add_bspline_rsketch": SKETCH_NODE,
    "add_ellipse_rsketch": SKETCH_NODE,
    "make_constrain_coincident_rsketch": SKETCH_NODE,
    "make_constrain_point_on_rsketch": SKETCH_NODE,
    "make_constrain_horizontal_rsketch": SKETCH_NODE,
    "make_constrain_vertical_rsketch": SKETCH_NODE,
    "make_constrain_major_radius_rsketch": SKETCH_NODE,
    "make_constrain_minor_radius_rsketch": SKETCH_NODE,
    "make_constrain_points_horizontal_rsketch": SKETCH_NODE,
    "make_constrain_points_vertical_rsketch": SKETCH_NODE,
    "make_constrain_line_distance_rsketch": SKETCH_NODE,
    "make_constrain_normal_rsketch": SKETCH_NODE,
    "make_constrain_mirror_rsketch": SKETCH_NODE,
    "make_constrain_midpoint_points_rsketch": SKETCH_NODE,
    "make_constrain_parallel_rsketch": SKETCH_NODE,
    "make_constrain_perpendicular_rsketch": SKETCH_NODE,
    "make_constrain_collinear_rsketch": SKETCH_NODE,
    "make_constrain_tangent_rsketch": SKETCH_NODE,
    "make_constrain_concentric_rsketch": SKETCH_NODE,
    "make_constrain_midpoint_rsketch": SKETCH_NODE,
    "make_constrain_symmetric_rsketch": SKETCH_NODE,
    "make_constrain_equal_length_rsketch": SKETCH_NODE,
    "make_constrain_equal_radius_rsketch": SKETCH_NODE,
    "make_constrain_distance_rsketch": SKETCH_NODE,
    "make_constrain_distance_x_rsketch": SKETCH_NODE,
    "make_constrain_distance_y_rsketch": SKETCH_NODE,
    "make_constrain_length_rsketch": SKETCH_NODE,
    "make_constrain_angle_rsketch": SKETCH_NODE,
    "make_constrain_radius_rsketch": SKETCH_NODE,
    "make_constrain_diameter_rsketch": SKETCH_NODE,
    "make_constrain_fix_rsketch": SKETCH_NODE,
    "make_wire_from_sketch_rwire": (native("sketches"), com("geometry")),
    "make_face_from_sketch_rface": (native("sketches"), com("geometry")),
    "make_box_rsolid": (native("primitives"), com("primitives")),
    "make_cylinder_rsolid": (native("primitives"), com("primitives")),
    "make_cone_rsolid": (native("primitives"), com("primitives")),
    "make_sphere_rsolid": (native("primitives"), com("primitives")),
    "make_material_rmaterial": (native("products"), SW_PRODUCT),
    "make_placement_rplacement": (native("products"), SW_PRODUCT),
    "make_identity_placement_rplacement": (native("products"), SW_PRODUCT),
    "make_part_rpart": (native("products"), SW_PRODUCT),
    "make_assign_material_rpart": (native("products"), SW_PRODUCT),
    "make_set_body_appearance_rpart": (FC_MISSING, SW_PRODUCT),
    "make_assembly_rassembly": (native("products"), SW_PRODUCT),
    "reference_definition": (native("products"), SW_MISSING),
    "make_add_component_rassembly": (native("products"), SW_PRODUCT),
    "make_place_component_rassembly": (native("products"), SW_PRODUCT),
    "explode_rassembly": (FC_MISSING, SW_MISSING),
    "make_compound_from_assembly_rcompound": (native("products"), SW_PRODUCT),
    "make_face_connector_rconnector": (native("products"), SW_PRODUCT),
    "make_edge_connector_rconnector": (native("products"), SW_PRODUCT),
    "make_vertex_connector_rconnector": (native("products"), SW_PRODUCT),
    "make_placement_connector_rconnector": (native("products"), SW_PRODUCT),
    "make_add_connector_rpart": (native("products"), SW_PRODUCT),
    "make_set_public_connector_rassembly": (native("products"), SW_PRODUCT),
    "make_connector_ref_rconnectorref": (native("products"), SW_PRODUCT),
    "make_scalar_limit_rscalarlimit": (native("products"), SW_PRODUCT),
    "make_ground_component_rassembly": (native("products"), SW_PRODUCT),
    "make_unground_component_rassembly": (native("products"), SW_PRODUCT),
    "make_fixed_constraint_rassembly": (native("products"), SW_PRODUCT),
    "make_revolute_constraint_rassembly": (native("products"), SW_PRODUCT),
    "make_prismatic_constraint_rassembly": (native("products"), SW_PRODUCT),
    "make_gear_constraint_rassembly": (native("products"), SW_UNSUPPORTED_JOINT),
    "make_belt_constraint_rassembly": (native("products"), SW_UNSUPPORTED_JOINT),
    "make_rack_pinion_constraint_rassembly": (native("products"), SW_UNSUPPORTED_JOINT),
    "make_solve_assembly_constraints_rassembly": (native("products"), SW_PRODUCT),
    "evaluate_assembly_definition": (native("products"), SW_PRODUCT),
    "make_extrude_rsolid": (native("features"), com("features")),
    "make_revolve_rsolid": (native("features"), com("features")),
    "make_loft_rsolid": (native("features"), com("features")),
    "make_sweep_rsolid": (native("features"), com("features")),
    "make_twisted_sweep_rsolid": (
        emulated(
            "features",
            "FreeCAD has no equivalent auxiliary-spine feature; the backend emits a smooth solid loft "
            "through rotated and translated profile sections.",
        ),
        com("features"),
    ),
    "make_translate_rshape": (native("transforms"), com("transforms")),
    "make_rotate_rshape": (native("transforms"), com("transforms")),
    "make_scale_rsolid": (native("transforms"), com("transforms")),
    "make_transform_rsolid": (emulated("features", "Reconstruct the feature with FreeCAD Part geometry for the supported input variants."), com("transforms")),
    "make_offset_rsolid": (emulated("features", "Reconstruct the feature with FreeCAD Part geometry for the supported input variants."), com("features")),
    "make_boolean_rsolidlist": (emulated("features", "Reconstruct the feature with FreeCAD Part geometry for the supported input variants."), com("booleans")),
    "make_extrude_taper_rsolid": (native("features"), com("features")),
    "make_sweep_multisection_rsolid": (emulated("features", "Reconstruct the feature with FreeCAD Part geometry for the supported input variants."), com("features")),
    "make_extrude_until_rsolid": (emulated("features", "Reconstruct the feature with FreeCAD Part geometry for the supported input variants."), com("features")),
    "make_draft_rsolid": (emulated("features", "Reconstruct the feature with FreeCAD Part geometry for the supported input variants."), com("features")),
    "make_inset_face_rsolid": (emulated("features", "Reconstruct the feature with FreeCAD Part geometry for the supported input variants."), com("features")),
    "make_mirror_rshape": (native("booleans"), com("transforms")),
    "make_cut_rsolid": (native("booleans"), com("booleans")),
    "make_cut_rsolid_list": (emulated("features", "Reconstruct the feature with FreeCAD Part geometry for the supported input variants."), com("booleans")),
    "make_union_rsolid": (native("booleans"), com("booleans")),
    "make_intersect_rsolid": (native("booleans"), com("booleans")),
    "make_2d_cut_rface": (native("booleans"), com("features")),
    "make_2d_union_rface": (native("booleans"), com("features")),
    "make_2d_intersect_rface": (native("booleans"), com("features")),
    "make_fillet_rsolid": (native("booleans"), com("features")),
    "make_chamfer_rsolid": (native("booleans"), com("features")),
    "make_shell_rsolid": (native("booleans"), com("features")),
    "make_bezier_surface_rface": (native("surfaces"), com("features")),
    "make_cylindrical_surface_rface": (
        emulated(
            "surfaces",
            "FreeCAD reconstructs the bounded carrier from a native partial cylinder and retains its "
            "cylindrical side face.",
        ),
        com("features"),
    ),
    "fit_point_grid_rface": (
        emulated(
            "surfaces",
            "FreeCAD approximates the point grid with its native BSplineSurface fitter; small "
            "rejected grids fall back to exact grid interpolation.",
        ),
        com("features", "face"),
    ),
    "make_ruled_surface_rface": (native("surfaces"), com("features")),
    "make_gordon_surface_rface": (
        emulated(
            "surfaces",
            "FreeCAD interpolates a BSpline surface through the profile-guide intersection grid "
            "because it has no native Gordon network builder.",
        ),
        com("features", "face"),
    ),
    "make_surface_patch_rface": (
        emulated(
            "surfaces",
            "FreeCAD uses Surface::Filling for linked C0 boundaries and interior points. Unsupported "
            "boundary, support and hole variants retain a computed shape.",
        ),
        com("features", "face"),
    ),
    "trim_surface_rface": (
        emulated(
            "surfaces",
            "FreeCAD rebuilds the carrier trim loops and intersects them with the existing carrier "
            "bounds.",
        ),
        com("features", "face"),
    ),
    "convert_to_bspline_redge": spline_routes("curve"),
    "convert_to_bspline_rface": spline_routes("face"),
    "set_curve_poles_redge": spline_routes("curve"),
    "move_curve_poles_redge": spline_routes("curve"),
    "set_curve_weights_redge": spline_routes("curve"),
    "insert_curve_knot_redge": spline_routes("curve"),
    "elevate_curve_degree_redge": spline_routes("curve"),
    "set_surface_poles_rface": spline_routes("face"),
    "move_surface_poles_rface": spline_routes("face"),
    "set_surface_weights_rface": spline_routes("face"),
    "insert_surface_knot_rface": spline_routes("face"),
    "elevate_surface_degree_rface": spline_routes("face"),
    "rebuild_curve_redge": spline_routes("curve"),
    "rebuild_surface_rface": spline_routes("face"),
    "make_loft_rshell": (native("surfaces"), com("features")),
    "sew_faces_rshell": (native("surfaces"), com("features")),
    "make_solid_from_shell_rsolid": (
        emulated(
            "surfaces",
            "FreeCAD converts the validated closed shell to a Part solid while preserving the source "
            "faces.",
        ),
        com("features"),
    ),
    "free_boundaries_rwirelist": (
        emulated(
            "surfaces", "FreeCAD reconstructs free boundaries from shell edges referenced by one face."
        ),
        com("features"),
    ),
    "fill_holes_rshell": (
        emulated(
            "surfaces", "FreeCAD fills selected closed boundary wires and sews them back to the shell."
        ),
        com("features"),
    ),
    "make_select_rvertex": (native("selections"), com("selections")),
    "make_select_redge": (native("selections"), com("selections")),
    "make_select_rwire": (native("selections"), com("selections")),
    "make_select_rface": (native("selections"), com("selections")),
    "make_select_rshell": (native("selections"), com("selections")),
    "make_select_rsolid": (native("selections"), com("selections")),
    "apply_tag_rselection": (FC_TAG, com("selections")),
}

# Sketch edits travel with the solved profile even without a standalone emitter.
for _op in CANONICAL_OP_SET:
    if _op.endswith("_rsketch"):
        ROUTES.setdefault(_op, DEFERRED_SKETCH)

FREECAD = {op: pair[0] for op, pair in ROUTES.items()}
SOLIDWORKS = {op: pair[1] for op, pair in ROUTES.items()}


def capabilities(routes: dict[str, Route], missing: Route) -> dict[str, OperationCapability]:
    """Keep new SDK operations visible as unsupported until explicitly mapped."""
    result = dict.fromkeys(CANONICAL_OP_SET, missing.capability)
    result.update({op: route.capability for op, route in routes.items()})
    return result


def emitters(routes: dict[str, Route]) -> dict[str, str]:
    return {op: route.method for op, route in routes.items() if route.method}


def emit(compiler, node, methods: dict[str, str], *, optional: bool = False, **kwargs):
    method_name = methods.get(str(node.op))
    if method_name is None:
        return None
    method = getattr(compiler, method_name, None) if optional else getattr(compiler, method_name)
    return method(node, **kwargs) if method is not None else None
