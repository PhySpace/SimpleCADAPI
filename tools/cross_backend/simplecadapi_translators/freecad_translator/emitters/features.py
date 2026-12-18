"""FreeCAD operation emitters for one canonical graph domain."""

from __future__ import annotations

from typing import List, Optional

from simplecadapi._cpp import OperationNode
from ..codegen import *
from ..analysis import unwrap_transparent_geometry_node
from ..spline_data import SPLINE_OPS


_TWISTED_SWEEP_EMULATION_LIMITATION = (
    "FreeCAD has no auxiliary-spine twisted-sweep feature. This object is a "
    "smooth solid loft through rotated and translated profile sections; it "
    "approximates the continuous SimpleCAD sweep, and expressions are evaluated "
    "when the generated script runs rather than remaining dynamically bound."
)


class FeatureEmitterMixin:
    def _emit_features(
        self,
        node: OperationNode,
        *,
        var_name: str,
        object_name: str,
        tags_literal: str,
        context_literal: str,
        param_exprs_literal: str,
        semantic_delta_literal: str,
        topo_delta_literal: str,
    ) -> Optional[List[str]]:
        graph = self._source_graph
        if graph is None:
            return None

        rp = f"{var_name}_params"
        re = f"{var_name}_param_exprs"
        inputs = [inp.node_id for inp in node.inputs]

        def finish() -> List[str]:
            return [
                f"_attach_simplecad_metadata({var_name}, node_id={_json_ascii(node.node_id)}, op={_json_ascii(node.op)}, params={rp}, inputs={var_name}_inputs, tags={tags_literal}, context={context_literal}, output_count={node.output_count}, param_exprs={param_exprs_literal}, semantic_delta={semantic_delta_literal}, topo_delta={topo_delta_literal})",
                f"GRAPH_NODES[{_json_ascii(node.node_id)}] = {var_name}",
                f"GRAPH_METADATA[{_json_ascii(node.node_id)}] = {{'op': {_json_ascii(node.op)}, 'params': {rp}, 'inputs': {var_name}_inputs, 'context': {context_literal}, 'tags': {tags_literal}}}",
                f"GRAPH_OUTPUTS[{_json_ascii(node.node_id)}] = [{var_name}]",
            ]

        def finish_ir() -> List[str]:
            return [
                f"{var_name} = _register_ir_node({_json_ascii(object_name)}, node_id={_json_ascii(node.node_id)}, op={_json_ascii(node.op)}, params={rp}, inputs={var_name}_inputs, tags={tags_literal}, context={context_literal}, output_count={node.output_count}, param_exprs={param_exprs_literal}, semantic_delta={semantic_delta_literal}, topo_delta={topo_delta_literal})"
            ]

        def finish_alias(source_node_id: str) -> List[str]:
            return [
                f"{var_name} = _register_graph_alias(node_id={_json_ascii(node.node_id)}, source_node_id={_json_ascii(source_node_id)}, op={_json_ascii(node.op)}, params={rp}, inputs={var_name}_inputs, tags={tags_literal}, context={context_literal}, output_count={node.output_count}, param_exprs={param_exprs_literal}, semantic_delta={semantic_delta_literal}, topo_delta={topo_delta_literal})"
            ]

        if node.op in {
            "make_extrude_until_rsolid", "make_sweep_multisection_rsolid",
            "make_draft_rsolid", "make_offset_rsolid", "make_inset_face_rsolid",
            "make_cut_rsolid_list", "make_boolean_rsolidlist", "make_transform_rsolid",
        }:
            return [
                f"{var_name} = _advanced_solid({_json_ascii(object_name)}, "
                f"node_id={_json_ascii(node.node_id)}, op={_json_ascii(node.op)}, "
                f"params={rp}, inputs={var_name}_inputs, tags={tags_literal}, "
                f"context={context_literal}, output_count={node.output_count}, "
                f"param_exprs={re}, semantic_delta={semantic_delta_literal}, topo_delta={topo_delta_literal})"
            ]
        if node.op == "make_extrude_taper_rsolid" and len(inputs) == 1:
            lines = [
                f"{var_name} = doc.addObject('Part::Extrusion', {_json_ascii(object_name)})",
                f"{var_name}.Base = GRAPH_NODES[{_json_ascii(inputs[0])}]",
                f"{var_name}.DirMode = 'Custom'",
                f"{var_name}.Dir = _vec(_resolve_vec3_param({rp}, {re}, 'vector'))",
                f"{var_name}.LengthFwd = {var_name}.Dir.Length",
                f"{var_name}.TaperAngle = -float(_resolve_param_value({rp}, {re}, 'taper'))",
                f"_bind_negated_dimension({var_name}, 'TaperAngle', {re}, 'taper')",
                f"{var_name}.InnerWireTaper = 'Inverted' if {rp}.get('flip_inner', True) else 'SameAsOuter'",
                f"{var_name}.Solid = True",
            ]
            lines.extend(finish())
            return lines
        if node.op == "make_extrude_rsolid" and not inputs:
            # press_pull emits a free prism plus a boolean. Its consumer retains
            # the prism signature and the source body needed to recover the face.
            for child in graph.downstream_nodes(node.node_id):
                boolean = graph.get_node(child)
                if boolean.op not in {"make_union_rsolid", "make_cut_rsolid"} or len(boolean.inputs) != 2:
                    continue
                if boolean.inputs[1].node_id != node.node_id:
                    continue
                refs = boolean.params.get("input_refs", [])
                if len(refs) != 2:
                    continue
                source = boolean.inputs[0].node_id
                hint = dict(refs[1]["selector_hint"])
                return [
                    f"{var_name}_inputs = [{_json_ascii(source)}]",
                    f"{var_name} = _press_pull_tool({_json_ascii(object_name)}, "
                    f"GRAPH_NODES[{_json_ascii(source)}], {rp}, {re}, {_py_literal(hint)})",
                    *finish(),
                ]
        if node.op == "make_extrude_rsolid" and len(inputs) == 1:
            direct_base_node = graph.get_node(inputs[0])
            if direct_base_node.op == "make_select_rface":
                return [
                    f"{var_name} = _extrude_selected_face({_json_ascii(object_name)}, "
                    f"GRAPH_SELECTIONS[{_json_ascii(inputs[0])}], {rp}, {re})",
                    *finish(),
                ]
            if direct_base_node.op == "make_2d_union_rface":
                return [
                    f"{var_name} = _extrude_planar_union({_json_ascii(object_name)}, "
                    f"GRAPH_NODES[{_json_ascii(inputs[0])}], {rp}, {re})",
                    *finish(),
                ]
            base_node = unwrap_transparent_geometry_node(graph, direct_base_node)
            profile_node = base_node
            if (
                profile_node is not None
                and profile_node.op == "make_face_from_wire_rface"
                and profile_node.inputs
            ):
                profile_node = graph.get_node(profile_node.inputs[0].node_id)
            circle_node = None
            if (
                profile_node is not None
                and profile_node.op == "make_wire_from_edges_rwire"
                and len(profile_node.inputs) == 1
            ):
                edge_node = graph.get_node(profile_node.inputs[0].node_id)
                if edge_node is not None and edge_node.op == "make_circle_redge":
                    circle_node = edge_node
            if (
                direct_base_node is base_node
                and circle_node is not None
                and self._can_lower_circle_extrusion_to_cylinder(circle_node, node)
            ):
                circle_var = _safe_name(circle_node.node_id)
                lines = [
                    f"{var_name} = doc.addObject('Part::Cylinder', {_json_ascii(object_name)})",
                    f"{var_name}.Radius = float(_resolve_param_value({circle_var}_params, {circle_var}_param_exprs, 'radius'))",
                    f"{var_name}.Height = float(_resolve_param_value({rp}, {re}, 'distance'))",
                    f"{var_name}.Placement = App.Placement(_vec(_resolve_vec3_param({circle_var}_params, {circle_var}_param_exprs, 'center')), _periodic_axis_rotation(_resolve_vec3_param({rp}, {re}, 'direction'), {circle_var}_params.get('_kernel_x_axis'), {circle_var}_params.get('_kernel_y_axis')))",
                ]
                lines.extend(finish())
                return lines
            region_face = (
                base_node is not None
                and base_node.op == "make_select_rface"
                and base_node.inputs[0].op == "load_brep_region_rshell"
            )
            if region_face or base_node is not None and base_node.op in {
                "make_face_from_wire_rface",
                "make_face_from_wires_rface",
                "make_wire_from_edges_rwire",
                "make_face_from_sketch_rface",
                "make_wire_from_sketch_rwire",
                "make_2d_cut_rface",
                "make_2d_union_rface",
                "make_2d_intersect_rface",
                "make_bezier_surface_rface",
                "fit_point_grid_rface",
                "make_ruled_surface_rface",
                "make_gordon_surface_rface",
                "make_surface_patch_rface",
                "trim_surface_rface",
                *(op for op in SPLINE_OPS if op.endswith("_rface")),
            }:
                sketch_node = base_node
                if base_node.op == "make_face_from_wire_rface" and base_node.inputs:
                    sketch_node = unwrap_transparent_geometry_node(
                        graph, graph.get_node(base_node.inputs[0].node_id)
                    )
                sketch_node_id = (
                    sketch_node.node_id
                    if sketch_node is not None
                    else base_node.node_id
                )
                base_expr = f"GRAPH_NODES[{_json_ascii(sketch_node_id)}]"
                lines: List[str] = []
                lines.extend(
                    [
                        f"{var_name} = doc.addObject('Part::Extrusion', {_json_ascii(object_name)})",
                        f"{var_name}.Base = {base_expr}",
                        f"{var_name}.DirMode = 'Custom'",
                        f"{var_name}.Dir = _vec(_resolve_vec3_param({rp}, {re}, 'direction'))",
                        f"{var_name}.LengthFwd = float(_resolve_param_value({rp}, {re}, 'distance'))",
                        f"{var_name}.LengthRev = 0.0",
                        f"{var_name}.Solid = True",
                    ]
                )
                lines.append(
                    f"_apply_op_expression_bindings({var_name}, {_json_ascii(node.op)}, {re})"
                )
                pattern = self._context.linear_profile_pattern
                if pattern and node.node_id == pattern["extrusion"]:
                    candidate = f"{_safe_name(pattern['profile'])}_pattern"
                    lines = [
                        f"if {candidate} is not None:",
                        f"    {var_name} = {candidate}",
                        "else:",
                        *[f"    {line}" for line in lines],
                    ]
                lines.extend(finish())
                return lines
        if node.op == "make_revolve_rsolid" and len(inputs) == 1:
            direct_base_node = graph.get_node(inputs[0])
            base_node = unwrap_transparent_geometry_node(graph, direct_base_node)
            if base_node is not None and base_node.op in {
                "make_face_from_wire_rface",
                "make_face_from_wires_rface",
                "make_face_from_sketch_rface",
                "make_wire_from_edges_rwire",
                "make_wire_from_sketch_rwire",
            }:
                source_expr = f"GRAPH_NODES[{_json_ascii(inputs[0])}]"
                lines: List[str] = []
                lines.extend(
                    [
                        f"{var_name} = doc.addObject('Part::Revolution', {_json_ascii(object_name)})",
                        f"{var_name}.Source = {source_expr}",
                        f"{var_name}.Axis = _vec(_resolve_vec3_param({rp}, {re}, 'axis') if 'axis' in {rp} else (0.0, 0.0, 1.0))",
                        f"{var_name}.Base = _vec(_resolve_vec3_param({rp}, {re}, 'origin') if 'origin' in {rp} else (0.0, 0.0, 0.0))",
                        f"{var_name}.Angle = float(_resolve_param_value({rp}, {re}, 'angle') if 'angle' in {rp} else 360.0)",
                        f"{var_name}.Solid = True",
                    ]
                )
                lines.append(
                    f"_apply_op_expression_bindings({var_name}, {_json_ascii(node.op)}, {re})"
                )
                lines.extend(finish())
                return lines
        if node.op == "make_loft_rsolid" and len(inputs) >= 2:
            lines = [
                f"{var_name} = doc.addObject('Part::Loft', {_json_ascii(object_name)})",
                f"{var_name}.Sections = [GRAPH_NODES[node_id] for node_id in {var_name}_inputs]",
                f"{var_name}.Solid = True",
                f"{var_name}.Ruled = bool(_resolve_param_value({rp}, {re}, 'ruled') if 'ruled' in {rp} else False)",
            ]
            lines.append(
                f"_apply_op_expression_bindings({var_name}, {_json_ascii(node.op)}, {re})"
            )
            lines.extend(finish())
            return lines
        if node.op == "make_sweep_rsolid" and len(inputs) == 2:
            lines = [
                f"{var_name} = doc.addObject('Part::Sweep', {_json_ascii(object_name)})",
                f"{var_name}.Sections = [GRAPH_NODES[{_json_ascii(inputs[0])}]]",
                f"{var_name}.Spine = _spine_object({_json_ascii(inputs[1])})",
                f"{var_name}.Solid = True",
                f"{var_name}.Frenet = bool(_resolve_param_value({rp}, {re}, 'is_frenet') if 'is_frenet' in {rp} else False)",
            ]
            lines.append(
                f"_apply_op_expression_bindings({var_name}, {_json_ascii(node.op)}, {re})"
            )
            lines.extend(finish())
            return lines
        if node.op == "make_twisted_sweep_rsolid" and len(inputs) == 1:
            lines = [
                f"{var_name} = _twisted_loft({_json_ascii(object_name)}, GRAPH_NODES[{_json_ascii(inputs[0])}], axis=_resolve_vec3_param({rp}, {re}, 'axis'), origin=_resolve_vec3_param({rp}, {re}, 'origin'), distance=float(_resolve_param_value({rp}, {re}, 'distance')), twist_angle=float(_resolve_param_value({rp}, {re}, 'twist_angle')), node_id={_json_ascii(node.node_id)}, op={_json_ascii(node.op)}, params={rp}, inputs={var_name}_inputs, tags={tags_literal}, context={context_literal}, output_count={node.output_count}, param_exprs={param_exprs_literal}, semantic_delta={semantic_delta_literal}, topo_delta={topo_delta_literal})",
                f"_mark_emulated_translation({var_name}, node_id={_json_ascii(node.node_id)}, op={_json_ascii(node.op)}, reason={_json_ascii(_TWISTED_SWEEP_EMULATION_LIMITATION)})",
            ]
            return lines
        return None


__all__ = ["FeatureEmitterMixin"]
