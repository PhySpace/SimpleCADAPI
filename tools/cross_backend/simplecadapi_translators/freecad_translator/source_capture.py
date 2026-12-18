"""Preserve supported Python math expressions while capturing a part notebook."""

from __future__ import annotations

import ast
import math
from contextlib import ExitStack
from pathlib import Path
from threading import Lock, get_ident
from unittest.mock import patch

from simplecadapi import acos, cos, expression_uses_units, sin, sqrt, var
from simplecadapi._cpp import ExprBase


_CAPTURE_LOCK = Lock()


def load_notebook_payload(path, *, overrides=None):
    from simplecadapi.artifacts.part_definition import validated_part_feature_graph
    from simplecadapi.runtime import run_notebook

    run = run_notebook(path, overrides=overrides, cache=False)
    artifact = validated_part_feature_graph(run.definition)
    payload = artifact.to_dict()
    payload["leaf_ids"] = list(artifact.result_node_ids)
    return payload


def _same_snapshot(before, after):
    if type(before) in (int, float) and type(after) in (int, float):
        return math.isclose(before, after, rel_tol=1e-10, abs_tol=1e-9)
    if type(before) is not type(after):
        return False
    if isinstance(before, dict):
        return before.keys() == after.keys() and all(
            _same_snapshot(value, after[key]) for key, value in before.items()
        )
    if isinstance(before, (list, tuple)):
        return len(before) == len(after) and all(map(_same_snapshot, before, after))
    return before == after


def _same_operation_snapshots(before, after):
    if before["leaf_ids"] != after["leaf_ids"]:
        return False
    original = before["graph"]["nodes"]
    captured = after["graph"]["nodes"]
    return len(original) == len(captured) and all(
        _same_snapshot(left.get(key), right.get(key))
        for left, right in zip(original, captured)
        for key in ("node_id", "op", "inputs", "output_count", "params", "context")
    )


def _tuple_names(node):
    if isinstance(node, ast.Tuple) and all(isinstance(item, ast.Name) for item in node.elts):
        return tuple(item.id for item in node.elts)
    return ()


def _float_cast_names(statement):
    if not isinstance(statement, ast.Assign) or len(statement.targets) != 1:
        return ()
    targets = _tuple_names(statement.targets[0])
    value = statement.value
    if (not targets or len(set(targets)) != len(targets)
            or not isinstance(value, ast.GeneratorExp) or len(value.generators) != 1):
        return ()
    loop = value.generators[0]
    call = value.elt
    if (loop.ifs or loop.is_async or not isinstance(loop.target, ast.Name)
            or _tuple_names(loop.iter) != targets or not isinstance(call, ast.Call)
            or not isinstance(call.func, ast.Name) or call.func.id != "float"
            or call.keywords or len(call.args) != 1 or not isinstance(call.args[0], ast.Name)
            or call.args[0].id != loop.target.id):
        return ()
    return targets


def _parameter_cell(cell, module_aliases):
    """Read a cell that declares parameters, casts a tuple and returns its exports."""
    if len(cell.body) < 3 or not isinstance(cell.body[-1], ast.Return):
        return {}, ()
    if not any(isinstance(decorator, ast.Attribute) and decorator.attr == "cell"
               for decorator in cell.decorator_list):
        return {}, ()
    exported = _tuple_names(cell.body[-1].value)
    cast = _float_cast_names(cell.body[-2])
    if not cast or not set(cast).issubset(exported):
        return {}, ()
    declarations = {}
    for statement in cell.body[:-2]:
        if not isinstance(statement, ast.Assign) or len(statement.targets) != 1:
            return {}, ()
        target, call = statement.targets[0], statement.value
        if not isinstance(target, ast.Name) or not isinstance(call, ast.Call):
            return {}, ()
        func = call.func
        if (not isinstance(func, ast.Attribute) or func.attr != "var"
                or not isinstance(func.value, ast.Name) or func.value.id not in module_aliases
                or target.id in declarations or any(kw.arg is None for kw in call.keywords)):
            return {}, ()
        try:
            args = [ast.literal_eval(arg) for arg in call.args]
            kwargs = {kw.arg: ast.literal_eval(kw.value) for kw in call.keywords}
            declarations[target.id] = var(*args, **kwargs)
        except (TypeError, ValueError, SyntaxError):
            return {}, ()
    if len(exported) != len(declarations) or set(exported) != declarations.keys():
        return {}, ()
    return declarations, cast


def _retained_parameter_overrides(source, names):
    if not names:
        return {}, []
    module = ast.parse(source)
    aliases = {item.asname or item.name for node in ast.walk(module) if isinstance(node, ast.Import)
               for item in node.names if item.name == "simplecadapi"}
    overrides = {}
    retained = []
    for node in module.body:
        if not isinstance(node, ast.FunctionDef):
            continue
        variables, cast = _parameter_cell(node, aliases)
        selected = {name for name in cast if variables[name].name in names}
        if selected:
            overrides.update({
                name: float(value) if name in cast and name not in selected else value
                for name, value in variables.items()
            })
            retained.extend(variables[name].name for name in selected)
    return overrides, sorted(retained)


def preserve_notebook_math(path, original_payload, *, include_sqrt=True, include_trigonometry=False,
                           parameter_names=(), snapshot_check=_same_operation_snapshots):
    """Recapture source arithmetic when the evaluated operation snapshots agree."""
    path = Path(path)
    original_bytes = path.read_bytes()
    overrides, retained = _retained_parameter_overrides(original_bytes, set(parameter_names))
    capture_thread = get_ident()
    operations = {"sqrt": sqrt} if include_sqrt else {}
    if include_trigonometry:
        operations.update(acos=acos, cos=cos, sin=sin)
    if not overrides and not operations:
        return original_payload, {"status": "no_cast_parameters"}
    captured_calls = dict.fromkeys(operations, 0)

    def wrap(name, builtin, symbolic):
        def capture(value):
            numeric = builtin(value)
            if get_ident() != capture_thread or not isinstance(value, ExprBase):
                return numeric
            try:
                argument = value
                if name in ("sin", "cos") and expression_uses_units(value):
                    argument = value * (180 / math.pi)
                expression = symbolic(argument)
                if name == "acos" and expression_uses_units(expression):
                    expression = expression * (math.pi / 180)
                agrees = math.isclose(float(expression), numeric, rel_tol=1e-12, abs_tol=1e-12)
            except (ArithmeticError, TypeError, ValueError):
                return numeric
            if not agrees:
                return numeric
            captured_calls[name] += 1
            return expression
        return capture

    with _CAPTURE_LOCK:
        try:
            with ExitStack() as captures:
                for name, symbolic in operations.items():
                    captures.enter_context(patch.object(math, name, wrap(name, getattr(math, name), symbolic)))
                candidate = load_notebook_payload(path, overrides=overrides) if overrides else load_notebook_payload(path)
        except Exception as error:
            return original_payload, {
                "status": "recapture_failed", "error": f"{type(error).__name__}: {error}",
            }

    if path.read_bytes() != original_bytes:
        raise RuntimeError("Notebook source changed during FreeCAD capture")
    if not retained and not any(captured_calls.values()):
        return original_payload, {"status": "no_symbolic_math"}
    if not snapshot_check(original_payload, candidate):
        return original_payload, {"status": "operation_snapshots_differ", "observed_calls": captured_calls}
    status = "math_retained" if any(captured_calls.values()) else "declared_parameters_retained"
    return candidate, {"status": status, "observed_calls": captured_calls, "retained_parameters": retained}
