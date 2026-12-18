"""Translate SimpleCAD model/graph payloads into SolidWorks COM automation scripts.

This module intentionally targets the SolidWorks COM automation API through a
per-node emitted runtime, mirroring the FreeCAD backend's architecture:
the generated script contains one ``runtime.emit_node(...)`` call per canonical
graph node, preceded by its sanitized parameter and input literals.
"""

from __future__ import annotations

import base64
import json
import os
import zlib
from typing import Any, Dict, List, Optional, Sequence, Set


from simplecadapi.recording.boolean_operands import (
    SINGLE_BODY_BOOLEANS,
    boolean_operand_count,
    legacy_boolean_operand_slots,
)
from simplecadapi.recording.serializer import import_model_json
from simplecadapi.errors import ErrorGuidance
from simplecadapi._cpp import OperationGraph, OperationNode
from ..base import BaseTranslator
from ..errors import TranslationRequestError
from ..types import (
    BackendCapabilities,
    SupportLevel,
    TranslationArtifact,
)
from .analysis import (
    _assembly_state_result_node_ids,
    _recorded_detail_edge_catalog,
    _preferred_result_node_ids,
    _result_dependency_node_ids,
)
from .capabilities import CAPABILITIES
from .codegen import _emit_node_lines, _json_ascii, _py_literal
from .context import SolidWorksCompileContext
from .emitters import (
    BooleanEmitterMixin,
    FeatureEmitterMixin,
    GeometryEmitterMixin,
    PrimitiveEmitterMixin,
    ProductEmitterMixin,
    SelectionEmitterMixin,
    TransformEmitterMixin,
    emit_native_node,
)
from .runtime import assemble_runtime_source
from .surface_geometry import (
    EVALUATED_FACE_OPS,
    cylindrical_trim_projection,
    evaluated_face_data,
    fill_boundary_selectors,
    free_boundary_selectors,
)
from .emitters.products import evaluated_assembly_params
from .versions import normalize_solidworks_version


def _dependency_node_ids(
    graph: OperationGraph, result_node_ids: Sequence[str]
) -> Set[str]:
    needed: Set[str] = set()
    pending = [str(node_id) for node_id in result_node_ids]
    while pending:
        node_id = pending.pop()
        if node_id in needed:
            continue
        node = graph.get_node(node_id)
        if node is None:
            raise ValueError(f"Result node {node_id!r} is not present in the graph")
        needed.add(node_id)
        pending.extend(input_ref.node_id for input_ref in node.inputs)
        for key in ("selected_edge_node_ids", "selected_face_node_ids"):
            pending.extend(str(value) for value in node.params.get(key, []) or [])
    return needed


def _supported_ops() -> Set[str]:
    supported: Set[str] = set()
    for op, capability in CAPABILITIES.operations.items():
        if capability.level is not SupportLevel.UNSUPPORTED:
            supported.add(str(op))
    return supported


def _curve_params_with_kernel_axes(params: Dict[str, Any]) -> Dict[str, Any]:
    """Add the source OCC periodic basis without mutating graph parameters."""

    enriched = dict(params)
    normal = enriched.get("normal", (0.0, 0.0, 1.0))
    x_axis, y_axis = _occ_default_axes(normal)
    enriched["_kernel_x_axis"] = list(x_axis)
    enriched["_kernel_y_axis"] = list(y_axis)
    return enriched


def _occ_default_axes(normal: Any) -> tuple[tuple[float, float, float], tuple[float, float, float]]:
    """The X and Y directions OpenCASCADE's ``gp_Ax2(origin, Dir(normal))`` picks.

    Same selection as ``gp_Ax2::gp_Ax2(P, V)``: the axis least aligned with the normal decides the
    perpendicular direction; Y is Z x X.
    """

    import math

    nx, ny, nz = (float(normal[0]), float(normal[1]), float(normal[2]))
    length = math.sqrt(nx * nx + ny * ny + nz * nz)
    if length <= 1e-300:
        raise ValueError("normal must not be the zero vector")
    zx, zy, zz = nx / length, ny / length, nz / length
    a, b, c = abs(zx), abs(zy), abs(zz)
    if b <= a and b <= c:
        x = (-zz, 0.0, zx) if a > c else (zz, 0.0, -zx)
    elif a <= b and a <= c:
        x = (0.0, -zz, zy) if b > c else (0.0, zz, -zy)
    else:
        x = (-zy, zx, 0.0) if a > b else (zy, -zx, 0.0)
    xl = math.sqrt(x[0] ** 2 + x[1] ** 2 + x[2] ** 2)
    x = (x[0] / xl, x[1] / xl, x[2] / xl)
    y = (zy * x[2] - zz * x[1], zz * x[0] - zx * x[2], zx * x[1] - zy * x[0])
    return x, y


