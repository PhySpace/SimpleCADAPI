"""Polygonal hidden-line removal on the SDK's own OCCT kernel."""

import math

from simplecadapi._cpp._native._occt import _polygonal_hlr
from simplecadapi._cpp.occt.BRepAdaptor import BRepAdaptor_Curve
from simplecadapi._cpp.occt.BRepBuilderAPI import BRepBuilderAPI_Copy
from simplecadapi._cpp.occt.BRepMesh import BRepMesh_IncrementalMesh
from simplecadapi._cpp.occt.HLRAlgo import HLRAlgo_Projector
from simplecadapi._cpp.occt.TopAbs import TopAbs_EDGE
from simplecadapi._cpp.occt.TopExp import TopExp_Explorer
from simplecadapi._cpp.occt.TopoDS import TopoDS
from simplecadapi._cpp.occt.gp import gp_Ax2, gp_Dir, gp_Pnt


def mesh_shape(shape, deflection):
    # Meshing attaches triangulations to faces. Keep them off the caller's shape.
    mesh = BRepBuilderAPI_Copy(shape, True, False).Shape()
    build = BRepMesh_IncrementalMesh(mesh, deflection, False, 0.16, False)
    if not build.IsDone():
        raise RuntimeError("Polygonal projection could not mesh the source solid")
    return mesh


def projected_segments(mesh, frame):
    right, _, normal = frame
    projector = HLRAlgo_Projector(gp_Ax2(gp_Pnt(0, 0, 0), gp_Dir(*normal), gp_Dir(*right)))
    seen = set()
    for compound, visible in zip(_polygonal_hlr(mesh, projector), (True, True, False, False), strict=True):
        explorer = TopExp_Explorer(compound, TopAbs_EDGE)
        while explorer.More():
            edge = BRepAdaptor_Curve(TopoDS.Edge_s(explorer.Current()))
            a, b = (
                edge.Value(t) for t in (edge.FirstParameter(), edge.LastParameter())
            )
            points = [(a.X(), a.Y()), (b.X(), b.Y())]
            key = tuple(sorted(tuple(round(v, 7) for v in p) for p in points))
            if math.dist(*points) > 1e-7 and key not in seen:
                seen.add(key)
                yield points, visible
            explorer.Next()
