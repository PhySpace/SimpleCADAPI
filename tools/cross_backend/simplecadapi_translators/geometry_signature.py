"""GSM from CADIR_CADJ, embedded verbatim in both target runtimes.

Backend adapters provide topology candidates and signatures in mm, mm², mm³.
The solver is independent of native objects, enumeration order, and indices.
"""

import math
from typing import NamedTuple


class GSMParameters(NamedTuple):
    exact: float = 0.01
    approximate: float = 1.5
    separation: float = 0.1
    relative_separation: float = 0.15
    group_error: float = 5e-4
    connection_error: float = 1e-5
    weights: tuple = (10.0, 10.0, 10.0, 1.0, 1.0)


GSM_DEFAULTS = GSMParameters()


class GSMMatchError(RuntimeError):
    pass


def _gsm_point(value):
    if not isinstance(value, (list, tuple)) or len(value) != 3:
        return None
    coordinates = tuple(float(coordinate) for coordinate in value)
    return coordinates if all(map(math.isfinite, coordinates)) else None


def _gsm_box(signature):
    box = signature.get('bbox')
    if not isinstance(box, dict):
        return None
    minimum, maximum = (_gsm_point(box.get(key)) for key in ('min', 'max'))
    if minimum is None or maximum is None or any(a > b for a, b in zip(minimum, maximum)):
        return None
    return minimum, maximum


def _gsm_scale(signature):
    box = _gsm_box(signature)
    return max(1.0, math.dist(*box)) if box else 1.0


def _gsm_type(value):
    name = str(value or '').upper().replace('_TYPE', '').replace('_', '')
    for aliases, canonical in (
        (('B-SPLINE', 'BSPLINE', 'BCURVE', 'BSURF', 'NURBS', 'INTERSECTION'), 'BSPLINE'),
        (('BEZIER',), 'BEZIER'),
        (('ELLIPSE', 'ELLIPTICALARC'), 'ELLIPSE'),
        (('CYLINDER',), 'CYLINDER'), (('CIRCLE',), 'CIRCLE'),
        (('PLANE',), 'PLANE'), (('LINE',), 'LINE'), (('CONE',), 'CONE'),
        (('SPHERE',), 'SPHERE'), (('TORUS',), 'TORUS'),
    ):
        if any(alias in name for alias in aliases):
            return canonical
    return name


def _gsm_kind(signature):
    return str(signature.get('kind') or signature.get('target_kind') or '').lower()


def _gsm_endpoints(signature):
    start, end = (_gsm_point(signature.get(key)) for key in ('start', 'end'))
    return (start, end) if start is not None and end is not None else None


def _gsm_center(signature):
    return _gsm_point(signature.get('center') or signature.get('coordinates'))


def _gsm_geom(signature):
    geom = _gsm_type(signature.get('geom_type') or signature.get('surface_type'))
    if _gsm_kind(signature) == 'edge' and geom in ('BSPLINE', 'BEZIER'):
        endpoints, length = _gsm_endpoints(signature), signature.get('length')
        if endpoints and length is not None:
            chord = math.dist(*endpoints)
            scale = max(1.0, chord, length)
            if chord > 1e-10 * scale and abs(chord - length) <= 1e-7 * scale:
                return 'LINE'
    return geom


def _gsm_compatible(candidate, source):
    actual_kind, expected_kind = _gsm_kind(candidate), _gsm_kind(source)
    if actual_kind and expected_kind and actual_kind != expected_kind:
        return False
    expected_geom = _gsm_geom(source)
    return not expected_geom or _gsm_geom(candidate) == expected_geom


def _gsm_unit(vector):
    if vector is None:
        return None
    length = math.hypot(*vector)
    return tuple(value / length for value in vector) if length > 1e-12 else None


def _gsm_endpoint_distance(first, second):
    return min(sum(math.dist(a, b) for a, b in zip(first, orientation))
               for orientation in (second, second[::-1]))


