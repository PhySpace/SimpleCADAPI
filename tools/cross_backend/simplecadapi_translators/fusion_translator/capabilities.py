"""Fusion operation routes used by the translator and Atlas mapping table."""

from __future__ import annotations

from ..types import BackendCapabilities, OperationCapability, SupportLevel, TranslationTarget, TranslationOutputKind


NATIVE = OperationCapability(SupportLevel.NATIVE)
COMBINED = OperationCapability(
    SupportLevel.EMULATED,
    "Rebuilt as multiple native Fusion sketch, construction, and feature objects.",
)
REFERENCE = OperationCapability(
    SupportLevel.METADATA_ONLY,
    "Resolved to a Fusion profile, sketch entity, topology object, or persistent attribute.",
)


# Keys are canonical operation IDs from the SimpleCADAPI feature graph.
# Conditional operations validate their inputs in the native runtime.
OPERATIONS: dict[str, OperationCapability] = {
    "make_sketch_rsketch": COMBINED,
    "add_point_rsketch": NATIVE,
    "add_line_rsketch": NATIVE,
    "add_circle_rsketch": NATIVE,
    "add_arc_rsketch": NATIVE,
    "add_ellipse_rsketch": NATIVE,
    "add_bspline_rsketch": NATIVE,
    "make_face_from_sketch_rface": REFERENCE,
    "make_wire_from_sketch_rwire": REFERENCE,
    "make_extrude_rsolid": NATIVE,
    "make_box_rsolid": COMBINED,
    "make_cylinder_rsolid": COMBINED,
    "make_cone_rsolid": COMBINED,
    "make_sphere_rsolid": COMBINED,
    "make_cut_rsolid": NATIVE,
    "make_union_rsolid": NATIVE,
    "make_intersect_rsolid": NATIVE,
    "make_fillet_rsolid": NATIVE,
    "make_chamfer_rsolid": NATIVE,
    "make_revolve_rsolid": NATIVE,
    "make_sweep_rsolid": NATIVE,
    "make_loft_rsolid": NATIVE,
    "make_mirror_rshape": NATIVE,
    "make_translate_rshape": NATIVE,
    "make_rotate_rshape": NATIVE,
    "make_constrain_fix_rsketch": NATIVE,
    "make_constrain_horizontal_rsketch": NATIVE,
    "make_constrain_vertical_rsketch": NATIVE,
    "make_constrain_tangent_rsketch": NATIVE,
    "make_constrain_equal_length_rsketch": NATIVE,
    "make_constrain_equal_radius_rsketch": NATIVE,
    "make_constrain_symmetric_rsketch": NATIVE,
    "make_constrain_parallel_rsketch": NATIVE,
    "make_constrain_perpendicular_rsketch": NATIVE,
    "make_constrain_midpoint_rsketch": NATIVE,
    "make_constrain_concentric_rsketch": NATIVE,
    "make_constrain_distance_rsketch": NATIVE,
    "make_constrain_distance_x_rsketch": NATIVE,
    "make_constrain_distance_y_rsketch": NATIVE,
    "make_constrain_length_rsketch": NATIVE,
    "make_constrain_radius_rsketch": NATIVE,
    "make_constrain_diameter_rsketch": NATIVE,
    "make_constrain_angle_rsketch": NATIVE,
    "make_constrain_coincident_rsketch": NATIVE,
    "make_constrain_point_on_rsketch": NATIVE,
    "make_line_redge": COMBINED,
    "make_circle_redge": NATIVE,
    "make_spline_redge": COMBINED,
    "make_interpolated_spline_redge": COMBINED,
    "make_wire_from_edges_rwire": COMBINED,
    "make_face_from_wire_rface": COMBINED,
    "make_helix_redge": OperationCapability(
        SupportLevel.EMULATED,
        "Native twisted auxiliary surface with a verified helical boundary edge.",
    ),
    "make_twisted_sweep_rsolid": NATIVE,
    "apply_tag_rselection": REFERENCE,
    "make_offset_rsolid": OperationCapability(SupportLevel.EMULATED,"Closed offsets. Rounded outward offsets require a box."),
    "make_transform_rsolid": OperationCapability(SupportLevel.EMULATED,"Rigid placement, positive diagonal scaling and translation, or Z-directed shear of an axis-aligned box via loft."),
    "make_sweep_multisection_rsolid": OperationCapability(SupportLevel.EMULATED,"Loft of sections on a straight path without binormal."),
    "make_inset_face_rsolid": COMBINED,
}

for key in ("extrude_taper","extrude_until","shell","draft","scale"):
    OPERATIONS[f"make_{key}_rsolid"] = NATIVE
for key in ("collinear","normal","midpoint_points","mirror","line_distance","major_radius","minor_radius",
            "points_horizontal","points_vertical"):
    OPERATIONS[f"make_constrain_{key}_rsketch"] = COMBINED
for kind in ("vertex","edge","wire","face","solid"):
    OPERATIONS[f"make_select_r{kind}"] = REFERENCE
for key in ("make_face_from_wires_rface","make_angle_arc_redge","make_three_point_arc_redge","make_ellipse_redge",
            "make_point_rvertex","make_2d_cut_rface","make_2d_intersect_rface","make_2d_union_rface",
            "trim_rsketch","extend_rsketch","project_rsketch","fillet_corner_rsketch","chamfer_corner_rsketch",
            "convert_spline_to_anchors_rsketch","insert_spline_anchor_rsketch","remove_spline_anchor_rsketch",
            "convert_to_bspline_redge","insert_curve_knot_redge","elevate_curve_degree_redge","set_curve_poles_redge",
            "move_curve_poles_redge","set_curve_weights_redge","rebuild_curve_redge","make_workplane_rworkplane",
            "make_workplane_offset_rworkplane","make_workplane_from_face_rworkplane"):
    OPERATIONS[key] = COMBINED


CAPABILITIES = BackendCapabilities(
    backend_id="fusion",
    display_name="Autodesk Fusion 360",
    input_schema_versions=("1.0",),
    targets=(
        TranslationTarget(
            target_id="fusion_archive",
            output_kind=TranslationOutputKind.FILE,
            media_type="application/vnd.autodesk.fusion360-archive",
            extensions=(".f3d",),
            requires_external_runtime=True,
        ),
    ),
    operations=OPERATIONS,
)


__all__ = ["CAPABILITIES", "OPERATIONS"]
