"""Evaluate only the dependency closure of edited splines in this definition."""
from simplecadapi import inspect_surface_rsurfacedata
from simplecadapi._cpp import OperationGraph
from simplecadapi.recording.serializer import _execute_graph
from ..operation_registry import FREECAD
from ..spline_geometry import evaluated_curve_profile

SPLINE_OPS = {op for op, route in FREECAD.items() if route.evaluated}

def evaluated_splines(graph, nodes):
    ids = [node.node_id for node in nodes if node.op in SPLINE_OPS]
    if not ids:
        return {}
    needed = set(ids)
    for node in reversed(nodes):
        if node.node_id in needed:
            needed.update(ref.node_id for ref in node.inputs)
    data = graph.to_dict()
    data['nodes'] = [n for n in data['nodes'] if n['node_id'] in needed]
    data['edges'] = [(a, b) for a, b in data['edges'] if a in needed and b in needed]
    shapes = _execute_graph(OperationGraph.from_dict(data), ids)
    result = {}
    for key, shape in zip(ids, shapes, strict=True):
        if FREECAD[graph.get_node(key).op].evaluated == 'curve':
            curve = evaluated_curve_profile(shape)
            curve['control_points'] = curve.pop('controls')
            curve['weights'] = curve['weights'] or None
            result[key] = {'_freecad_exact_bspline': curve}
        else:
            face = inspect_surface_rsurfacedata(face=shape)
            if face['trimmed']:
                raise ValueError(f"Edited surface {key} has trimming loops that require a separate trim")
            result[key] = {'_freecad_surface': {k: face[k] for k in (
                'poles', 'weights', 'rational', 'u_degree', 'v_degree', 'u_periodic', 'v_periodic',
                'u_knots', 'v_knots', 'u_multiplicities', 'v_multiplicities')}}
    return result