def make_interpolated_bspline_edge(points: Any, *, periodic: bool = False, tolerance: float = 1.0e-6) -> Any:
    """An interpolating B-spline edge on the active backend."""

    from simplecadapi._cpp import _native as native

    return native._interpolated_bspline_edge(
        [tuple(float(v) for v in p) for p in points],
        periodic=periodic,
        tolerance=tolerance,
    )


def _interpolated_curve_params(
    params: Dict[str, Any], context: Optional[Dict[str, Any]]
) -> Dict[str, Any]:
    """Freeze the source OCC interpolation result for exact reconstruction."""

    context = dict(context or {})
    origin = context.get("origin", (0.0, 0.0, 0.0))
    x_axis = context.get("x_axis", (1.0, 0.0, 0.0))
    y_axis = context.get("y_axis", (0.0, 1.0, 0.0))
    z_axis = context.get("z_axis", (0.0, 0.0, 1.0))

    def world_point(point: Any) -> List[float]:
        values = [float(value) for value in point]
        if len(values) == 2:
            values.append(0.0)
        return [
            float(origin[index])
            + values[0] * float(x_axis[index])
            + values[1] * float(y_axis[index])
            + values[2] * float(z_axis[index])
            for index in range(3)
        ]

    global_points = [world_point(point) for point in params.get("points", ())]
    if len(global_points) < 2:
        return dict(params)
    try:
        edge = make_interpolated_bspline_edge(
            global_points,
            periodic=bool(params.get("periodic", False)),
            tolerance=float(params.get("tolerance", 1.0e-6)),
        )
        exact = _exact_bspline_data(edge)
    except Exception:
        return dict(params)
    enriched = dict(params)
    if params.get("periodic"):
        # A single OCC period needs clamped ends for the native sketch
        # contour. Reparameterize the exact curve without sampling.
        exact = _clamped_spline_params(dict(exact, periodic=True))
        enriched["periodic"] = exact["periodic"]
    enriched["_exact_bspline"] = exact
    return enriched


def _exact_bspline_data(edge: Any) -> Dict[str, Any]:
    """Poles, degree, knots, multiplicities and weights of an edge's B-spline curve."""

    from simplecadapi._cpp import _native as native

    data = native._bspline_curve_of(edge)
    return {
        "control_points": [[float(v) for v in point] for point in data["control_points"]],
        "degree": int(data["degree"]),
        "knots": [float(v) for v in data["knots"]],
        "multiplicities": [int(v) for v in data["multiplicities"]],
        "weights": [float(v) for v in data["weights"]] if data["rational"] else [],
    }


