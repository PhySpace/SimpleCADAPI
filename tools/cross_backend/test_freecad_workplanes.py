"""Reopen and edit FreeCAD examples. Run using FreeCAD's Python and pass the Atlas build directory."""

import math
from pathlib import Path
import sys


def verify(root):
    import FreeCAD as App
    import Part  # noqa: F401
    import Sketcher  # noqa: F401

    cases = {
        "wp_axis": ("NormalToEdge", (0, 0, 2)),
        "wp_explicit": ("Deactivated", (0, 0, 2)),
        "wp_face": ("FlatFace", (0, 0, 4)),
        "wp_mid": ("FlatFace", (0, 0, 2)),
        "wp_normal": ("NormalToEdge", (0, 3.75, 5)),
        "wp_offset": ("ObjectXY", (0, 0, 2)),
        "wp_points": ("ThreePointsPlane", (0, 0, 3)),
    }
    for name, (mode, expected) in cases.items():
        doc = App.openDocument(str(root / name / "fc.FCStd"))
        try:
            doc.recompute()
            sketch, = (obj for obj in doc.Objects if obj.TypeId == "Sketcher::SketchObject")
            body, = (obj for obj in doc.Objects if obj.TypeId == "Part::Extrusion")
            assert sketch.MapMode == "ObjectXY", name
            plane = sketch.AttachmentSupport[0][0]
            assert plane.TypeId == "PartDesign::Plane" and plane.MapMode == mode, name
            before = body.Shape.CenterOfGravity
            assert math.isclose(body.Shape.Volume, math.pi * 14**2 * 12), name
            if name in ("wp_face", "wp_mid"):
                plane.AttachmentSupport[0][0].Height = 16
            elif name == "wp_normal":
                plane.MapPathParameter = 0.75
            elif name == "wp_points":
                for point, _ in plane.AttachmentSupport:
                    point.Z = point.Z.Value + 3
            elif name == "wp_axis":
                axis = plane.AttachmentSupport[0][0]
                axis.Z1 = axis.Z2 = 2
            elif name == "wp_explicit":
                plane.Placement = App.Placement(App.Vector(0, 0, 7), App.Rotation())
            elif name == "wp_offset":
                placement = plane.AttachmentOffset
                placement.Base = App.Vector(0, 0, 7)
                plane.AttachmentOffset = placement
            doc.recompute()
            assert all(obj.isValid() for obj in (plane, sketch, body)), name
            assert body.Shape.isValid() and len(body.Shape.Solids) == 1, name
            shift = body.Shape.CenterOfGravity - before
            assert (shift - App.Vector(*expected)).Length < 1e-7, (name, shift, expected)
            print(name, "ok", "shift [mm]", tuple(round(x, 5) for x in shift))
        finally:
            App.closeDocument(doc.Name)


if __name__ == "__main__":
    verify(Path(sys.argv[1]).resolve())
