"""Guard against moving a shape whose inputs do not share a translation."""

from types import SimpleNamespace
import unittest

from simplecadapi_translators.freecad_translator.placement import common_result_translation


def operation(op, refs, *, inputs=()):
    plane = {"origin": [0, 0, 0]} if op == "make_sketch_rsketch" else None
    return SimpleNamespace(op=op, inputs=inputs, context={}, params={"plane": plane}, param_exprs=refs)


def ref(expr_id):
    return {"expr_id": expr_id}


class CommonPlacementTests(unittest.TestCase):
    def setUp(self):
        self.expressions = [
            {"expr_id": "offset", "kind": "var", "unit": "mm"},
            {"expr_id": "width", "kind": "var", "unit": "mm"},
            {"expr_id": "top", "kind": "expr", "op": "add", "args": ["offset", "width"]},
            {"expr_id": "bottom", "kind": "expr", "op": "sub", "args": ["offset", "width"]},
        ]
        self.sketch = operation(
            "make_sketch_rsketch", {"plane": {"origin": [None, None, ref("top")]}}
        )
        self.cutter = operation(
            "make_cylinder_rsolid", {"bottom_face_center": [None, None, ref("bottom")]}
        )
        self.fillet = operation("make_fillet_rsolid", {}, inputs=("cut", "edge"))
        self.nodes = [self.sketch, self.cutter, self.fillet]

    def test_common_translation_keeps_width_live(self):
        self.assertEqual(
            common_result_translation(self.nodes, self.expressions),
            ({"offset": (0, 0, 1)}, {"offset", "top", "bottom"}),
        )

    def test_fixed_cutter_prevents_overall_translation(self):
        self.cutter.param_exprs = {}
        self.assertEqual(common_result_translation(self.nodes, self.expressions), ({}, set()))

    def test_length_consumer_prevents_overall_translation(self):
        self.cutter.param_exprs["height"] = ref("offset")
        self.assertEqual(common_result_translation(self.nodes, self.expressions), ({}, set()))

    def test_origin_in_a_different_frame_prevents_overall_translation(self):
        self.sketch.context = {"z_axis": (0, 0, -1)}
        self.assertEqual(common_result_translation(self.nodes, self.expressions), ({}, set()))

    def test_nonadditive_origin_prevents_overall_translation(self):
        self.expressions[-1]["op"] = "mul"
        self.assertEqual(common_result_translation(self.nodes, self.expressions), ({}, set()))

    def test_incomplete_expression_graph_keeps_ordinary_translation(self):
        self.sketch.param_exprs = {}
        self.expressions.pop()
        self.assertEqual(common_result_translation(self.nodes, self.expressions), ({}, set()))


if __name__ == "__main__":
    unittest.main()