def _clamped_spline_params(params: Dict[str, Any]) -> Dict[str, Any]:
    """Clamp an unclamped B-spline so SolidWorks accepts its knot data.

    SW's ISplineParamData/CreateSplinesByEqnParams2 only accepts clamped
    splines (end knot multiplicity == degree + 1). OCC allows unclamped
    forms; trimming the curve to its own parameter range (Segment) yields
    the mathematically identical curve in clamped form.
    """

    control_points = params.get("control_points") or params.get("controls")
    knots = params.get("knots")
    mults = params.get("multiplicities")
    if not control_points or not knots or not mults:
        return params
    degree = int(params.get("degree") or 3)
    if int(mults[0]) >= degree + 1 and int(mults[-1]) >= degree + 1:
        return params
    try:
        from simplecadapi._cpp.occt.TColgp import TColgp_Array1OfPnt
        from simplecadapi._cpp.occt.TColStd import TColStd_Array1OfInteger, TColStd_Array1OfReal
        from simplecadapi._cpp.occt.Geom import Geom_BSplineCurve
        from simplecadapi._cpp.occt.gp import gp_Pnt

        poles = TColgp_Array1OfPnt(1, len(control_points))
        for index, point in enumerate(control_points, 1):
            poles.SetValue(index, gp_Pnt(*[float(v) for v in point[:3]]))
        knot_array = TColStd_Array1OfReal(1, len(knots))
        mult_array = TColStd_Array1OfInteger(1, len(mults))
        for index, (knot, mult) in enumerate(zip(knots, mults), 1):
            knot_array.SetValue(index, float(knot))
            mult_array.SetValue(index, int(mult))
        weights = params.get("weights") or [1.0] * len(control_points)
        weight_array = TColStd_Array1OfReal(1, len(control_points))
        for index, weight in enumerate(weights, 1):
            weight_array.SetValue(index, float(weight))
        curve = Geom_BSplineCurve(
            poles, weight_array, knot_array, mult_array, degree,
            bool(params.get("periodic", False)),
        )
        curve.Segment(curve.FirstParameter(), curve.LastParameter())
        enriched = dict(params)
        enriched["control_points"] = [
            [curve.Pole(i).X(), curve.Pole(i).Y(), curve.Pole(i).Z()]
            for i in range(1, curve.NbPoles() + 1)
        ]
        enriched["knots"] = [curve.Knot(i) for i in range(1, curve.NbKnots() + 1)]
        enriched["multiplicities"] = [
            curve.Multiplicity(i) for i in range(1, curve.NbKnots() + 1)
        ]
        enriched["weights"] = [
            curve.Weight(i) for i in range(1, curve.NbPoles() + 1)
        ]
        enriched["periodic"] = bool(curve.IsPeriodic())
        return enriched
    except Exception:
        return params


def _sanitize_solidworks_params(value: Any) -> Any:
    """Drop recorded topology indices so the runtime must match by geometry."""

    if isinstance(value, dict):
        cleaned: Dict[str, Any] = {}
        for key, child in value.items():
            if key in {
                "selected_edge_indices",
                "selected_face_indices",
                "edge_index_param",
                "face_index_param",
                "topo_id",
            }:
                continue
            if key == "metadata_geo":
                child_cleaned = _sanitize_solidworks_params(child)
                if isinstance(child_cleaned, dict):
                    child_cleaned = {
                        k: v
                        for k, v in child_cleaned.items()
                        if k not in {"edge_index", "face_index"}
                    }
                if child_cleaned:
                    cleaned[key] = child_cleaned
                continue
            cleaned[key] = _sanitize_solidworks_params(child)
        return cleaned
    if isinstance(value, (list, tuple)):
        return [_sanitize_solidworks_params(item) for item in value]
    return value


