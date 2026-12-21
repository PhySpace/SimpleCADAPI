"""Check native BREP preservation separately from STEP exchange precision."""
import io

import numpy as np
from simplecadapi._cpp import _occt as occ


# The STEP file declares a one-micron uncertainty. Native BREP keeps its own per-edge tolerances.
EXCHANGE_MM = 0.001


def entities(shape, kind):
    cursor = occ.TopExp_Explorer(shape, kind)
    while cursor.More():
        yield cursor.Current()
        cursor.Next()


def native_copy(shape):
    stream = io.BytesIO()
    occ.BRepTools.Write_s(shape, stream)
    stream.seek(0)
    restored = occ.TopoDS_Shape()
    occ.BRepTools.Read_s(restored, stream, occ.BRep_Builder())
    return restored, stream.getvalue()


def save_native(shape, path):
    restored, data = native_copy(shape)
    if not occ.BRepCheck_Analyzer(restored, theIsExact=True).IsValid():
        raise ValueError("Native BREP failed strict readback")
    path.write_bytes(data)


def check_step(shape):
    if not occ.BRepCheck_Analyzer(shape).IsValid():
        raise ValueError("STEP failed OCCT readback")
    exact = occ.BRepCheck_Analyzer(shape, theIsExact=True)
    result = dict(default_valid=True, native_tolerances_valid=exact.IsValid(),
                  exchange_mm=EXCHANGE_MM, affected_faces=0, max_sampled_trim_mm=0.)
    if exact.IsValid():
        return result
    # Default STEP transfer may reset tolerances on intersection edges to Precision::Confusion.
    # Inspect offending trims before checking a separate copy at the declared exchange precision.
    tool = occ.BRep_Tool
    worst = 0.
    for face in entities(shape, occ.TopAbs_FACE):
        if exact.IsValid(face):
            continue
        result["affected_faces"] += 1
        face = occ.TopoDS.Face_s(face)
        surface = tool.Surface_s(face)
        for edge in entities(face, occ.TopAbs_EDGE):
            edge = occ.TopoDS.Edge_s(edge)
            if tool.Degenerated_s(edge):
                continue
            planar = tool.CurveOnSurface_s(edge, face)
            spatial = tool.Curve_s(edge)
            for t in np.linspace(*tool.Range_s(edge, face), 101):
                uv = planar.Value(t)
                gap = spatial.Value(t).Distance(surface.Value(uv.X(), uv.Y()))
                if not np.isfinite(gap) or gap > EXCHANGE_MM:
                    raise ValueError(f"STEP edge discrepancy {gap} mm")
                worst = max(worst, gap)
    result["max_sampled_trim_mm"] = worst
    copy, _ = native_copy(shape)
    builder = occ.BRep_Builder()
    for edge in entities(copy, occ.TopAbs_EDGE):
        builder.UpdateEdge(occ.TopoDS.Edge_s(edge), EXCHANGE_MM)
    for vertex in entities(copy, occ.TopAbs_VERTEX):
        vertex = occ.TopoDS.Vertex_s(vertex)
        builder.UpdateVertex(vertex, tool.Pnt_s(vertex), EXCHANGE_MM)
    if not occ.BRepCheck_Analyzer(copy, theIsExact=True).IsValid():
        raise ValueError("STEP fails strict geometric check at exchange precision")
    return result