def _gsm_score(candidate, source, parameters=GSM_DEFAULTS):
    if not _gsm_compatible(candidate, source):
        return math.inf
    weight_box, weight_center, weight_measure, weight_endpoint, weight_normal = parameters.weights
    scale = _gsm_scale(source)
    kind = _gsm_kind(source)
    measure = {'edge': 'length', 'wire': 'length', 'face': 'area',
               'shell': 'area', 'solid': 'volume'}.get(kind)
    source_box, candidate_box = _gsm_box(source), _gsm_box(candidate)
    source_center, candidate_center = _gsm_center(source), _gsm_center(candidate)
    expected, actual = source.get(measure), candidate.get(measure)
    errors = []
    if source_box and candidate_box:
        errors.append(weight_box * sum(math.dist(a, b) for a, b in zip(source_box, candidate_box)) / scale)
    if source_center and candidate_center:
        errors.append(weight_center * math.dist(source_center, candidate_center) / scale)
    if expected is not None and actual is not None:
        errors.append(weight_measure * abs(actual - expected) / max(1.0, abs(expected)))
    if kind == 'edge':
        source_endpoints, candidate_endpoints = _gsm_endpoints(source), _gsm_endpoints(candidate)
        if source_endpoints and candidate_endpoints:
            errors.append(weight_endpoint * _gsm_endpoint_distance(source_endpoints, candidate_endpoints)
                          / max(1.0, expected or 0.0, actual or 0.0))
    if kind == 'face' and _gsm_geom(source) == 'PLANE' and _gsm_geom(candidate) == 'PLANE':
        normal = _gsm_unit(_gsm_point(source.get('normal')))
        actual_normal = _gsm_unit(_gsm_point(candidate.get('normal')))
        if normal and actual_normal:
            errors.append(weight_normal * min(math.dist(normal, actual_normal),
                                                math.dist(normal, tuple(-v for v in actual_normal))))
    return sum(errors) if errors and all(map(math.isfinite, errors)) else math.inf


def _gsm_select(signatures, source, context=None, parameters=GSM_DEFAULTS):
    ranked = sorted(((score, candidate) for candidate, signature in signatures
                     if math.isfinite(score := _gsm_score(signature, source, parameters))),
                    key=lambda item: item[0])
    if not ranked:
        raise GSMMatchError(f'GSM: no compatible candidates; context={context!r}')
    first_score, first = ranked[0]
    second_score = ranked[1][0] if len(ranked) > 1 else math.inf
    if first_score <= parameters.exact < second_score:
        return first
    separation = parameters.separation + parameters.relative_separation * first_score
    if first_score <= parameters.approximate and second_score - first_score >= separation:
        return first
    raise GSMMatchError(f'GSM: no unique match; context={context!r}, '
                        f'best={first_score:.6g}, second={second_score:.6g}')


def _gsm_connection_tolerance(signature, parameters):
    return max(1e-7, _gsm_scale(signature) * parameters.connection_error)


def _gsm_chain_matches(chain, whole, endpoints, tolerance, parameters):
    length = sum(signature['length'] for signature in chain)
    center = tuple(sum(_gsm_center(edge)[axis] * edge['length'] for edge in chain) / length
                   for axis in range(3))
    boxes = [_gsm_box(edge) for edge in chain]
    minimum = tuple(min(box[0][axis] for box in boxes) for axis in range(3))
    maximum = tuple(max(box[1][axis] for box in boxes) for axis in range(3))
    expected_min, expected_max = _gsm_box(whole)
    scale = _gsm_scale(whole)
    return (abs(length - whole['length']) / max(1.0, whole['length']) <= parameters.group_error
            and math.dist(center, _gsm_center(whole)) / scale <= parameters.group_error
            and (math.dist(minimum, expected_min) + math.dist(maximum, expected_max)) / scale
            <= parameters.group_error and _gsm_chain_endpoints_match(endpoints, whole, tolerance))


def _gsm_chain_endpoints_match(endpoints, whole, tolerance):
    expected = _gsm_endpoints(whole)
    if math.dist(*expected) <= tolerance:
        # A closed edge has a kernel-local seam. Compare closure, regardless of seam location.
        return math.dist(*endpoints) <= tolerance
    return _gsm_endpoint_distance(endpoints, expected) <= 2 * tolerance


