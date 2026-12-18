"""Exact, bounded B-spline data shared by CAD script generators."""
from simplecadapi._cpp.occt.BRep import BRep_Tool
from simplecadapi._cpp.occt.BRepAdaptor import BRepAdaptor_Curve
from simplecadapi._cpp.occt.Geom import Geom_TrimmedCurve
from simplecadapi._cpp.occt.GeomConvert import GeomConvert
from simplecadapi._cpp.occt.TopAbs import TopAbs_REVERSED
from simplecadapi._cpp.occt.TopoDS import TopoDS


def _expand_knots(knots, multiplicities):
    return [float(knot) for knot, multiplicity in zip(knots, multiplicities) for _ in range(multiplicity)]


def _bounded_curve(edge):
    basis = BRep_Tool.Curve_s(edge)
    if basis is None:
        raise ValueError('Surface trim contains an edge with no 3D curve')
    adaptor = BRepAdaptor_Curve(edge)
    bounded = Geom_TrimmedCurve(basis, adaptor.FirstParameter(), adaptor.LastParameter())
    curve = GeomConvert.CurveToBSplineCurve_s(bounded)
    if curve.IsPeriodic():
        curve.SetNotPeriodic()
    if edge.Orientation() == TopAbs_REVERSED:
        curve.Reverse()
    return {
        'tolerance': float(BRep_Tool.Tolerance_s(edge)),
        'poles': [curve.Pole(index).Coord() for index in range(1, curve.NbPoles() + 1)],
        'weights': [curve.Weight(index) for index in range(1, curve.NbPoles() + 1)] if curve.IsRational() else None,
        'order': curve.Degree() + 1,
        'knots': _expand_knots([curve.Knot(index) for index in range(1, curve.NbKnots() + 1)],
                               [curve.Multiplicity(index) for index in range(1, curve.NbKnots() + 1)]),
    }


def evaluated_curve_profile(edge):
    curve = _bounded_curve(TopoDS.Edge_s(edge.wrapped))
    distinct = []
    multiplicities = []
    for knot in curve['knots']:
        if not distinct or knot != distinct[-1]:
            distinct.append(knot)
            multiplicities.append(1)
        else:
            multiplicities[-1] += 1
    return {'kind': 'edge', 'type': 'spline', 'controls': curve['poles'], 'degree': curve['order'] - 1,
            'knots': distinct, 'multiplicities': multiplicities, 'weights': curve['weights'] or [],
            'periodic': False, 'require_exact_spline': True}
