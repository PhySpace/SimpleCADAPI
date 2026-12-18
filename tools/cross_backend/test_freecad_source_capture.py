"""Check math capture preserves the original numeric operation snapshots."""

import math
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from simplecadapi import var
from simplecadapi._cpp import ExprBase
from simplecadapi_translators.freecad_translator import source_capture


CAST_CELL = """
import simplecadapi as cad

@app.cell
def _():
    WIDTH = cad.var("width", 2.0, unit="mm")
    HEIGHT = cad.var("height", 0.3, unit="cm")
    WIDTH, HEIGHT = (float(parameter) for parameter in (WIDTH, HEIGHT))
    return WIDTH, HEIGHT
"""


class SourceCaptureTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / "model.py"
        self.path.write_text("# source", encoding="utf-8")
        self.original = self.payload(2.0)

    @staticmethod
    def payload(radius):
        return {
            "leaf_ids": ["origin"],
            "graph": {"nodes": [
                {"node_id": "origin", "op": "make_cylinder_rsolid", "inputs": [],
                 "params": {"radius": radius}, "output_count": 1},
            ]},
        }

    def recapture(self, radius):
        original_sqrt = math.sqrt
        variable = var("example_radius", default=2.0, unit="mm")

        def capture(_path):
            self.assertIs(type(math.sqrt(4.0)), float)
            symbolic = math.sqrt(variable**2)
            self.assertIsInstance(symbolic, ExprBase)
            self.assertEqual(float(symbolic), 2.0)
            return self.payload(radius)

        with patch.object(source_capture, "load_notebook_payload", capture):
            result = source_capture.preserve_notebook_math(self.path, self.original)
        self.assertIs(math.sqrt, original_sqrt)
        self.assertEqual(self.path.read_text(encoding="utf-8"), "# source")
        return result

    def test_accepts_unchanged_numeric_snapshot(self):
        payload, note = self.recapture(2.0)
        self.assertIsNot(payload, self.original)
        self.assertEqual(note["status"], "math_retained")

    def test_rejects_changed_numeric_snapshot(self):
        payload, note = self.recapture(2.5)
        self.assertIs(payload, self.original)
        self.assertEqual(note["status"], "operation_snapshots_differ")

    def test_trigonometry_uses_python_radians(self):
        value = var("radius_ratio", default=2.0, unit="mm")

        def capture(_path):
            angle = math.acos(value / (2 * value))
            result = math.cos(angle + 0.2)
            self.assertIsInstance(result, ExprBase)
            self.assertAlmostEqual(float(result), math.cos(math.acos(0.5) + 0.2))
            return self.payload(2.0)

        with patch.object(source_capture, "load_notebook_payload", capture):
            _, note = source_capture.preserve_notebook_math(
                self.path, self.original, include_trigonometry=True,
            )
        self.assertEqual(note["observed_calls"]["acos"], 1)
        self.assertEqual(note["observed_calls"]["cos"], 1)

    def test_retains_one_parameter_and_preserves_peer_float_values(self):
        self.path.write_text(CAST_CELL, encoding="utf-8")

        def capture(_path, *, overrides):
            self.assertEqual(set(overrides), {"WIDTH", "HEIGHT"})
            self.assertIsInstance(overrides["WIDTH"], ExprBase)
            self.assertEqual(overrides["WIDTH"].name, "width")
            self.assertEqual(overrides["HEIGHT"], 3.0)
            self.assertIs(type(overrides["HEIGHT"]), float)
            return self.payload(2.0)

        with patch.object(source_capture, "load_notebook_payload", capture):
            _, note = source_capture.preserve_notebook_math(
                self.path, self.original, include_sqrt=False, parameter_names=("width",),
            )
        self.assertEqual(note["status"], "declared_parameters_retained")
        self.assertEqual(note["retained_parameters"], ["width"])
        self.assertEqual(self.path.read_text(encoding="utf-8"), CAST_CELL)

    def test_does_not_skip_a_cell_with_non_declaration_code(self):
        self.path.write_text(CAST_CELL.replace("    return WIDTH", "    assert WIDTH > 0\n    return WIDTH"),
                             encoding="utf-8")
        with patch.object(source_capture, "load_notebook_payload") as capture:
            payload, note = source_capture.preserve_notebook_math(
                self.path, self.original, include_sqrt=False, parameter_names=("width",),
            )
        capture.assert_not_called()
        self.assertIs(payload, self.original)
        self.assertEqual(note["status"], "no_cast_parameters")


if __name__ == "__main__":
    unittest.main()
