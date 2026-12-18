"""Serialize evaluated SDK faces as NURBS carriers and ordered, bounded trim curves."""

from __future__ import annotations

import math

from simplecadapi import free_boundaries_rwirelist, inspect_surface_rsurfacedata
from ..spline_geometry import _bounded_curve, _expand_knots, evaluated_curve_profile
from simplecadapi._cpp.occt.BRepAdaptor import BRepAdaptor_Curve, BRepAdaptor_Surface
from simplecadapi._cpp.occt.BRepTools import BRepTools, BRepTools_WireExplorer
from simplecadapi._cpp.occt.BRepBndLib import BRepBndLib
from simplecadapi._cpp.occt.Bnd import Bnd_Box
from simplecadapi._cpp.occt.GeomAbs import GeomAbs_Cylinder
from simplecadapi._cpp.occt.TopAbs import TopAbs_WIRE
from simplecadapi._cpp.occt.TopExp import TopExp_Explorer
from simplecadapi._cpp.occt.TopoDS import TopoDS
from simplecadapi.inspect.brep.io import measure_shape_mass_rtuple


from ..operation_registry import SOLIDWORKS

EVALUATED_FACE_OPS = {op for op, route in SOLIDWORKS.items() if route.evaluated == "face"}
EVALUATED_CURVE_OPS = {op for op, route in SOLIDWORKS.items() if route.evaluated == "curve"}


def solid_selector(solid):
    bounds = Bnd_Box()
    BRepBndLib.AddOptimal_s(solid.wrapped, bounds, False, False)
    box = bounds.Get()
    volume, center = measure_shape_mass_rtuple(solid.wrapped, 'volume')
    return {'kind': 'solid', 'volume': volume, 'center': center.tolist(),
            'bbox': {'min': box[:3], 'max': box[3:]}}


def face_selector(face):
    native = face.wrapped if hasattr(face, 'wrapped') else face
    box = Bnd_Box()
    BRepBndLib.AddOptimal_s(native, box, False, False)
    bounds = box.Get()
    area, center = measure_shape_mass_rtuple(native, 'area')
    return {'kind': 'face', 'area': abs(area), 'center': center.tolist(),
            'geom_type': str(BRepAdaptor_Surface(native).GetType()).split('_')[-1].upper(),
            'bbox': {'min': bounds[:3], 'max': bounds[3:]}}


def extrusion_stop_selector(result, targets):
    from simplecadapi._cpp.occt.BRepAlgoAPI import BRepAlgoAPI_Common
    from simplecadapi._cpp.occt.TopAbs import TopAbs_FACE

    def faces_of(shape):
        explorer = TopExp_Explorer(shape, TopAbs_FACE)
        while explorer.More():
            yield TopoDS.Face_s(explorer.Current())
            explorer.Next()

    candidates = []
    result_faces = [(face, abs(measure_shape_mass_rtuple(face, 'area')[0]))
                    for face in faces_of(result.wrapped)]
    for index, target in enumerate(targets):
        for candidate in faces_of(target.wrapped):
            for face, cap_area in result_faces:
                if cap_area <= 1e-9:
                    continue
                common = BRepAlgoAPI_Common(candidate, face)
                common.Build()
                if not common.IsDone() or common.Shape().IsNull():
                    continue
                area = abs(measure_shape_mass_rtuple(common.Shape(), 'area')[0])
                if abs(area - cap_area) <= max(1e-7, 1e-5 * cap_area):
                    candidates.append((index, face_selector(candidate)))
                    break
    if len(candidates) != 1:
        raise ValueError(f'Native up-to-surface extrusion requires one identifiable stop face, found {len(candidates)}')
    return candidates[0]


def _trim_curves(face):
    outer = BRepTools.OuterWire_s(face)
    if outer.IsNull():
        raise ValueError('Surface has no outer trim')
    wires = [outer]
    explorer = TopExp_Explorer(face, TopAbs_WIRE)
    while explorer.More():
        current = TopoDS.Wire_s(explorer.Current())
        if not current.IsSame(outer):
            wires.append(current)
        explorer.Next()
    loops = []
    for wire in wires:
        edges = BRepTools_WireExplorer(wire, face)
        loop = []
        while edges.More():
            loop.append(_bounded_curve(edges.Current()))
            edges.Next()
        if not loop:
            raise ValueError('Surface trim contains an empty loop')
        loops.append(loop)
    return loops


def evaluated_face_data(face):
    data = inspect_surface_rsurfacedata(face=face)
    if data['u_periodic'] or data['v_periodic']:
        raise ValueError('SolidWorks evaluated surface transfer currently requires a nonperiodic carrier')
    result = {
        'poles': data['poles'], 'weights': data['weights'] if data['rational'] else None,
        'u_order': data['u_degree'] + 1, 'v_order': data['v_degree'] + 1,
        'u_knots': _expand_knots(data['u_knots'], data['u_multiplicities']),
        'v_knots': _expand_knots(data['v_knots'], data['v_multiplicities']),
        'bounds': data['uv_bounds'],
        'loops': _trim_curves(face.wrapped) if data['trimmed'] else [],
    }
    result['bilinear_isoparametric_trim'] = _bilinear_isoparametric_trim(result)
    return result


