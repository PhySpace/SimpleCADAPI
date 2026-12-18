"""Recover an explicit positive length/pitch loop in a planar profile."""

from __future__ import annotations

import ast
import math
from functools import lru_cache


def _count_variables(source, source_line):
    module = ast.parse(source)
    names = {}
    for cell in module.body:
        if not isinstance(cell, ast.FunctionDef):
            continue
        for statement in cell.body:
            if not isinstance(statement, ast.Assign) or len(statement.targets) != 1:
                continue
            target, call = statement.targets[0], statement.value
            if (isinstance(target, ast.Name) and isinstance(call, ast.Call)
                    and isinstance(call.func, ast.Attribute) and call.func.attr == 'var'):
                name = call.args[0] if call.args else next(
                    (kw.value for kw in call.keywords if kw.arg == 'name'), None)
                if isinstance(name, ast.Constant) and isinstance(name.value, str):
                    names.setdefault(target.id, set()).add(name.value)

    cells = [cell for cell in module.body if isinstance(cell, ast.FunctionDef)
             and cell.lineno < source_line <= cell.end_lineno]
    if len(cells) != 1:
        return set()
    counts = set()
    assignments = {}
    statements = cells[0].body
    for index, statement in enumerate(statements):
        if statement.lineno >= source_line:
            break
        if isinstance(statement, ast.Assign) and len(statement.targets) == 1:
            if isinstance(statement.targets[0], ast.Name):
                assignments[statement.targets[0].id] = statement.value
        if not isinstance(statement, ast.For):
            continue
        appends = [item.value for item in statement.body if isinstance(item, ast.Expr)]
        if (statement.orelse or len(appends) != 3
                or not all(isinstance(call, ast.Call) and isinstance(call.func, ast.Attribute)
                           and call.func.attr == 'append' and isinstance(call.func.value, ast.Name)
                           and len(call.args) == 1 and isinstance(call.args[0], ast.Tuple)
                           and len(call.args[0].elts) == 2 and not call.keywords for call in appends)
                or len({call.func.value.id for call in appends}) != 1
                or not all(isinstance(item, (ast.Assign, ast.Expr)) for item in statement.body)):
            continue
        points_name = appends[0].func.value.id
        initial = assignments.get(points_name)
        if not isinstance(initial, ast.List) or len(initial.elts) != 3:
            continue
        if not any(isinstance(node, ast.ListComp) and len(node.generators) == 1
                   and isinstance(positions := _single_arg(node.generators[0].iter, 'enumerate'), ast.Name)
                   and positions.id == points_name
                   for item in statements[index + 1:] if item.lineno < source_line
                   for node in ast.walk(item)):
            continue
        limit = _single_arg(statement.iter, 'range')
        if isinstance(limit, ast.Name):
            limit = assignments.get(limit.id)
        division = _single_arg(limit, 'int')
        if (isinstance(division, ast.BinOp) and isinstance(division.op, ast.Div)
                and isinstance(division.left, ast.Name) and isinstance(division.right, ast.Name)):
            length = names.get(division.left.id, set())
            pitch = names.get(division.right.id, set())
            if len(length) == len(pitch) == 1:
                counts.add((next(iter(length)), next(iter(pitch))))
    return counts


def _single_arg(call, function):
    if (isinstance(call, ast.Call) and isinstance(call.func, ast.Name)
            and call.func.id == function and len(call.args) == 1 and not call.keywords):
        return call.args[0]
    return None


def _linear_x_forms(expressions, length, pitch):
    """Represent coordinates as coefficients of length, pitch and a constant."""
    @lru_cache(maxsize=None)
    def form(expr_id):
        if expr_id == length:
            return (1, 0, 0)
        if expr_id == pitch:
            return (0, 1, 0)
        entry = expressions.get(expr_id, {})
        if entry.get('kind') == 'const':
            return (0, 0, float(entry['value']))
        args = entry.get('args', ())
        if len(args) != 2:
            return None
        left, right = map(form, args)
        if left is None or right is None:
            return None
        op = entry.get('op')
        if op == 'add':
            return tuple(a + b for a, b in zip(left, right))
        if op == 'sub':
            return tuple(a - b for a, b in zip(left, right))
        if op == 'mul':
            if left[:2] == (0, 0):
                return tuple(left[2] * b for b in right)
            if right[:2] == (0, 0):
                return tuple(right[2] * a for a in left)
        return None

    return form


def _expression_id(binding, axis):
    reference = (binding or {}).get(axis)
    return reference.get('expr_id') if isinstance(reference, dict) else None


