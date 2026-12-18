"""Rebuild each supported solid example, then reopen its native file with FreeCADCmd."""

import json
import math
import os
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory
import unittest

import simplecadapi as scad
from simplecadapi_translators.freecad_translator.api import translate_product_package_to_freecad_script


FREECAD = os.environ.get("FREECAD_CMD") or shutil.which("FreeCADCmd")


def example(kind):
    if kind == "point":
        tip = scad.make_point_rvertex(x=0, y=0, z=35)
        loop = scad.make_circle_rwire(center=(0, 0, 0), radius=22)
        return scad.loft_rsolid(profiles=[loop, tip])
    if kind == "flatunion":
        left = scad.make_circle_rface(center=(-8, 0, 0), radius=16)
        right = scad.make_circle_rface(center=(8, 0, 0), radius=16)
        face = scad.make_2d_union_rface(face_a=left, face_b=right)
        return scad.extrude_rsolid(profile=face, direction=(0, 0, 1), distance=16)
    box = scad.make_box_rsolid(width=48, height=32, depth=12)
    if kind == "press":
        top = scad.ql.faces().where(scad.ql.prop("geom.center.z", ">", 11)).exactly(1)
        return scad.press_pull_rsolid(solid=box, face=top, distance=9)
    if kind == "until":
        face = scad.make_rectangle_rface(width=32, height=18)
        stop = scad.make_box_rsolid(width=60, height=50, depth=5, bottom_face_center=(0, 0, 26))
        return scad.extrude_until_rsolid(profile=face, target=stop)
    if kind == "multi":
        a = scad.make_rectangle_rface(width=32, height=18)
        b = scad.make_rectangle_rface(width=12, height=8, center=(0, 0, 34))
        path = scad.make_segment_rwire(start=(0, 0, 0), end=(0, 0, 34))
        return scad.sweep_multisection_rsolid(profiles=[a, b], path=path)
    if kind == "draft":
        faces = scad.ql.faces().where(scad.ql.prop("geom.center.x", ">", 20))
        return scad.draft_rsolid(solid=box, faces_to_draft=faces, angle=8)
    if kind == "offset":
        return scad.offset_rsolid(solid=box, amount=2)
    if kind == "inset":
        top = scad.ql.faces().where(scad.ql.prop("geom.center.z", ">", 11))
        return scad.inset_face_rsolid(solid=box, face=top, distance=4)
    if kind == "bset":
        tool = scad.make_cylinder_rsolid(radius=9, height=12)
        return scad.boolean_rsolidlist(left=[box], right=[tool], operation="cut")[0]
    if kind in ("left", "right"):
        slot = scad.make_box_rsolid(width=5, height=40, depth=16, bottom_face_center=(0, 0, -2))
        return scad.cut_rsolid_list(box, slot)[int(kind == "right")]
    if kind == "shear":
        matrix = ((1, 0, 0.5, 0), (0, 1, 0, 0), (0, 0, 1, 0), (0, 0, 0, 1))
        return scad.transform_rsolid(solid=box, matrix=matrix)
    raise ValueError(kind)


@unittest.skipUnless(FREECAD, "Set FREECAD_CMD to the FreeCADCmd executable")
class AdvancedFeatures(unittest.TestCase):
    def test_native_roundtrips(self):
        self._roundtrip(("until", "multi", "draft", "offset", "inset", "left", "right", "bset", "shear"))

    def test_editable_profiles(self):
        self._roundtrip(("press", "point", "flatunion"))

    def _roundtrip(self, cases):
        edits = {
            "press": ("Part::Extrusion", "LengthFwd", 10),
            "point": ("Part::Vertex", "Z", 40),
            "flatunion": ("Part::Circle", "Radius", 17),
        }
        for case in cases:
            with self.subTest(case=case), TemporaryDirectory() as folder:
                root = Path(folder)

                @scad.part(id=case)
                def build():
                    return scad.make_part_rpart(part_id=case, body=example(case))

                source = build()
                package = root / "model.scadpkg"
                scad.capture(source, package)
                script = translate_product_package_to_freecad_script(data=package)
                runner = root / "check.py"
                runner.write_text(script + f"\nedit = {edits.get(case)!r}\n" + '''
import json
doc.saveAs("model.FCStd")
App.closeDocument(doc.Name)
reopened = App.openDocument("model.FCStd")
reopened.recompute()
part = next(o for o in reopened.Objects if hasattr(o, "SimpleCADBodyFeature"))
shape = part.SimpleCADBodyFeature.Shape
result = [shape.isValid(), len(shape.Solids), shape.Volume, len(shape.Faces), shape.Solids[0].CenterOfMass.x]
if edit:
    kind, prop, value = edit
    target = next(o for o in reopened.Objects if o.TypeId == kind)
    setattr(target, prop, value)
    reopened.recompute()
    edited = part.SimpleCADBodyFeature.Shape
    result.extend([edited.isValid(), len(edited.Solids), edited.Volume])
with open("result.json", "w") as output:
    json.dump(result, output)
''', encoding="utf-8")
                process = subprocess.run([FREECAD, str(runner)], cwd=root, capture_output=True, timeout=45)
                result = root / "result.json"
                self.assertTrue(result.exists(), process.stderr[-1000:])
                valid, count, volume, faces, cx, *edited = json.loads(result.read_text())
                self.assertTrue(valid)
                self.assertEqual(count, 1)
                self.assertTrue(math.isclose(volume, source.value.body.get_volume(), rel_tol=1e-7))
                if case in edits:
                    self.assertEqual(edited[:2], [True, 1])
                    self.assertGreater(edited[2], volume)
                if case == "inset":
                    self.assertEqual(faces, 7)
                if case in ("left", "right"):
                    self.assertAlmostEqual(cx, -13.25 if case == "left" else 13.25)


if __name__ == "__main__":
    unittest.main()