class _SolidWorksCompiler(
    PrimitiveEmitterMixin,
    GeometryEmitterMixin,
    SelectionEmitterMixin,
    FeatureEmitterMixin,
    BooleanEmitterMixin,
    TransformEmitterMixin,
    ProductEmitterMixin,
):
    """Compile one canonical payload into a per-node SolidWorks script."""

    def __init__(
        self,
        document_name: str = "SimpleCADModel",
        *,
        visible: bool = False,
        solidworks_version: str = "2025",
    ) -> None:
        self._context = SolidWorksCompileContext(
            document_name=document_name,
            visible=visible,
            solidworks_version=solidworks_version,
        )

    @property
    def document_name(self) -> str:
        return self._context.document_name

    @property
    def _source_graph(self) -> Optional[OperationGraph]:
        return self._context.source_graph

    def _node_inputs(self, node: OperationNode) -> List[Dict[str, Any]]:
        parents = [{"node_id": str(input_ref.node_id)} for input_ref in node.inputs]
        recorded = node.params.get('input_refs') or ()
        if node.op in SINGLE_BODY_BOOLEANS:
            if 'input_refs' not in node.params:
                return [{"node_id": parent, "output_slot": slot}
                        for parent, slot in legacy_boolean_operand_slots(node)]
            count = boolean_operand_count(node)
            if count is not None and len(recorded) != count:
                raise ValueError(f'{node.op} {node.node_id} expected {count} ordered Boolean operands')
            return [{"node_id": str(ref['node_id']), "output_slot": int(ref.get('output_slot', 0))}
                    for ref in recorded]
        if recorded and (str(node.op).endswith('_rworkplane') or str(node.op) in {
            'make_surface_patch_rface', 'make_loft_rshell', 'trim_surface_rface',
            'make_face_from_wire_rface', 'make_face_from_wires_rface',
            'make_draft_rsolid', 'make_twisted_sweep_rsolid', 'make_transform_rsolid',
            'make_cut_rsolid_list', 'make_boolean_rsolidlist',
            'make_extrude_until_rsolid', 'make_offset_rsolid', 'make_inset_face_rsolid',
            'make_sweep_multisection_rsolid',
            'make_2d_cut_rface', 'make_2d_union_rface', 'make_2d_intersect_rface',
        }):
            return [{"node_id": str(ref['node_id']), "output_slot": int(ref.get('output_slot', 0))}
                    for ref in recorded]
        return parents

    def _solidworks_params(self, node: OperationNode) -> Dict[str, Any]:
        params = _sanitize_solidworks_params(dict(node.params))
        op = str(node.op)
        if op in {"make_angle_arc_redge", "make_circle_redge"}:
            params = _curve_params_with_kernel_axes(params)
        elif op == "make_interpolated_spline_redge":
            params = _interpolated_curve_params(
                params, getattr(node, "context", None)
            )
        elif op == "make_spline_redge":
            params = _clamped_spline_params(params)
        elif op == "make_scale_rsolid":
            params['_scale_context'] = dict(node.context or {})
            factors = params['factors']
            axes = tuple(tuple(params['_scale_context'].get(key, axis)) for key, axis in zip(
                ('x_axis', 'y_axis', 'z_axis'), ((1, 0, 0), (0, 1, 0), (0, 0, 1)),
            ))
            if min(factors) < 0 or (len(set(factors)) > 1 and axes != ((1, 0, 0), (0, 1, 0), (0, 0, 1))):
                from .affine import factor_affine_transform

                params['_affine_factors'] = factor_affine_transform(
                    [[factors[i] if j == i else 0. for j in range(3)] + [(1. - factors[i]) * params['center'][i]]
                     for i in range(3)] + [[0., 0., 0., 1.]], params['_scale_context'],
                )
        elif op == "make_transform_rsolid":
            from .affine import factor_affine_transform

            params['_affine_factors'] = factor_affine_transform(params['matrix'], dict(node.context or {}))
        elif op.endswith('_rworkplane') or op in {
            "make_draft_rsolid", "make_twisted_sweep_rsolid", "make_point_rvertex", "make_extrude_until_rsolid",
            "make_sweep_multisection_rsolid",
        }:
            params['_feature_context'] = dict(node.context or {})
        elif op in {"make_bezier_surface_rface", "make_cylindrical_surface_rface"}:
            params['_surface_context'] = dict(node.context or {})
            if op == "make_cylindrical_surface_rface" and params.get('x_direction') is None:
                params['x_direction'] = _occ_default_axes(params['axis'])[0]
        from .surface_geometry import EVALUATED_CURVE_OPS, evaluated_curve_profile

        if op in EVALUATED_CURVE_OPS:
            params['_evaluated_curve'] = evaluated_curve_profile(self._replayed_shapes[str(node.node_id)][0])
        elif str(node.node_id) in self._cylindrical_trims:
            params['_cylindrical_trim'] = self._cylindrical_trims[str(node.node_id)]
        elif str(node.node_id) in self._evaluated_surfaces:
            params['_evaluated_surface'] = self._evaluated_surfaces[str(node.node_id)]
        elif op in {'make_cut_rsolid_list', 'make_boolean_rsolidlist'}:
            from .surface_geometry import solid_selector

            params['_output_selectors'] = [solid_selector(shape) for shape in self._replayed_shapes[str(node.node_id)]]
        elif op == 'make_extrude_until_rsolid':
            from .surface_geometry import extrusion_stop_selector

            inputs = self._node_inputs(node)
            targets = [self._replayed_shapes[ref['node_id']][int(ref.get('output_slot', 0))] for ref in inputs[1:]]
            params['_extrusion_stop'] = extrusion_stop_selector(self._replayed_shapes[str(node.node_id)][0], targets)
        elif op in {'make_2d_cut_rface', 'make_2d_union_rface', 'make_2d_intersect_rface'}:
            from .surface_geometry import face_selector

            params['_result_face'] = face_selector(self._replayed_shapes[str(node.node_id)][0])
        elif op == 'fill_holes_rshell':
            shell = self._surface_shells[str(node.inputs[0].node_id)]
            params['_fill_boundaries'] = fill_boundary_selectors(shell, params.get('hole_indices'), params['tolerance'])
        elif op == 'free_boundaries_rwirelist':
            shell = self._surface_shells[str(node.inputs[0].node_id)]
            params['_free_boundaries'] = free_boundary_selectors(shell, params['tolerance'])
            if len(params['_free_boundaries']) != int(node.output_count):
                raise ValueError('SolidWorks free boundary analysis disagrees with the recorded output count')
        elif op == "evaluate_assembly_definition":
            params = evaluated_assembly_params(params)
        return params

    def translate_model_json_to_script(
        self,
        json_str: str,
        *,
        output_path: Optional[str] = None,
    ) -> str:
        payload = import_model_json(json_str)
        graph = payload.get("graph")
        if not isinstance(graph, OperationGraph):
            raise ValueError(
                "SolidWorks translation requires model JSON with a canonical low-level graph"
            )
        if graph.node_count == 0:
            raise ValueError(
                "SolidWorks translation requires model JSON with a non-empty canonical low-level graph"
            )
        return self.translate_model_payload_to_script(
            payload, graph=graph, output_path=output_path
        )

    def translate_model_payload_to_script(
        self,
        payload: Dict[str, Any],
        *,
        graph: OperationGraph,
        output_path: Optional[str] = None,
    ) -> str:
        leaf_ids = payload.get("leaf_ids")
        if isinstance(leaf_ids, list) and leaf_ids:
            self._context.declared_result_node_id_list = [
                str(value) for value in leaf_ids
            ]
        else:
            self._context.declared_result_node_id_list = [
                leaf.node_id for leaf in graph.leaf_nodes()
            ]
        self._context.source_graph = graph
        self._context.result_state_node_ids = _assembly_state_result_node_ids(
            graph, self._context.declared_result_node_id_list
        )
        self._context.result_node_id_list = _preferred_result_node_ids(
            graph, self._context.declared_result_node_id_list
        )
        self._context.active_result_state = next(
            (
                state
                for state, node_ids in self._context.result_state_node_ids.items()
                if node_ids == self._context.result_node_id_list
            ),
            None,
        )
        self._context.result_node_ids = set(self._context.result_node_id_list)

        closure_ids = _result_dependency_node_ids(
            graph, self._context.result_node_id_list
        )
        nodes_in_closure = [
            node
            for node in graph.topological_order()
            if str(node.node_id) in closure_ids
        ]
        self._evaluated_surfaces = {}
        self._cylindrical_trims = {}
        self._surface_shells = {}
        surface_ids = [str(node.node_id) for node in nodes_in_closure if str(node.op) in EVALUATED_FACE_OPS]
        from .surface_geometry import EVALUATED_CURVE_OPS

        curve_ids = [str(node.node_id) for node in nodes_in_closure if str(node.op) in EVALUATED_CURVE_OPS]
        shell_ids = list(dict.fromkeys(str(node.inputs[0].node_id) for node in nodes_in_closure
                                      if str(node.op) in {'fill_holes_rshell', 'free_boundaries_rwirelist'}))
        set_ids = [str(node.node_id) for node in nodes_in_closure
                   if str(node.op) in {'make_cut_rsolid_list', 'make_boolean_rsolidlist', 'make_extrude_until_rsolid',
                                       'make_2d_cut_rface', 'make_2d_union_rface', 'make_2d_intersect_rface'}]
        set_ids.extend(str(ref.node_id) for node in nodes_in_closure if str(node.op) == 'make_extrude_until_rsolid'
                       for ref in node.inputs[1:])
        trim_carriers = {str(node.node_id): self._node_inputs(node)[0] for node in nodes_in_closure
                         if str(node.op) == 'trim_surface_rface'}
        replay_ids = list(dict.fromkeys(surface_ids + shell_ids + set_ids + curve_ids
                                       + [ref['node_id'] for ref in trim_carriers.values()]))
        self._replayed_shapes = {}
        if replay_ids:
            from simplecadapi.recording.serializer import _execute_graph

            needed = _result_dependency_node_ids(graph, replay_ids)
            surface_graph = graph.to_dict()
            surface_graph['nodes'] = [node for node in surface_graph['nodes'] if str(node['node_id']) in needed]
            surface_graph['edges'] = [(source, target) for source, target in surface_graph['edges']
                                      if source in needed and target in needed]
            replayed = iter(_execute_graph(OperationGraph.from_dict(surface_graph), replay_ids))
            for node_id in replay_ids:
                node = graph.get_node(node_id)
                self._replayed_shapes[node_id] = [next(replayed) for _ in range(node.output_count)]
            for node_id in surface_ids:
                surface = self._replayed_shapes[node_id][0]
                if ref := trim_carriers.get(node_id):
                    carrier = self._replayed_shapes[ref['node_id']][ref.get('output_slot', 0)]
                    projection = cylindrical_trim_projection(carrier, surface)
                    if projection is not None:
                        self._cylindrical_trims[node_id] = projection
                        continue
                self._evaluated_surfaces[node_id] = evaluated_face_data(surface)
            self._surface_shells = {node_id: self._replayed_shapes[node_id][0] for node_id in shell_ids}
        payload_dict = self._payload_to_jsonable(payload, graph, nodes_in_closure)
        if os.environ.get("SIMPLECAD_SW_PERSIST_TOPOLOGY", "1") != "0":
            detail_edge_catalog = _recorded_detail_edge_catalog(
                graph, self._context.result_node_id_list
            )
            if detail_edge_catalog:
                catalog_json = json.dumps(
                    detail_edge_catalog,
                    ensure_ascii=True,
                    separators=(",", ":"),
                    sort_keys=True,
                ).encode("ascii")
                payload_dict["solidworks_detail_edge_catalog_z"] = (
                    base64.b64encode(zlib.compress(catalog_json, level=9)).decode(
                        "ascii"
                    )
                )

        node_lines: List[str] = []
        for node in nodes_in_closure:
            emitted = emit_native_node(self, node)
            if emitted is None and str(node.op).endswith('_rsketch'):
                emitted = self._emit_geometry(node)
            if emitted is None:
                raise TranslationRequestError(
                    "solidworks",
                    "translate_model_payload",
                    ErrorGuidance(
                        what_happened=(
                            "The SolidWorks runtime has no emitter for op "
                            f"{node.op!r}."
                        ),
                        possible_causes=(
                            "The graph contains an operation outside the "
                            "SolidWorks emitter registry.",
                        ),
                        how_to_fix=(
                            "Extend EMITTER_METHOD_BY_OP in "
                            "solidworks_translator.emitters.registry.",
                        ),
                    ),
                )
            node_lines.extend(emitted)

        return self._assemble_script(payload_dict, node_lines, output_path)

    def _payload_to_jsonable(
        self,
        payload: Dict[str, Any],
        source_graph: OperationGraph,
        nodes_in_closure: List[OperationNode],
    ) -> Dict[str, Any]:
        nodes = [
            {
                "node_id": str(node.node_id),
                "op": str(node.op),
                "params": self._solidworks_params(node),
                "inputs": self._node_inputs(node),
                "param_exprs": node.param_exprs or {},
                # Keep the source mapping in the generated runtime.  The
                # mapping is already part of the canonical graph and is used
                # only for presentation names, so it does not change replay
                # semantics or any native operation parameters.
                "source": dict(node.source) if isinstance(node.source, dict) else {},
            }
            for node in nodes_in_closure
        ]
        return {
            "schema_version": str(payload.get("schema_version", "2.0")),
            "graph": {
                "graph_id": str(getattr(source_graph, "graph_id", "graph")),
                "nodes": nodes,
            },
            "leaf_ids": [str(v) for v in payload.get("leaf_ids", [])],
            "expression_graph": payload.get("expression_graph") or {},
        }

    def _assemble_script(
        self,
        payload_dict: Dict[str, Any],
        node_lines: List[str],
        output_path: Optional[str],
    ) -> str:
        return (
            "from __future__ import annotations\n"
            "\n"
            "import base64\n"
            "import glob\n"
            "import hashlib\n"
            "import json\n"
            "import math\n"
            "import os\n"
            "import shutil\n"
            "import time\n"
            "import traceback\n"
            "import zlib\n"
            "\n"
            "import pythoncom\n"
            "import win32com.client\n"
            "\n"
            f"DOC_NAME = {_json_ascii(self.document_name)}\n"
            f"VISIBLE = {_py_literal(bool(self._context.visible))}\n"
            f"SOLIDWORKS_VERSION = {_json_ascii(str(self._context.solidworks_version))}\n"
            f"MODEL_PAYLOAD = {_py_literal(payload_dict)}\n"
            f"DECLARED_RESULT_NODE_IDS = {_py_literal(self._context.declared_result_node_id_list)}\n"
            f"RESULT_STATE_NODE_IDS = {_py_literal(self._context.result_state_node_ids)}\n"
            f"ACTIVE_RESULT_STATE = {_py_literal(self._context.active_result_state)}\n"
            f"RESULT_NODE_IDS = {_py_literal(self._context.result_node_id_list)}\n"
            f"OUTPUT_PATH = {_json_ascii(os.path.abspath(output_path)) if output_path else 'None'}\n"
            "\n"
            "# SolidWorks runtime\n"
            + assemble_runtime_source()
            + "\n"
            "def main():\n"
            "    pythoncom.CoInitialize()\n"
            "    runtime = None\n"
            "    try:\n"
            "        runtime = SimpleCADSolidWorksRuntime(MODEL_PAYLOAD, DOC_NAME, RESULT_NODE_IDS, visible=VISIBLE, solidworks_version=SOLIDWORKS_VERSION)\n"
            + "\n".join(node_lines)
            + "\n        runtime.finalize(output_path=OUTPUT_PATH)\n"
            "        print(json.dumps({'document_name': DOC_NAME, 'output_path': OUTPUT_PATH, 'strategy': 'operation_graph_native'}))\n"
            "    except BaseException as error:\n"
            "        if runtime is not None:\n"
            "            runtime.mark_failed(error)\n"
            "        raise\n"
            "    finally:\n"
            "        if runtime is not None:\n"
            "            runtime.finish()\n"
            "        else:\n"
            "            pythoncom.CoUninitialize()\n"
            "\n"
            "\n"
            "if __name__ == '__main__':\n"
            "    try:\n"
            "        main()\n"
            "    except Exception:\n"
            "        traceback.print_exc()\n"
            "        raise\n"
        )


