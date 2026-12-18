"""Render SimpleCAD scalar expressions for Fusion's dimensional expression parser."""
from __future__ import annotations
from decimal import Decimal
import math

BINARY = {"add": "+", "sub": "-", "mul": "*", "div": "/", "pow": "^"}


def number(value):
    return format(Decimal(str(float(value))), 'f')


def literal(value, unit="mm"):
    return f"{number(value)} {unit}".strip()


class Expressions:
    """Do arithmetic on source-unit scalars. Restore the target unit at the feature."""

    def __init__(self, graph, parameters):
        self.nodes = {row["expr_id"]: row for row in graph.get("nodes", [])}
        self.parameters = parameters
        self.cache = {}

    def scalar(self, key):
        if key in self.cache:
            return self.cache[key]
        row = self.nodes[key]
        if row["kind"] == "var":
            var = self.parameters[key]
            name, unit = var["name"], var["unit"]
            if not name:
                raise ValueError(f"No Fusion parameter for {row['name']}")
            result = (f"({name} / (1 {unit}))" if unit else name, float(row["default"]))
        elif row["kind"] == "const":
            result = (number(row["value"]), float(row["value"]))
        else:
            op = row["op"]
            args = [self.scalar(arg) for arg in row["args"]]
            a, x = args[0]
            if op in BINARY:
                b, y = args[1]
                value = {"add": lambda:x+y, "sub":lambda:x-y, "mul":lambda:x*y,
                         "div":lambda:x/y, "pow":lambda:x**y}[op]()
                result = (f"({a} {BINARY[op]} {b})", value)
            elif op == "neg":
                result = (f"(-({a}))", -x)
            elif op in ("sqrt", "abs"):
                result = (f"{op}({a})", (math.sqrt if op == "sqrt" else abs)(x))
            else:
                raise ValueError(f"Unsupported scalar operation {op}")
        self.cache[key] = result
        return result

    def render(self, ref, value, unit="mm", magnitude=False):
        if not isinstance(ref, dict) or not ref.get("expr_id"):
            return None
        key = ref["expr_id"]
        formula, expected = self.scalar(key)
        if not math.isclose(expected, float(value), rel_tol=1e-7, abs_tol=1e-8):
            raise ValueError(f"Expression {key} evaluates to {expected}, expected {value}")
        direct = self.parameters.get(key)
        if direct and direct["unit"] == unit:
            expression = direct["name"]
        else:
            expression = f"({formula} * (1 {unit}))" if unit else formula
        if magnitude and expected < 0:
            return f"-({expression})"
        return expression
