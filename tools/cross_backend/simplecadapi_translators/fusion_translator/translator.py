"""Offline front-end for creating a Fusion runtime manifest."""

from __future__ import annotations

import base64
import json
import zlib
from pathlib import Path
from typing import Any

from simplecadapi.exporter.package_units import read_product_package_translation_units

from ..types import TranslationArtifact
from .capabilities import CAPABILITIES


def interpolated_curve(params):
    """Use the source interpolation convention, including the end tangents."""
    from simplecadapi._cpp.occt.GeomAPI import GeomAPI_Interpolate
    from simplecadapi._cpp.occt.TColgp import TColgp_HArray1OfPnt
    from simplecadapi._cpp.occt.gp import gp_Pnt

    points = params["points"]
    through = TColgp_HArray1OfPnt(1, len(points))
    for index, point in enumerate(points, 1):
        through.SetValue(index, gp_Pnt(*point))
    fit = GeomAPI_Interpolate(through, params.get("periodic", False), params.get("tolerance", 1e-6))
    fit.Perform()
    curve = fit.Curve()
    if curve.IsPeriodic():
        curve.SetNotPeriodic()
    def xyz(point):
        return [point.X(), point.Y(), point.Z()]
    knots = range(1,curve.NbKnots()+1)
    return dict(control_points=[xyz(curve.Pole(i)) for i in range(1,curve.NbPoles()+1)],
                degree=curve.Degree(), knots=[curve.Knot(i) for i in knots],
                multiplicities=[curve.Multiplicity(i) for i in knots],periodic=False)


def resolve_interpolations(graph):
    """Give both input paths the same source knots, control points and tangents."""
    for node in graph["nodes"]:
        if node["op"] == "make_interpolated_spline_redge":
            node["resolved_spline"] = interpolated_curve(node["params"])


class FusionTranslator:
    """Serialize a validated SimpleCAD package into a Fusion rebuild manifest.

    Fusion API objects can only be created inside the Fusion process. This class
    prepares the graph payload consumed by the in-process runtime instead of
    pretending to produce a native file outside Fusion.
    """

    @property
    def capabilities(self):
        return CAPABILITIES

    def translate_notebook(self, path: str | Path) -> TranslationArtifact:
        """Create a manifest from a trusted single-part program, preserving source dimensions."""
        from .notebook import notebook_manifest
        manifest = notebook_manifest(path)
        resolve_interpolations(manifest["graph"])
        return TranslationArtifact(
            backend_id="fusion", target_id="fusion_archive", media_type="application/json",
            suggested_suffix=".fusion-manifest.json",
            content=json.dumps(manifest, ensure_ascii=False, separators=(",", ":")),
            metadata={"source_sha256": manifest["source_sha256"], "definition_count": 1,
                      "runtime_required": "Autodesk Fusion"},
        )

    def translate_notebook_to_script(self, path: str | Path) -> str:
        return fusion_script(self.translate_notebook(path).content)

    def translate_product_package(self, data: Any, **options: Any) -> TranslationArtifact:
        package, units = read_product_package_translation_units(data)
        unit_rows = []
        for unit in units:
            feature_graph = unit.feature_graph.to_dict()
            graph = feature_graph["graph"]
            resolve_interpolations(graph)
            unit_rows.append(
                {
                    "definition_id": unit.definition.definition_id,
                    "graph": graph,
                    "expression_graph": feature_graph.get("expression_graph", {}),
                    "result_node_ids": feature_graph.get("result_node_ids", []),
                }
            )
        manifest = {
            "backend": "fusion",
            "package_hash": package.content_hash,
            "definitions": unit_rows,
            "options": dict(options),
        }
        content = json.dumps(manifest, ensure_ascii=False, separators=(",", ":"))
        return TranslationArtifact(
            backend_id="fusion",
            target_id="fusion_archive",
            media_type="application/json",
            suggested_suffix=".fusion-manifest.json",
            content=content,
            metadata={
                "package_hash": package.content_hash,
                "definition_count": len(units),
                "runtime_required": "Autodesk Fusion 360",
            },
        )


def fusion_script(content: str) -> str:
    """Create a Fusion script that leaves the new parametric part open."""
    manifest = json.loads(content)
    if "definitions" in manifest and len(manifest["definitions"]) != 1:
        raise ValueError("A Fusion part script needs exactly one part definition")
    payload = base64.b64encode(zlib.compress(content.encode("utf-8"))).decode("ascii")
    adapters = Path(__file__).resolve().parents[2]
    return f'''"""Build an editable part inside Autodesk Fusion using the local SimpleCADAPI adapter."""
import base64
import json
import sys
import zlib

ADAPTERS = {str(adapters)!r}


def run(context):
    import adsk.core
    import adsk.fusion
    if ADAPTERS not in sys.path:
        sys.path.insert(0, ADAPTERS)
    from simplecadapi_translators.fusion_translator.runtime import FusionGraphRebuilder
    from simplecadapi_translators.fusion_translator.source_frames import bind_rotations
    data = json.loads(zlib.decompress(base64.b64decode(PAYLOAD)))
    bind_rotations(data)
    part = data.get("definitions", [data])[0]
    app = adsk.core.Application.get()
    doc = app.documents.add(adsk.core.DocumentTypes.FusionDesignDocumentType)
    try:
        design = adsk.fusion.Design.cast(app.activeProduct)
        design.designType = adsk.fusion.DesignTypes.ParametricDesignType
        FusionGraphRebuilder(design).rebuild(part["graph"], part["expression_graph"], part["result_node_ids"])
        if not design.computeAll():
            raise RuntimeError("Fusion could not recompute the part")
        app.activeViewport.fit()
    except Exception:
        doc.close(False)
        raise


PAYLOAD = "{payload}"
'''


def write_fusion_manifest(data: Any, destination: str | Path, **options: Any) -> Path:
    artifact = FusionTranslator().translate_product_package(data, **options)
    path = Path(destination)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(artifact.content, encoding="utf-8")
    return path


__all__ = ["FusionTranslator", "write_fusion_manifest", "fusion_script"]
