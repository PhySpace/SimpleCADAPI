"""Regression tests for the two public inputs, without loading the Fusion SDK."""
import base64
from contextlib import redirect_stderr, redirect_stdout
import io
import json
from pathlib import Path
import runpy
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
import zlib

import simplecadapi as scad
from simplecadapi.runtime import run_notebook
from simplecadapi_translators.fusion_translator.__main__ import main
from simplecadapi_translators.fusion_translator.notebook import notebook_manifest, _missing_sections
from simplecadapi_translators.fusion_translator.source_frames import bind_rotations
from simplecadapi_translators.fusion_translator.translator import fusion_script


BOX = '''# /// script
# dependencies = ["simplecadapi==2.3.0.post1"]
# [tool.simplecadapi]
# id = "box"
# ///
import marimo
app = marimo.App()

with app.setup:
    import simplecadapi as scad

@app.cell
def _():
    # ---- feature: base (build) ----
    base = scad.make_box_rsolid(width=48, height=32, depth=12)
    return (base,)

@app.cell
def _(base):
    # ---- feature: product (build) ----
    product = scad.make_part_rpart(part_id="box", body=base)
    return (product,)

if __name__ == '__main__':
    app.run()
'''


class FusionInputTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)
        self.source = self.folder / "box.py"
        self.source.write_text(BOX, encoding="utf-8")

    def generate(self, source, name):
        target = self.folder / name
        with patch.object(sys, "argv", ["fusion", str(source), str(target)]), redirect_stdout(io.StringIO()):
            main()
        header = json.loads((target / f"{name}.manifest").read_bytes())
        self.assertEqual(header["type"], "script")
        script = runpy.run_path(str(target / f"{name}.py"))
        self.assertTrue(callable(script["run"]))
        data = json.loads(zlib.decompress(base64.b64decode(script["PAYLOAD"])))
        self.assertEqual(data, json.loads((target / "fusion-manifest.json").read_bytes()))
        bind_rotations(data)
        return data.get("definitions", [data])[0]

    def test_detached_face_retains_its_source_and_signature(self):
        program = BOX.replace("import simplecadapi as scad", "import simplecadapi as scad\n    from simplecadapi import ql")
        program = program.replace("    product =", """    _face, = ql.faces().where(ql.prop("geom.normal.z", ">", 0.99)).exactly(1).resolve(base)
    _prism = scad.extrude_rsolid(profile=_face, direction=(0, 0, 1), distance=5)
    product =""").replace("body=base", "body=_prism")
        self.source.write_text(program, encoding="utf-8")
        original = scad.ql.ShapeSelector.resolve
        graph = notebook_manifest(self.source)["graph"]
        self.assertIs(scad.ql.ShapeSelector.resolve, original)
        self.assertFalse(_missing_sections(graph))
        nodes = {node["node_id"]: node for node in graph["nodes"]}
        prism, = [n for n in nodes.values() if n["op"] == "make_extrude_rsolid"]
        pick = nodes[prism["inputs"][0]]
        self.assertEqual(pick["op"], "make_select_rface")
        self.assertEqual(nodes[pick["inputs"][0]]["op"], "make_box_rsolid")
        self.assertEqual(pick["params"]["geo_selector"]["geom_type"], "PLANE")

    def test_program_and_package_keep_dimensions(self):
        program = self.generate(self.source, "FromNotebook")
        package = self.folder / "part.scadpkg"
        scad.capture(run_notebook(self.source).definition, package)
        part = self.generate(package, "FromPackage")
        for item in (program, part):
            self.assertTrue(item["result_node_ids"])
            box, = [n["params"] for n in item["graph"]["nodes"] if n["op"] == "make_box_rsolid"]
            self.assertEqual((box["width"], box["height"], box["depth"]), (48, 32, 12))

    def test_multi_part_package_cannot_silently_drop_definitions(self):
        with self.assertRaisesRegex(ValueError, "exactly one"):
            fusion_script(json.dumps({"definitions": [{}, {}]}))

    def test_program_spline_uses_source_interpolation(self):
        from simplecadapi_translators.fusion_translator.translator import FusionTranslator, resolve_interpolations
        points = [[0,0,0], [1,2,4], [2,2,7], [4,0,9], [7,3,10]]
        node = dict(op="make_interpolated_spline_redge", params=dict(points=points))
        graph = {"nodes":[node]}
        package_graph = json.loads(json.dumps(graph))
        resolve_interpolations(package_graph)
        manifest = dict(source_sha256="test", graph=graph)
        with patch("simplecadapi_translators.fusion_translator.notebook.notebook_manifest", return_value=manifest):
            artifact = FusionTranslator().translate_notebook(self.source)
        program = json.loads(artifact.content)["graph"]
        self.assertEqual(program, package_graph)
        spline = program["nodes"][0]["resolved_spline"]
        self.assertEqual(spline["degree"], 3)
        self.assertEqual(spline["control_points"][0], points[0])
        self.assertEqual(spline["control_points"][-1], points[-1])
        self.assertEqual(sum(spline["multiplicities"]), len(spline["control_points"]) + 4)

    def test_keep_source_intact(self):
        source = self.folder / f"{self.folder.name}.py"
        source.write_text(BOX, encoding="utf-8")
        with patch.object(sys, "argv", ["fusion", str(source), str(self.folder)]), redirect_stderr(io.StringIO()):
            with self.assertRaises(SystemExit):
                main()
        self.assertEqual(source.read_text(encoding="utf-8"), BOX)


if __name__ == "__main__":
    unittest.main()
