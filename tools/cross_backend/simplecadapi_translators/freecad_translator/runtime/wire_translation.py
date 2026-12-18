"""Recognize exact common translations of line and B-spline profiles."""

from collections import Counter


def _wire_translation_terms(expr_id, nodes):
    node = nodes.get(expr_id, {})
    if not expr_id or node.get('kind') == 'const':
        return Counter()
    op = node.get('op')
    args = node.get('args', ())
    if op in ('add', 'sub') and len(args) == 2:
        first = _wire_translation_terms(args[0], nodes)
        second = _wire_translation_terms(args[1], nodes)
        if op == 'add':
            first.update(second)
        else:
            first.subtract(second)
        return first
    if op == 'neg' and len(args) == 1:
        return Counter({key: -value for key, value in _wire_translation_terms(args[0], nodes).items()})
    return Counter({expr_id: 1})


def _bind_wire_translation(sketch, edge_data):
    """Put an additive motion shared by every point on native Placement.

    Match terms by expression identity, never by coincident numerical values.
    The local constraints use coordinates relative to the moving frame.
    """
    world_frame = {'origin': (0, 0, 0), 'x_axis': (1, 0, 0),
                   'y_axis': (0, 1, 0), 'z_axis': (0, 0, 1)}
    paths = []
    for op, params, expressions, context in edge_data:
        if any(tuple(context.get(key, value)) != value for key, value in world_frame.items()):
            return None
        if op == 'make_line_redge':
            paths.extend((expressions, (key,)) for key in ('start', 'end'))
        elif op == 'make_spline_redge':
            paths.extend((expressions, ('control_points', i)) for i in range(len(params['control_points'])))
        else:
            return None
    if not paths:
        return None

    nodes = {node['expr_id']: node for node in EXPRESSION_GRAPH.get('nodes', ())}
    translations = []
    for index, axis in enumerate('xyz'):
        terms = [_wire_translation_terms((_nested_expr_ref(expr, *path, index) or {}).get('expr_id'), nodes)
                 for expr, path in paths]
        displacement = []
        for term, coefficient in sorted(terms[0].items()):
            if not coefficient or any(other[term] != coefficient for other in terms[1:]):
                continue
            ref = {'expr_id': term}
            expression = _expr_ref_to_freecad_expr(ref)
            baseline = _resolve_expr_ref(ref)
            if expression and baseline is not None:
                displacement.append(_formula_scale(_formula_centered(expression, baseline), coefficient))
        formula = _formula_join_terms(*displacement)
        translations.append(formula)
        if formula is not None:
            baseline = float(getattr(sketch.Placement.Base, axis))
            sketch.setExpression(f'Placement.Base.{axis}', f'({baseline:.17g} + ({formula})) * 1 mm')
    return translations