def recover_linear_profile_pattern(source, payload):
    """Lower only a standalone extrusion of a proven periodic polygon."""
    roots = payload.get('leaf_ids', ())
    nodes = payload['graph']['nodes']
    if len(roots) != 1 or len(nodes) < 3:
        return None
    extrusion = nodes[-1]
    if (extrusion['node_id'] != roots[0] or extrusion['op'] != 'make_extrude_rsolid'
            or extrusion['params'].get('direction') != [0, 0, 1]
            or (extrusion.get('param_exprs') or {}).get('direction')
            or extrusion['params'].get('distance', 0) <= 0):
        return None
    profile = nodes[-2]
    if (extrusion['inputs'] != [profile['node_id']] or profile['op'] != 'make_face_from_sketch_rface'
            or profile['params'].get('inner_profiles')):
        return None
    sketch = profile['params']['sketch']
    plane = sketch['plane']
    if (not isinstance(plane, dict) or plane.get('x_axis') != [1, 0, 0]
            or plane.get('y_axis') != [0, 1, 0] or len(plane.get('origin', ())) != 3):
        return None
    if (nodes[0]['op'] != 'make_sketch_rsketch' or nodes[0].get('param_exprs')
            or any(node['inputs'] != [previous['node_id']] for previous, node in zip(nodes, nodes[1:]))):
        return None
    entities = sketch['entities']
    count, remainder = divmod(len(entities) - 8, 6)
    if count < 2 or remainder:
        return None
    points, lines = entities[:len(entities) // 2], entities[len(entities) // 2:]
    if any(p['kind'] != 'point' or p['construction'] for p in points):
        return None
    pairs = zip(points, points[1:] + points[:1])
    if any(line['kind'] != 'line' or line['construction']
           or (line['start'], line['end']) != (start['id'], end['id'])
           for line, (start, end) in zip(lines, pairs)):
        return None
    # The source constraints only anchor the origin and bottom edge.
    constraints = [(c['kind'], [t['entity_id'] for t in c['targets']]) for c in sketch['constraints']]
    if constraints != [('fix', [points[0]['id']]), ('horizontal', [lines[0]['id']])]:
        return None
    bindings = ((profile.get('param_exprs') or {}).get('sketch') or {}).get('entities', ())
    if len(bindings) < len(points):
        return None
    refs = [tuple(_expression_id(b, axis) for axis in ('x', 'y')) for b in bindings[:len(points)]]
    xys = [(float(p['x']), float(p['y'])) for p in points]
    length, base_height = xys[2]
    top_height = xys[3][1]
    pitch = length - xys[5][0]
    if (xys[:3] != [(0.0, 0.0), (length, 0.0), (length, base_height)]
            or xys[-1] != (0.0, base_height) or any(refs[0])
            or refs[1] != (refs[2][0], None) or refs[-1] != (None, refs[2][1])
            or not 0.0 < base_height < top_height or not pitch > 0.0):
        return None
    count_sources = _count_variables(source, profile.get('source', {}).get('line', 0))
    if not count_sources or math.floor(length / pitch) != count:
        return None
    expressions = {e['expr_id']: e for e in payload['expression_graph']['nodes']}
    length_id = refs[2][0]
    length_name = expressions.get(length_id, {}).get('name')
    pitch_names = {spacing for extent, spacing in count_sources if extent == length_name}
    pitch_ids = [e['expr_id'] for e in expressions.values() if e.get('name') in pitch_names]
    if len(pitch_ids) != 1:
        return None
    pitch_id = pitch_ids[0]
    form = _linear_x_forms(expressions, length_id, pitch_id)
    first, second = length - xys[3][0], length - xys[4][0]
    if not 0.0 < first < second < pitch:
        return None
    for index in range(count):
        for position, (offset, rise) in enumerate(((first, True), (second, True), (pitch, False))):
            row = 3 + 3 * index + position
            x_id, y_id = refs[row]
            signature = (1, -index, -offset) if rise else (1, -index - 1, 0)
            actual = form(x_id)
            if (actual is None or not all(math.isclose(a, b, abs_tol=1e-9) for a, b in zip(actual, signature))
                    or y_id != refs[3 if rise else 2][1]
                    or not math.isclose(xys[row][0], length - index * pitch - offset, abs_tol=1e-9)
                    or not math.isclose(xys[row][1], top_height if rise else base_height, abs_tol=1e-9)):
                return None
    if not (refs[2][1] and refs[3][1]):
        return None
    return {
        'extrusion': extrusion['node_id'], 'profile': profile['node_id'],
        'origin': plane['origin'], 'outline': xys, 'count': count,
        'pitch': pitch, 'pitch_id': pitch_id, 'length_id': length_id,
        'base_id': refs[2][1], 'top_id': refs[3][1], 'peak_offsets': [first, second],
        'depth': extrusion['params']['distance'],
        'depth_id': _expression_id(extrusion.get('param_exprs'), 'distance'),
    }
