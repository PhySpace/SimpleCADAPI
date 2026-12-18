"""FreeCAD operation emitters for one canonical graph domain."""

from __future__ import annotations

from typing import List, Optional

from simplecadapi._cpp import OperationNode
from ..codegen import *


class BooleanEmitterMixin:
    def _emit_booleans(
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
                f"_record_graph_limitation({_json_ascii(node.node_id)}, {_json_ascii(node.op)}, {re})",
            ]

        def finish_ir() -> List[str]:
            return [
                f"{var_name} = _register_ir_node({_json_ascii(object_name)}, node_id={_json_ascii(node.node_id)}, op={_json_ascii(node.op)}, params={rp}, inputs={var_name}_inputs, tags={tags_literal}, context={context_literal}, output_count={node.output_count}, param_exprs={param_exprs_literal}, semantic_delta={semantic_delta_literal}, topo_delta={topo_delta_literal})"
            ]

        def finish_alias(source_node_id: str) -> List[str]:
            return [
                f"{var_name} = _register_graph_alias(node_id={_json_ascii(node.node_id)}, source_node_id={_json_ascii(source_node_id)}, op={_json_ascii(node.op)}, params={rp}, inputs={var_name}_inputs, tags={tags_literal}, context={context_literal}, output_count={node.output_count}, param_exprs={param_exprs_literal}, semantic_delta={semantic_delta_literal}, topo_delta={topo_delta_literal})"
            ]

        if node.op == "make_cut_rsolid" and len(inputs) >= 2:
            if len(inputs) == 2:
                lines = [
                    "doc.recompute()",
                    f"{var_name} = doc.addObject('Part::Cut', {_json_ascii(object_name)})",
                    f"{var_name}.Base = GRAPH_NODES[{_json_ascii(inputs[0])}]",
                    f"{var_name}.Tool = GRAPH_NODES[{_json_ascii(inputs[1])}]",
                ]
            else:
                lines = [
                    "doc.recompute()",
                    f"{var_name} = _multi_tool_cut({_json_ascii(object_name)}, "
                    f"GRAPH_NODES[{_json_ascii(inputs[0])}], [GRAPH_NODES[key] for key in {var_name}_inputs[1:]])",
                ]
            lines.extend(finish())
            return lines
        if node.op == "make_union_rsolid" and len(inputs) >= 2:
            if len(inputs) == 2:
                lines = [
                    "doc.recompute()",
                    f"{var_name} = doc.addObject('Part::Fuse', {_json_ascii(object_name)})",
                    f"{var_name}.Base = GRAPH_NODES[{_json_ascii(inputs[0])}]",
                    f"{var_name}.Tool = GRAPH_NODES[{_json_ascii(inputs[1])}]",
                ]
            else:
                lines = [
                    "doc.recompute()",
                    f"{var_name} = _multi_union({_json_ascii(object_name)}, [GRAPH_NODES[node_id] for node_id in {var_name}_inputs])",
                ]
            lines.extend(finish())
            return lines
        if node.op == "make_intersect_rsolid" and len(inputs) >= 2:
            if len(inputs) == 2:
                lines = [
                    f"{var_name} = _make_solid_common({_json_ascii(object_name)}, "
                    f"GRAPH_NODES[{_json_ascii(inputs[0])}], GRAPH_NODES[{_json_ascii(inputs[1])}])",
                ]
            else:
                lines = [
                    f"{var_name} = doc.addObject('Part::MultiCommon', {_json_ascii(object_name)})",
                    f"{var_name}.Shapes = [GRAPH_NODES[node_id] for node_id in {var_name}_inputs]",
                ]
            lines.extend(finish())
            return lines
        if node.op == "make_2d_union_rface" and len(inputs) == 2:
            return [
                f"{var_name} = doc.addObject('Part::Fuse', {_json_ascii(object_name)})",
                f"{var_name}.Base = GRAPH_NODES[{_json_ascii(inputs[0])}]",
                f"{var_name}.Tool = GRAPH_NODES[{_json_ascii(inputs[1])}]",
                f"{var_name}.Refine = True",
                "doc.recompute()",
                *finish(),
            ]
        if (
            node.op
            in {"make_2d_cut_rface", "make_2d_intersect_rface"}
            and len(inputs) >= 2
        ):
            lines = [
                "doc.recompute()",
                f"{var_name} = _make_feature({_json_ascii(object_name)}, _face_boolean_shape({_json_ascii(node.op)}, GRAPH_NODES[{_json_ascii(inputs[0])}], GRAPH_NODES[{_json_ascii(inputs[1])}]), node_id={_json_ascii(node.node_id)}, op={_json_ascii(node.op)}, params={rp}, inputs={var_name}_inputs, tags={tags_literal}, context={context_literal}, output_count={node.output_count}, param_exprs={param_exprs_literal}, semantic_delta={semantic_delta_literal}, topo_delta={topo_delta_literal})",
            ]
            return lines
        if node.op in {"make_fillet_rsolid", "make_chamfer_rsolid"} and len(inputs) >= 1:
            lines = [
                f"{var_name} = _make_edge_detail({_json_ascii(object_name)}, "
                f"{_json_ascii(node.node_id)}, {_json_ascii(node.op)}, {_json_ascii(inputs[0])}, {rp}, {re})",
            ]
            lines.extend(finish())
            return lines
        if node.op == "make_shell_rsolid" and len(inputs) >= 1:
            lines = [
                f"{var_name} = doc.addObject('Part::Thickness', {_json_ascii(object_name)})",
                f"{var_name}.Value = -float(_resolve_param_value({rp}, {re}, 'thickness'))",
            ]
            lines.append(
                f"_bind_negated_dimension({var_name}, 'Value', {re}, 'thickness')"
            )
            if node.params.get("selected_face_indices") or node.params.get(
                "selected_face_node_ids"
            ):
                face_name_expr = f"['Face' + str(int(i) + 1) for i in _selected_indices_from_nodes({rp}.get('selected_face_node_ids', []), {rp}.get('selected_face_indices', []), _shape_from_graph_node({_json_ascii(inputs[0])}), 'face')]"
                lines.append(
                    f"{var_name}.Faces = (GRAPH_NODES[{_json_ascii(inputs[0])}], {face_name_expr})"
                )
            lines.extend(finish())
            return lines
        if node.op == "make_mirror_rshape" and len(inputs) == 1:
            lines = [
                f"{var_name} = doc.addObject('Part::Mirroring', {_json_ascii(object_name)})",
                f"{var_name}.Source = _mirror_input(GRAPH_NODES[{_json_ascii(inputs[0])}])",
                f"{var_name}.Base = _vec(_resolve_vec3_param({rp}, {re}, 'plane_origin') if 'plane_origin' in {rp} else (0.0, 0.0, 0.0))",
                f"{var_name}.Normal = _vec(_resolve_vec3_param({rp}, {re}, 'plane_normal') if 'plane_normal' in {rp} else (0.0, 0.0, 1.0))",
            ]
            lines.append(
                f"_apply_op_expression_bindings({var_name}, {_json_ascii(node.op)}, {re})"
            )
            lines.extend(finish())
            return lines
        return None


__all__ = ["BooleanEmitterMixin"]