class SolidWorksTranslator(BaseTranslator):
    """Public, stateless facade for SolidWorks script translation."""

    def __init__(
        self,
        document_name: str = "SimpleCADModel",
        *,
        output_path: Optional[str] = None,
        visible: bool = False,
        solidworks_version: str = "2025",
    ) -> None:
        self.document_name = str(document_name)
        self.output_path = output_path
        self.visible = bool(visible)
        self.solidworks_version = normalize_solidworks_version(solidworks_version)

    @property
    def capabilities(self) -> BackendCapabilities:
        return CAPABILITIES

    def _preflight(self, graph: OperationGraph, result_node_id: str) -> None:
        needed = _dependency_node_ids(graph, [result_node_id])
        supported = _supported_ops()
        unsupported = sorted(
            {
                node.op
                for node in graph.nodes
                if str(node.node_id) in needed and str(node.op) not in supported
            }
        )
        if unsupported:
            joined = "; ".join(f"{op} ({CAPABILITIES.operations[op].reason})" if op.startswith("load_brep_region_")
                               else op for op in unsupported)
            raise TranslationRequestError(
                "solidworks",
                "translate_model_payload",
                ErrorGuidance(
                    what_happened=(
                        "The result graph uses unsupported SolidWorks "
                        f"operations: {joined}."
                    ),
                    possible_causes=(
                        "The model uses canonical operations not implemented "
                        "by the contributed SolidWorks runtime.",
                    ),
                    how_to_fix=(
                        "Lower the model to operations declared by "
                        "solidworks_translator.CAPABILITIES.",
                        "Use another translator backend for this model.",
                    ),
                ),
            )

    def _compiler(self) -> _SolidWorksCompiler:
        return _SolidWorksCompiler(
            self.document_name,
            visible=self.visible,
            solidworks_version=self.solidworks_version,
        )

    def translate_notebook_to_script(self, path, *, preserve_math: bool = False,
                                     preserve_parameters: tuple[str, ...] = ()) -> str:
        """Retain named expressions only if the recorded geometry inputs agree."""
        from ..freecad_translator.source_capture import load_notebook_payload, preserve_notebook_math

        payload = load_notebook_payload(path)
        if preserve_math or preserve_parameters:
            payload, _ = preserve_notebook_math(
                path, payload, include_sqrt=preserve_math, include_trigonometry=preserve_math,
                parameter_names=preserve_parameters,
            )
        graph = OperationGraph.from_dict(payload["graph"])
        return self.translate_model_payload_to_script(payload, graph=graph)

    def translate_model_json_to_script(
        self, json_str: str, *, output_path: Optional[str] = None
    ) -> str:
        return self._compiler().translate_model_json_to_script(
            json_str, output_path=self.output_path if output_path is None else output_path
        )

    def translate_model_payload_to_script(
        self,
        payload: Dict[str, Any],
        *,
        graph: Optional[OperationGraph] = None,
    ) -> str:
        source_graph = graph or payload.get("graph")
        if not isinstance(source_graph, OperationGraph) or source_graph.node_count == 0:
            raise ValueError(
                "SolidWorks translation requires a non-empty canonical graph"
            )
        return self._compiler().translate_model_payload_to_script(
            payload, graph=source_graph, output_path=self.output_path
        )

    def translate_model_json(self, json_str: str) -> TranslationArtifact:
        return TranslationArtifact(
            backend_id="solidworks",
            target_id="solidworks_script",
            media_type="text/x-python",
            suggested_suffix=".py",
            content=self.translate_model_json_to_script(json_str),
            metadata={
                "document_name": self.document_name,
                "solidworks_version": self.solidworks_version,
            },
        )

    def translate_model_payload(
        self,
        payload: Dict[str, Any],
        *,
        graph: Optional[OperationGraph] = None,
    ) -> TranslationArtifact:
        return TranslationArtifact(
            backend_id="solidworks",
            target_id="solidworks_script",
            media_type="text/x-python",
            suggested_suffix=".py",
            content=self.translate_model_payload_to_script(payload, graph=graph),
            metadata={
                "document_name": self.document_name,
                "solidworks_version": self.solidworks_version,
            },
        )

    def translate_product_package(
        self,
        data: Any,
        **_options: Any,
    ) -> TranslationArtifact:
        from simplecadapi.exporter.package_units import ProductPackageInput  # noqa: F401
        from ..product_graph import build_product_graph_view
        from ..brep_regions import package_root

        view = build_product_graph_view(data)
        self._preflight(view.graph, view.root_result_node_id)
        compiler = self._compiler()
        compiler.region_root = package_root(data)
        script = compiler.translate_model_payload_to_script(
            view.model_payload(), graph=view.graph, output_path=self.output_path
        )
        return TranslationArtifact(
            backend_id="solidworks",
            target_id="solidworks_script",
            media_type="text/x-python",
            suggested_suffix=".py",
            content=script,
            metadata={
                "document_name": self.document_name,
                "solidworks_version": self.solidworks_version,
                "root_definition_id": view.root_definition_id,
                "root_definition_kind": view.root_definition_kind,
                "definition_ids": view.definition_ids,
                "target_runtime_validated": False,
            },
        )


__all__ = ["SolidWorksTranslator"]