def _gsm_group_edges(whole, signatures, parameters, *, preserve_spline_type=False):
    """Enumerate connected chains of compatible fragments for one complete edge."""
    expected_endpoints, expected_box = _gsm_endpoints(whole), _gsm_box(whole)
    expected_length = whole.get('length', 0.0)
    if (_gsm_kind(whole) != 'edge' or not _gsm_geom(whole) or not expected_endpoints
            or not expected_box or not _gsm_center(whole) or expected_length <= 0):
        return
    tolerance = _gsm_connection_tolerance(whole, parameters)
    limit = expected_length + parameters.group_error * max(1.0, expected_length)
    bbox_slack = parameters.group_error * _gsm_scale(whole)
    closed = math.dist(*expected_endpoints) <= tolerance
    edges = {}
    for index, edge in signatures:
        endpoints, box = _gsm_endpoints(edge), _gsm_box(edge)
        length = edge.get('length', 0.0)
        spline_part = (preserve_spline_type and _gsm_geom(whole) == "BSPLINE"
                       and _gsm_kind(edge) == "edge" and _gsm_type(edge.get("geom_type")) == "BSPLINE")
        if (not (spline_part or _gsm_compatible(edge, whole)) or not endpoints or not box
                or not _gsm_center(edge) or not 0 < length < expected_length):
            continue
        if any(low < expected_low - bbox_slack or high > expected_high + bbox_slack
               for low, high, expected_low, expected_high in zip(*box, *expected_box)):
            continue
        edges[index] = (edge, endpoints)
    # Traverse oriented edges. Store the unordered edge IDs only after checking a full chain.
    stack = [(frozenset({index}), start, end, edge['length'])
             for index, (edge, endpoints) in edges.items()
             for start, end in (endpoints, endpoints[::-1])
             if closed or math.dist(start, expected_endpoints[0]) <= tolerance]
    visited = set()
    emitted = set()
    while stack:
        path, start, end, length = stack.pop()
        state = (path, start, end)
        if state in visited:
            continue
        visited.add(state)
        if len(path) > 1 and _gsm_chain_endpoints_match((start, end), whole, tolerance):
            if path not in emitted and _gsm_chain_matches([edges[i][0] for i in sorted(path)],
                                                          whole, (start, end), tolerance, parameters):
                emitted.add(path)
                yield path
            continue
        for index, (edge, endpoints) in edges.items():
            total = length + edge['length']
            if index in path or total > limit:
                continue
            for entry, exit_point in (endpoints, endpoints[::-1]):
                if math.dist(end, entry) <= tolerance:
                    stack.append((path | {index}, start, exit_point, total))


def _gsm_split(signatures, source, context=None, parameters=GSM_DEFAULTS, *, preserve_spline_type=False):
    groups = _gsm_group_edges(source, ((i, sig) for i, (_, sig) in enumerate(signatures)), parameters,
                              preserve_spline_type=preserve_spline_type)
    match = next(groups, None)
    if next(groups, None) is not None:
        raise GSMMatchError(f'GSM: ambiguous split edge; context={context!r}')
    return [signatures[index][0] for index in sorted(match)] if match else None


def _gsm_merge(signatures, sources, failed, *, reserved=(), context=None, parameters=GSM_DEFAULTS):
    """Resolve several source fragments into whole targets with a unique assignment."""
    if not failed:
        return []
    reserved = set(reserved)
    options = {index: [] for index in failed}
    for target_index, (_, signature) in enumerate(signatures):
        if target_index in reserved:
            continue
        for group in _gsm_group_edges(signature, enumerate(sources), parameters):
            if not group <= failed:
                continue
            for index in group:
                options[index].append((group, target_index))

    solutions = []
    pending = [(set(failed), set(), [])]
    while pending:
        remaining, used, matches = pending.pop()
        if not remaining:
            solutions.append(matches)
            if len(solutions) > 1:
                raise GSMMatchError(f'GSM: ambiguous merged edges; context={context!r}')
            continue
        first = min(remaining, key=lambda index: (len(options[index]), index))
        for group, target_index in options[first]:
            if group <= remaining and target_index not in used:
                pending.append((remaining - group, used | {target_index},
                                matches + [(tuple(sorted(group)), target_index)]))
    return solutions[0] if solutions else []
