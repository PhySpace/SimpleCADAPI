"""Scalar expressions must preserve source angle units in Fusion."""
import math
import unittest

from simplecadapi_translators.fusion_translator.expressions import Expressions


class FusionExpressionTests(unittest.TestCase):
    def build(self, value, unit=None):
        rows = [
            dict(kind="var", name="a", expr_id="a", default=value, unit=unit),
            dict(kind="const", value=2, expr_id="two"),
            dict(kind="expr", op="div", args=["a", "two"], expr_id="angle"),
        ]
        for op in ("sin", "cos", "tan", "atan"):
            rows.append(dict(kind="expr", op=op, args=["tan" if op=="atan" else "angle"], expr_id=op))
        return Expressions({"nodes": rows}, {"a": dict(name="sc_a", unit=unit or "")})

    def test_degree_expressions_retain_parameter(self):
        graph = self.build(270, "deg")
        for op in ("sin", "cos", "tan"):
            expr = graph.render({"expr_id":op}, getattr(math, op)(math.radians(135)), "")
            self.assertIn("sc_a", expr)
            self.assertIn(" * (1 deg)", expr)
        self.assertAlmostEqual(graph.scalar("atan")[1], -45)

    def test_untyped_arguments_use_radians(self):
        graph = self.build(math.pi/2)
        self.assertIn("1 rad", graph.render({"expr_id":"tan"}, 1, ""))
        self.assertAlmostEqual(graph.scalar("atan")[1], math.pi/4)

    def test_wrong_angle_does_not_bind(self):
        with self.assertRaisesRegex(ValueError, "evaluates to"):
            self.build(10, "deg").render({"expr_id":"tan"}, math.tan(5), "")