def cylindrical_trim_projection(carrier, result):
    """Axial cylindrical bands can be split with projected station lines."""
    source, target = carrier.wrapped, result.wrapped
    surface = BRepAdaptor_Surface(source)
    if surface.GetType() != GeomAbs_Cylinder or BRepAdaptor_Surface(target).GetType() != GeomAbs_Cylinder:
        return None
    u0, u1, v0, v1 = BRepTools.UVBounds_s(source)
    lower_u, upper_u, lower_v, upper_v = BRepTools.UVBounds_s(target)
    if not (0. < u1 - u0 < math.pi and abs(lower_u - u0) < 1e-8 and abs(upper_u - u1) < 1e-8
            and v0 - 1e-7 <= lower_v < upper_v <= v1 + 1e-7):
        return None
    stations = [v - v0 for v in (lower_v, upper_v) if v0 + 1e-7 < v < v1 - 1e-7]
    if not stations:
        return None
    cylinder = surface.Cylinder()
    radius = cylinder.Radius()
    selector = face_selector(result)
    if not math.isclose(selector['area'], radius * (u1 - u0) * (upper_v - lower_v), rel_tol=1e-8):
        return None
    frame = cylinder.Position()
    axis = frame.Direction().Coord()
    x_axis, y_axis = frame.XDirection().Coord(), frame.YDirection().Coord()
    u_mid = (u0 + u1) / 2.
    chord = tuple(-math.sin(u_mid) * x + math.cos(u_mid) * y for x, y in zip(x_axis, y_axis))
    origin = tuple(x + v0 * z for x, z in zip(frame.Location().Coord(), axis))
    return {'origin': origin, 'chord': chord, 'axis': axis, 'half_span': 2. * radius,
            'stations': stations, 'result_face': selector}


def _bilinear_isoparametric_trim(data):
    if (data['u_order'], data['v_order']) != (2, 2) or data['weights'] is not None:
        return False
    poles, loops = data['poles'], data['loops']
    if (len(poles) != 2 or any(len(row) != 2 for row in poles) or len(loops) != 1 or len(loops[0]) != 4
            or any(edge['order'] != 2 or len(edge['poles']) != 2 for edge in loops[0])):
        return False
    first_u, last_u, first_v, last_v = data['bounds']
    u0, u1 = data['u_knots'][0], data['u_knots'][-1]
    v0, v1 = data['v_knots'][0], data['v_knots'][-1]
    if u1 <= u0 or v1 <= v0:
        return False
    corners = []
    for raw_u in (first_u, last_u):
        u = (raw_u - u0) / (u1 - u0)
        for raw_v in (first_v, last_v):
            v = (raw_v - v0) / (v1 - v0)
            corners.append(tuple(sum(weight * poles[i][j][axis]
                                     for i, j, weight in ((0, 0, (1-u)*(1-v)), (1, 0, u*(1-v)),
                                                          (0, 1, (1-u)*v), (1, 1, u*v)))
                                 for axis in range(3)))
    scale = max(1., *(math.dist(a, b) for a in corners for b in corners))
    starts = [edge['poles'][0] for edge in loops[0]]
    return all(sum(math.dist(point, corner) <= 1e-7 * scale for point in starts) == 1 for corner in corners)


def _wire_edge_selectors(wire):
    explorer = BRepTools_WireExplorer(wire.wrapped)
    selectors = []
    while explorer.More():
        edge = explorer.Current()
        curve = BRepAdaptor_Curve(edge)
        length, center = measure_shape_mass_rtuple(edge, 'length')
        box = Bnd_Box()
        BRepBndLib.AddOptimal_s(edge, box, False, False)
        bounds = box.Get()
        selectors.append({
            'kind': 'edge',
            'geom_type': str(curve.GetType()).split('_')[-1].upper(),
            'length': length, 'center': center.tolist(),
            'start': curve.Value(curve.FirstParameter()).Coord(),
            'end': curve.Value(curve.LastParameter()).Coord(),
            'bbox': {'min': bounds[:3], 'max': bounds[3:]},
        })
        explorer.Next()
    if not selectors:
        raise ValueError('A shell free boundary has no edges')
    return selectors


def free_boundary_selectors(shell, tolerance):
    wires = free_boundaries_rwirelist(shell=shell, tolerance=float(tolerance))
    return [{'closed': wire.wrapped.Closed(), 'edges': _wire_edge_selectors(wire)} for wire in wires]


def fill_boundary_selectors(shell, indices, tolerance):
    wires = free_boundaries_rwirelist(shell=shell, tolerance=float(tolerance))
    selected = wires if indices is None else [wires[int(index)] for index in indices]
    return [_wire_edge_selectors(wire) for wire in selected]
