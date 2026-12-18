def _make_metadata_note(name, title, payload):
    obj = doc.addObject("App::FeaturePython", name)
    _ensure_string_property(obj, "Title")
    _ensure_string_property(obj, "Payload")
    obj.Title = title
    obj.Payload = json.dumps(payload, ensure_ascii=True, sort_keys=True)
    _set_visibility(obj, False)
    _set_tree_visibility(obj, False)
    return obj


def _register_ir_node(
    name,
    *,
    node_id,
    op,
    params,
    inputs,
    tags,
    context,
    output_count,
    param_exprs=None,
    semantic_delta=None,
    topo_delta=None,
):
    return _register_graph_metadata_only(
        node_id=node_id,
        op=op,
        params=params,
        inputs=inputs,
        tags=tags,
        context=context,
        output_count=output_count,
        param_exprs=param_exprs,
        semantic_delta=semantic_delta,
        topo_delta=topo_delta,
    )


def _placement_from_frame(origin, x_axis, y_axis, z_axis):
    m = App.Matrix()
    m.A11, m.A21, m.A31 = x_axis.x, x_axis.y, x_axis.z
    m.A12, m.A22, m.A32 = y_axis.x, y_axis.y, y_axis.z
    m.A13, m.A23, m.A33 = z_axis.x, z_axis.y, z_axis.z
    return App.Placement(origin, App.Rotation(m))


def _sketch_plane_frame(plane):
    if isinstance(plane, str):
        token = plane.upper()
        if token == "XY":
            origin = App.Vector(0.0, 0.0, 0.0)
            x_axis = App.Vector(1.0, 0.0, 0.0)
            y_axis = App.Vector(0.0, 1.0, 0.0)
            z_axis = App.Vector(0.0, 0.0, 1.0)
            return origin, x_axis, y_axis, z_axis
        if token == "XZ":
            origin = App.Vector(0.0, 0.0, 0.0)
            x_axis = App.Vector(1.0, 0.0, 0.0)
            y_axis = App.Vector(0.0, 0.0, 1.0)
            z_axis = App.Vector(0.0, -1.0, 0.0)
            return origin, x_axis, y_axis, z_axis
        if token == "YZ":
            origin = App.Vector(0.0, 0.0, 0.0)
            x_axis = App.Vector(0.0, 1.0, 0.0)
            y_axis = App.Vector(0.0, 0.0, 1.0)
            z_axis = App.Vector(1.0, 0.0, 0.0)
            return origin, x_axis, y_axis, z_axis
    if isinstance(plane, dict):
        origin = _vec(plane.get("origin", (0.0, 0.0, 0.0)))
        x_axis = _normalized_vec(plane.get("x_axis", (1.0, 0.0, 0.0)))
        y_axis = _normalized_vec(plane.get("y_axis", (0.0, 1.0, 0.0)))
        z_axis = x_axis.cross(y_axis)
        z_len = float(getattr(z_axis, "Length", 0.0))
        if z_len == 0.0:
            raise RuntimeError("Sketch plane x_axis and y_axis must not be parallel")
        z_axis = App.Vector(z_axis.x / z_len, z_axis.y / z_len, z_axis.z / z_len)
        y_axis = z_axis.cross(x_axis)
        y_len = float(getattr(y_axis, "Length", 0.0))
        y_axis = App.Vector(y_axis.x / y_len, y_axis.y / y_len, y_axis.z / y_len)
        return origin, x_axis, y_axis, z_axis
    raise RuntimeError(f"Unsupported sketch plane payload: {plane!r}")


def _bind_sketch_plane(sketch, node_id, recorded):
    if recorded is None:
        return
    plane, expressions, context = recorded
    basis = ((1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0))
    frame_origin = (0.0, 0.0, 0.0)
    if not plane.get('workplane'):
        context = context or {}
        basis = tuple(context.get(f'{axis}_axis', unit) for axis, unit in zip('xyz', basis))
        frame_origin = context.get('origin', frame_origin)
    if any(_contains_expr_refs(expressions.get(key)) for key in ('x_axis', 'y_axis')):
        _bind_sketch_plane_rotation(sketch, node_id, plane, expressions, basis)
    if not _contains_expr_refs(expressions.get('origin')):
        return
    for index, axis in enumerate('xyz'):
        weights = [direction[index] for direction in basis]
        if not any(abs(weight) > 1e-12 and _nested_expr_ref(expressions, 'origin', component)
                   for component, weight in enumerate(weights)):
            continue
        initial = frame_origin[index] + sum(value * weight for value, weight in zip(plane['origin'], weights))
        if not math.isclose(initial, getattr(sketch.Placement.Base, axis), rel_tol=1e-9, abs_tol=1e-8):
            GRAPH_LIMITATIONS[node_id] = {'op': 'sketch_plane', 'reason': 'Recorded origin does not match the promoted plane'}
            return
    for index, axis in enumerate('xyz'):
        terms = [repr(float(frame_origin[index]))]
        for component, direction in enumerate(basis):
            value = _formula_nested_value(plane, expressions, 'origin', component)
            terms.append(_formula_scale(value, direction[index]))
        formula = _formula_join_terms(*terms)
        if '<<' in formula:
            sketch.setExpression(f'Placement.Base.{axis}', f'({formula}) * 1 mm')


def _bind_sketch_plane_rotation(sketch, node_id, plane, expressions, basis):
    def axis_components(key, default):
        values = plane.get(key, default)
        local = [_formula_nested_value(plane, expressions, key, index) or repr(float(values[index]))
                 for index in range(3)]
        return tuple(
            _formula_join_terms(*[_formula_scale(value, direction[index])
                                  for value, direction in zip(local, basis)]) or '0'
            for index in range(3)
        )

    x = axis_components('x_axis', (1, 0, 0))
    y = axis_components('y_axis', (0, 1, 0))
    z = tuple(f'{_formula_mul(x[i], y[j])} - {_formula_mul(x[j], y[i])}'
              for i, j in ((1, 2), (2, 0), (0, 1)))
    vectors = [f'vector({"; ".join(values)})' for values in (x, y, z)]
    formula = f'rotation({"; ".join(vectors)})'
    try:
        evaluated = sketch.evalExpression(formula)
        reference = sketch.Placement.Rotation
        for direction in (App.Vector(1, 0, 0), App.Vector(0, 0, 1)):
            if (evaluated.multVec(direction) - reference.multVec(direction)).Length > 1e-8:
                raise ValueError('Recorded orientation does not match the promoted plane')
        sketch.setExpression('Placement.Rotation', formula)
    except (AttributeError, RuntimeError, TypeError, ValueError) as error:
        GRAPH_LIMITATIONS[node_id] = {'op': 'sketch_plane', 'reason': str(error)}


def _sketch_entity_maps(sketch_payload):
    entities = (
        list(sketch_payload.get("entities") or [])
        if isinstance(sketch_payload, dict)
        else []
    )
    return entities, {
        str(entity.get("id")): entity
        for entity in entities
        if isinstance(entity, dict) and entity.get("id") is not None
    }


def _mirror_point_id_pairs(a_entity, b_entity, by_id):
    """Endpoint pairing for entity mirrors, matching the solver's rule."""
    kind = str(a_entity.get("kind"))
    if kind == "circle":
        return [(str(a_entity.get("center")), str(b_entity.get("center")))]
    a_points = [str(a_entity.get("start")), str(a_entity.get("end"))]
    b_points = [str(b_entity.get("start")), str(b_entity.get("end"))]

    def _initial(point_id):
        entity = by_id.get(point_id)
        if isinstance(entity, dict) and entity.get("kind") == "point":
            return (float(entity.get("x", 0.0)), float(entity.get("y", 0.0)))
        return None

    a_initial = [_initial(point) for point in a_points]
    b_initial = [_initial(point) for point in b_points]
    if all(a_initial) and all(b_initial):
        direct = sum(
            (a[0] - b[0]) ** 2 + (a[1] - b[1]) ** 2
            for a, b in zip(a_initial, b_initial)
        )
        flipped = sum(
            (a[0] - b[0]) ** 2 + (a[1] - b[1]) ** 2
            for a, b in zip(a_initial, reversed(b_initial))
        )
        if flipped < direct:
            b_points.reverse()
    pairs = list(zip(a_points, b_points))
    if kind == "arc":
        pairs.append((str(a_entity.get("center")), str(b_entity.get("center"))))
    return pairs


def _sketch_solved_point(point_id, sketch_payload, solve_snapshot):
    solved = (
        (solve_snapshot or {}).get("solved_points", {})
        if isinstance(solve_snapshot, dict)
        else {}
    )
    if point_id in solved:
        point = solved[point_id]
        return (float(point[0]), float(point[1]))
    _entities, by_id = _sketch_entity_maps(sketch_payload)
    entity = by_id.get(str(point_id))
    if isinstance(entity, dict) and entity.get("kind") == "point":
        return (float(entity.get("x", 0.0)), float(entity.get("y", 0.0)))
    raise RuntimeError(f"Missing solved sketch point {point_id!r}")


def _sketch_solved_radius(entity_id, entity, solve_snapshot):
    key = f"circle:{entity_id}:radius"
    scalars = (
        (solve_snapshot or {}).get("solved_scalars", {})
        if isinstance(solve_snapshot, dict)
        else {}
    )
    if key in scalars:
        return float(scalars[key])
    return float(entity.get("radius", 0.0))


def _sketch_profile_entity_ids(params, sketch_payload):
    promotion_map = params.get("promotion_map") if isinstance(params, dict) else None
    if isinstance(promotion_map, dict):
        loops = promotion_map.get("loops") or []
        loop_ids = [
            str(edge.get("entity_id"))
            for loop in loops
            if isinstance(loop, dict)
            for edge in (loop.get("edges") or [])
            if isinstance(edge, dict) and edge.get("entity_id") is not None
        ]
        if loop_ids:
            return loop_ids
        edges = promotion_map.get("edges") or []
        ids = [
            str(edge.get("entity_id"))
            for edge in edges
            if isinstance(edge, dict) and edge.get("entity_id") is not None
        ]
        if ids:
            return ids
    entities, _by_id = _sketch_entity_maps(sketch_payload)
    return [
        str(entity.get("id"))
        for entity in entities
        if entity.get("kind") in {"line", "circle", "arc", "bspline"}
        and not bool(entity.get("construction", False))
    ]


def _sketch_world_point(
    point_id, sketch_payload, solve_snapshot, origin, x_axis, y_axis
):
    x, y = _sketch_solved_point(point_id, sketch_payload, solve_snapshot)
    return App.Vector(
        origin.x + x * x_axis.x + y * y_axis.x,
        origin.y + x * x_axis.y + y * y_axis.y,
        origin.z + x * x_axis.z + y * y_axis.z,
    )


def _sketch_xy_to_world(x, y, origin, x_axis, y_axis):
    # Convert raw 2-D sketch coordinates to a 3-D world App.Vector.
    return App.Vector(
        origin.x + x * x_axis.x + y * y_axis.x,
        origin.y + x * x_axis.y + y * y_axis.y,
        origin.z + x * x_axis.z + y * y_axis.z,
    )


def _sketch_control_point_xy(control, sketch_payload, solve_snapshot):
    if isinstance(control, dict):
        point_id = control.get("point_id", control.get("point"))
        if point_id is None:
            raise RuntimeError(
                "Sketch B-spline control-point mapping requires point_id"
            )
        return _sketch_solved_point(str(point_id), sketch_payload, solve_snapshot)
    return float(control[0]), float(control[1])


def _sketch_local_point(point_id, sketch_payload, solve_snapshot):
    x, y = _sketch_solved_point(point_id, sketch_payload, solve_snapshot)
    return App.Vector(x, y, 0.0)


def _sketch_wire_shape_from_promotion(params):
    sketch_payload = params.get("sketch") or {}
    solve_snapshot = params.get("solve_snapshot") or {}
    origin, x_axis, y_axis, z_axis = _sketch_plane_frame(
        sketch_payload.get("plane", "XY")
    )
    _entities, by_id = _sketch_entity_maps(sketch_payload)
    edge_shapes = []
    for entity_id in _sketch_profile_entity_ids(params, sketch_payload):
        entity = by_id.get(str(entity_id))
        if not isinstance(entity, dict):
            continue
        kind = str(entity.get("kind"))
        if kind == "line":
            start = _sketch_world_point(
                str(entity.get("start")),
                sketch_payload,
                solve_snapshot,
                origin,
                x_axis,
                y_axis,
            )
            end = _sketch_world_point(
                str(entity.get("end")),
                sketch_payload,
                solve_snapshot,
                origin,
                x_axis,
                y_axis,
            )
            edge_shapes.append(Part.LineSegment(start, end).toShape())
        elif kind == "circle":
            center = _sketch_world_point(
                str(entity.get("center")),
                sketch_payload,
                solve_snapshot,
                origin,
                x_axis,
                y_axis,
            )
            edge_shapes.append(
                Part.Circle(
                    center,
                    z_axis,
                    _sketch_solved_radius(str(entity_id), entity, solve_snapshot),
                ).toShape()
            )
        elif kind == "arc":
            start = _sketch_world_point(
                str(entity.get("start")),
                sketch_payload,
                solve_snapshot,
                origin,
                x_axis,
                y_axis,
            )
            end = _sketch_world_point(
                str(entity.get("end")),
                sketch_payload,
                solve_snapshot,
                origin,
                x_axis,
                y_axis,
            )
            import math as _math

            start_xy = _sketch_solved_point(
                str(entity.get("start")), sketch_payload, solve_snapshot
            )
            end_xy = _sketch_solved_point(
                str(entity.get("end")), sketch_payload, solve_snapshot
            )
            center_xy = _sketch_solved_point(
                str(entity.get("center")), sketch_payload, solve_snapshot
            )
            radius = _math.hypot(start_xy[0] - center_xy[0], start_xy[1] - center_xy[1])
            start_angle = _math.atan2(
                start_xy[1] - center_xy[1], start_xy[0] - center_xy[0]
            )
            end_angle = _math.atan2(end_xy[1] - center_xy[1], end_xy[0] - center_xy[0])
            sweep = (end_angle - start_angle) % (2.0 * _math.pi)
            middle_angle = start_angle + 0.5 * sweep
            middle = _sketch_xy_to_world(
                center_xy[0] + radius * _math.cos(middle_angle),
                center_xy[1] + radius * _math.sin(middle_angle),
                origin,
                x_axis,
                y_axis,
            )
            edge_shapes.append(Part.Arc(start, middle, end).toShape())
        elif kind == "ellipse":
            center = _sketch_world_point(
                str(entity.get("center")),
                sketch_payload,
                solve_snapshot,
                origin,
                x_axis,
                y_axis,
            )
            major = _sketch_world_point(
                str(entity.get("major")),
                sketch_payload,
                solve_snapshot,
                origin,
                x_axis,
                y_axis,
            )
            minor = _sketch_world_point(
                str(entity.get("minor")),
                sketch_payload,
                solve_snapshot,
                origin,
                x_axis,
                y_axis,
            )
            edge_shapes.append(Part.Ellipse(major, minor, center).toShape())
        elif kind == "bspline":
            cps_data = entity.get("control_points", [])
            degree = int(entity.get("degree", 3))
            knots = entity.get("knots")
            mults = entity.get("multiplicities")
            weights = entity.get("weights")
            periodic = bool(entity.get("periodic", False))
            cps = [
                _sketch_xy_to_world(
                    *_sketch_control_point_xy(p, sketch_payload, solve_snapshot),
                    origin,
                    x_axis,
                    y_axis,
                )
                for p in cps_data
            ]
            curve = Part.BSplineCurve()
            if weights:
                curve.buildFromPolesMultsKnots(
                    cps, mults, knots, periodic, degree, weights
                )
            else:
                curve.buildFromPolesMultsKnots(cps, mults, knots, periodic, degree)
            edge_shapes.append(curve.toShape())
    if not edge_shapes:
        raise RuntimeError("Sketch promotion has no profile geometry to materialize")
    return Part.Wire(edge_shapes)


def _sketch_entity_expr(param_exprs, entity_index, *path):
    expr_meta = _nested_expr_ref(
        param_exprs or {}, "sketch", "entities", int(entity_index)
    )
    if expr_meta is None:
        return None
    return _nested_expr_ref(expr_meta, *path)


def _sketch_constraint_value_expr(param_exprs, constraint_index):
    return _nested_expr_ref(
        param_exprs or {}, "sketch", "constraints", int(constraint_index), "value"
    )


def _sketch_constraint_status_append(status, source, mapped, **payload):
    entry = {
        "id": source.get("id") if isinstance(source, dict) else None,
        "kind": source.get("kind") if isinstance(source, dict) else None,
    }
    entry.update(payload)
    status["mapped" if mapped else "skipped"].append(entry)


def _sketch_constraint_priority(item, param_exprs):
    _index, constraint = item
    kind = str(constraint.get("kind")) if isinstance(constraint, dict) else ""
    priorities = {
        "coincident": 0,
        "connect": 0,
        "point_on": 1,
        "fix": 2,
        "horizontal": 3,
        "vertical": 3,
        "points_horizontal": 3,
        "points_vertical": 3,
        "distance": 4,
        "distance_x": 4,
        "distance_y": 4,
        "line_distance": 4,
        "length": 4,
        "radius": 4,
        "diameter": 4,
        "major_radius": 4,
        "minor_radius": 4,
        "angle": 4,
        "parallel": 5,
        "perpendicular": 5,
        "collinear": 5,
        "normal": 5,
        "tangent": 5,
        "concentric": 5,
        "equal_length": 5,
        "equal_radius": 5,
        "midpoint": 6,
        "midpoint_points": 6,
        "mirror": 6,
        "symmetric": 6,
    }
    # An independently parameterized curve size should drive its endpoints.
    # Coordinate dimensions can otherwise consume the same degree of freedom.
    driven_size = kind in {'radius', 'diameter'} and _sketch_constraint_value_expr(param_exprs, _index)
    return priorities.get(kind, 9), not bool(driven_size), int(_index)


def _validate_sketch_constraint(sketch_obj, idx):
    try:
        result = sketch_obj.solve()
    except Exception as exc:
        return False, f"FreeCAD Sketcher solver raised {exc!r}"
    try:
        result_int = int(result)
    except Exception:
        return True, ""
    if result_int < 0:
        return (
            False,
            f"FreeCAD Sketcher solver rejected constraint with result {result_int}",
        )
    return True, ""


def _remove_sketch_constraint(sketch_obj, idx):
    try:
        if hasattr(sketch_obj, "setExpression"):
            sketch_obj.setExpression(f"Constraints[{int(idx)}]", None)
    except Exception:
        pass
    try:
        sketch_obj.delConstraint(int(idx))
    except Exception:
        pass


def _safe_add_sketch_constraint(
    sketch_obj, status, source, freecad_kind, *args, expr_ref=None, synthetic=False
):
    if Sketcher is None:
        _sketch_constraint_status_append(
            status,
            source,
            False,
            freecad_kind=freecad_kind,
            reason="Sketcher module is unavailable",
            synthetic=bool(synthetic),
        )
        return None
    try:
        idx = sketch_obj.addConstraint(Sketcher.Constraint(freecad_kind, *args))
    except Exception as exc:
        _sketch_constraint_status_append(
            status,
            source,
            False,
            freecad_kind=freecad_kind,
            reason=str(exc),
            synthetic=bool(synthetic),
        )
        return None
    if expr_ref is not None:
        _bind_expression(sketch_obj, f"Constraints[{int(idx)}]", expr_ref)
    ok, reason = _validate_sketch_constraint(sketch_obj, idx)
    if not ok:
        _remove_sketch_constraint(sketch_obj, idx)
        _sketch_constraint_status_append(
            status,
            source,
            False,
            freecad_kind=freecad_kind,
            reason=reason,
            synthetic=bool(synthetic),
        )
        return None
    serializable_args = [
        int(arg) if isinstance(arg, int) and not isinstance(arg, bool) else arg
        for arg in args
    ]
    _sketch_constraint_status_append(
        status,
        source,
        True,
        freecad_kind=freecad_kind,
        index=int(idx),
        args=serializable_args,
        synthetic=bool(synthetic),
    )
    return int(idx)


def _target_point_id(target, by_id):
    if not isinstance(target, dict):
        return None
    entity_id = str(target.get("entity_id"))
    subentity = str(target.get("subentity", "geometry"))
    entity = by_id.get(entity_id)
    if not isinstance(entity, dict):
        return None
    kind = str(entity.get("kind"))
    if kind == "point":
        return entity_id
    if kind == "line" and subentity in {"start", "end"}:
        return str(entity.get(subentity))
    if kind in {"circle", "arc"} and subentity == "center":
        return str(entity.get("center"))
    if kind in {"arc", "bspline"} and subentity in {"start", "end"}:
        return str(entity.get(subentity))
    return None


def _target_point_ref(target, by_id, point_refs):
    point_id = _target_point_id(target, by_id)
    if point_id is None:
        return None
    refs = point_refs.get(point_id) or []
    return refs[0] if refs else None


def _target_entity_ref(target, by_id, geom_by_entity):
    if not isinstance(target, dict):
        return None
    entity_id = str(target.get("entity_id"))
    entity = by_id.get(entity_id)
    if not isinstance(entity, dict):
        return None
    geom_index = geom_by_entity.get(entity_id)
    if geom_index is None:
        return None
    return int(geom_index), str(entity.get("kind"))


def _fix_point_constraint(
    sketch_obj, status, source, point_ref, x_value, y_value, x_expr=None, y_expr=None,
    *, add_constraint=_safe_add_sketch_constraint,
):
    if point_ref is None:
        _sketch_constraint_status_append(
            status,
            source,
            False,
            reason="Target point is not represented by safe Sketcher geometry",
        )
        return
    geom_index, pos = point_ref
    add_constraint(
        sketch_obj,
        status,
        source,
        "DistanceX",
        int(geom_index),
        int(pos),
        float(x_value),
        expr_ref=x_expr,
    )
    add_constraint(
        sketch_obj,
        status,
        source,
        "DistanceY",
        int(geom_index),
        int(pos),
        float(y_value),
        expr_ref=y_expr,
    )


def _materialize_sketch_constraints(
    sketch_obj, sketch_payload, params, param_exprs, geom_by_entity, point_refs,
    spline_pole_dimensions,
):
    status = {"mapped": [], "skipped": []}
    constraints = list(sketch_payload.get("constraints") or [])
    ellipse_axes = {}
    pending = []
    add_constraint = _safe_add_sketch_constraint
    # Small sketches are cheaper with ordinary incremental constraint solving.
    if len(constraints) >= 96 and all(c.get("kind") != "minor_radius" for c in constraints):
        def add_constraint(_sketch, _status, source, kind, *args, expr_ref=None, synthetic=False):
            pending.append((source, kind, args, expr_ref, synthetic))
    entities, by_id = _sketch_entity_maps(sketch_payload)
    entity_index_by_id = {
        str(entity.get("id")): idx for idx, entity in enumerate(entities)
    }
    solve_snapshot = params.get("solve_snapshot") or {}

    for point_id, refs in sorted(point_refs.items()):
        if len(refs) < 2:
            continue
        first_geom, first_pos = refs[0]
        for geom_index, pos in refs[1:]:
            add_constraint(
                sketch_obj,
                status,
                {"id": f"point_identity:{point_id}", "kind": "coincident"},
                "Coincident",
                int(first_geom),
                int(first_pos),
                int(geom_index),
                int(pos),
                synthetic=True,
            )

    for constraint_index, constraint in sorted(
        enumerate(constraints), key=lambda item: _sketch_constraint_priority(item, param_exprs)
    ):
        if not isinstance(constraint, dict):
            continue
        kind = str(constraint.get("kind"))
        targets = list(constraint.get("targets") or [])
        value = constraint.get("value")
        value_expr = _sketch_constraint_value_expr(param_exprs, constraint_index)

        if kind in {"coincident", "connect"} and len(targets) == 2:
            a = _target_point_ref(targets[0], by_id, point_refs)
            b = _target_point_ref(targets[1], by_id, point_refs)
            if a is None or b is None:
                _sketch_constraint_status_append(
                    status,
                    constraint,
                    False,
                    reason="Coincident target is not represented by safe Sketcher geometry",
                )
                continue
            add_constraint(
                sketch_obj,
                status,
                constraint,
                "Coincident",
                int(a[0]),
                int(a[1]),
                int(b[0]),
                int(b[1]),
            )
            continue

        if kind == "point_on" and len(targets) == 2:
            point_ref = _target_point_ref(targets[0], by_id, point_refs)
            entity_ref = _target_entity_ref(targets[1], by_id, geom_by_entity)
            if point_ref is None or entity_ref is None:
                _sketch_constraint_status_append(
                    status,
                    constraint,
                    False,
                    reason="Point-on target is not represented by safe Sketcher geometry",
                )
                continue
            add_constraint(
                sketch_obj,
                status,
                constraint,
                "PointOnObject",
                int(point_ref[0]),
                int(point_ref[1]),
                int(entity_ref[0]),
            )
            continue

        if kind in {"horizontal", "vertical"} and len(targets) == 1:
            entity_ref = _target_entity_ref(targets[0], by_id, geom_by_entity)
            if entity_ref is None or entity_ref[1] != "line":
                _sketch_constraint_status_append(
                    status,
                    constraint,
                    False,
                    reason=f"{kind} requires a materialized line",
                )
                continue
            add_constraint(
                sketch_obj,
                status,
                constraint,
                "Horizontal" if kind == "horizontal" else "Vertical",
                int(entity_ref[0]),
            )
            continue

        if kind in {"points_horizontal", "points_vertical"} and len(targets) == 2:
            a = _target_point_ref(targets[0], by_id, point_refs)
            b = _target_point_ref(targets[1], by_id, point_refs)
            if a is None or b is None:
                _sketch_constraint_status_append(
                    status,
                    constraint,
                    False,
                    reason=f"{kind} targets are not represented by safe Sketcher geometry",
                )
                continue
            add_constraint(
                sketch_obj,
                status,
                constraint,
                "Horizontal" if kind == "points_horizontal" else "Vertical",
                int(a[0]),
                int(a[1]),
                int(b[0]),
                int(b[1]),
            )
            continue

        if kind == "line_distance" and len(targets) == 2:
            a_entity = by_id.get(str(targets[0].get("entity_id"))) if isinstance(targets[0], dict) else None
            b_ref = _target_entity_ref(targets[1], by_id, geom_by_entity)
            a_point = (
                (point_refs.get(str(a_entity.get("start"))) or [None])[0]
                if isinstance(a_entity, dict) and str(a_entity.get("kind")) == "line"
                else None
            )
            if a_point is None or b_ref is None or b_ref[1] != "line":
                _sketch_constraint_status_append(
                    status,
                    constraint,
                    False,
                    reason="line_distance requires two materialized lines",
                )
                continue
            add_constraint(
                sketch_obj,
                status,
                constraint,
                "Distance",
                int(a_point[0]),
                int(a_point[1]),
                int(b_ref[0]),
                float(value),
                expr_ref=value_expr,
            )
            continue

        if kind == "normal" and len(targets) == 2:
            refs = [
                _target_entity_ref(target, by_id, geom_by_entity)
                for target in targets[:2]
            ]
            line_ref = next((item for item in refs if item and item[1] == "line"), None)
            curve_ref = next(
                (item for item in refs if item and item[1] in {"circle", "arc"}), None
            )
            if line_ref is None or curve_ref is None:
                _sketch_constraint_status_append(
                    status,
                    constraint,
                    False,
                    reason="normal requires one materialized line and one circle or arc",
                )
                continue
            add_constraint(
                sketch_obj,
                status,
                constraint,
                "PointOnObject",
                int(curve_ref[0]),
                3,
                int(line_ref[0]),
            )
            continue

        if kind == "mirror" and len(targets) == 3:
            a_entity = by_id.get(str(targets[0].get("entity_id"))) if isinstance(targets[0], dict) else None
            b_entity = by_id.get(str(targets[2].get("entity_id"))) if isinstance(targets[2], dict) else None
            axis_ref = _target_entity_ref(targets[1], by_id, geom_by_entity)
            if (
                not isinstance(a_entity, dict)
                or not isinstance(b_entity, dict)
                or axis_ref is None
                or axis_ref[1] != "line"
                or str(a_entity.get("kind")) != str(b_entity.get("kind"))
            ):
                _sketch_constraint_status_append(
                    status,
                    constraint,
                    False,
                    reason="mirror requires same-kind entities and a materialized axis line",
                )
                continue
            mapped_any = False
            for point_a, point_b in _mirror_point_id_pairs(a_entity, b_entity, by_id):
                ref_a = (point_refs.get(point_a) or [None])[0]
                ref_b = (point_refs.get(point_b) or [None])[0]
                if ref_a is None or ref_b is None:
                    continue
                mapped_any = True
                add_constraint(
                    sketch_obj,
                    status,
                    constraint,
                    "Symmetric",
                    int(ref_a[0]),
                    int(ref_a[1]),
                    int(ref_b[0]),
                    int(ref_b[1]),
                    int(axis_ref[0]),
                )
            if not mapped_any:
                _sketch_constraint_status_append(
                    status,
                    constraint,
                    False,
                    reason="mirror point pairs are not represented by safe Sketcher geometry",
                )
            continue

        if kind == "midpoint_points" and len(targets) == 3:
            a = _target_point_ref(targets[1], by_id, point_refs)
            b = _target_point_ref(targets[2], by_id, point_refs)
            mid = _target_point_ref(targets[0], by_id, point_refs)
            if a is None or b is None or mid is None:
                _sketch_constraint_status_append(
                    status,
                    constraint,
                    False,
                    reason="midpoint_points targets are not represented by safe Sketcher geometry",
                )
                continue
            add_constraint(
                sketch_obj,
                status,
                constraint,
                "Symmetric",
                int(a[0]),
                int(a[1]),
                int(b[0]),
                int(b[1]),
                int(mid[0]),
                int(mid[1]),
            )
            continue

        if (
            kind in {"parallel", "perpendicular", "equal_length", "angle"}
            and len(targets) == 2
        ):
            a = _target_entity_ref(targets[0], by_id, geom_by_entity)
            b = _target_entity_ref(targets[1], by_id, geom_by_entity)
            if a is None or b is None or a[1] != "line" or b[1] != "line":
                _sketch_constraint_status_append(
                    status,
                    constraint,
                    False,
                    reason=f"{kind} requires two materialized lines",
                )
                continue
            if kind == "parallel":
                add_constraint(
                    sketch_obj, status, constraint, "Parallel", int(a[0]), int(b[0])
                )
            elif kind == "perpendicular":
                add_constraint(
                    sketch_obj,
                    status,
                    constraint,
                    "Perpendicular",
                    int(a[0]),
                    int(b[0]),
                )
            elif kind == "equal_length":
                add_constraint(
                    sketch_obj, status, constraint, "Equal", int(a[0]), int(b[0])
                )
            else:
                add_constraint(
                    sketch_obj,
                    status,
                    constraint,
                    "Angle",
                    int(a[0]),
                    int(b[0]),
                    math.radians(float(value)),
                    expr_ref=value_expr,
                )
            continue

        if kind == "collinear" and len(targets) == 2:
            a = _target_entity_ref(targets[0], by_id, geom_by_entity)
            b_target = targets[1]
            b = _target_entity_ref(b_target, by_id, geom_by_entity)
            if a is None or b is None or a[1] != "line" or b[1] != "line":
                _sketch_constraint_status_append(
                    status,
                    constraint,
                    False,
                    reason="collinear requires two materialized lines",
                )
                continue
            add_constraint(
                sketch_obj, status, constraint, "Parallel", int(a[0]), int(b[0])
            )
            b_entity = by_id.get(str(b_target.get("entity_id")))
            if isinstance(b_entity, dict):
                for point_id in (str(b_entity.get("start")), str(b_entity.get("end"))):
                    refs = point_refs.get(point_id) or []
                    if refs:
                        add_constraint(
                            sketch_obj,
                            status,
                            constraint,
                            "PointOnObject",
                            int(refs[0][0]),
                            int(refs[0][1]),
                            int(a[0]),
                        )
            continue

        if kind in {"equal_radius", "concentric"} and len(targets) == 2:
            a = _target_entity_ref(targets[0], by_id, geom_by_entity)
            b = _target_entity_ref(targets[1], by_id, geom_by_entity)
            if (
                a is None
                or b is None
                or a[1] not in {"circle", "arc"}
                or b[1] not in {"circle", "arc"}
            ):
                _sketch_constraint_status_append(
                    status,
                    constraint,
                    False,
                    reason=f"{kind} requires two materialized circles or arcs",
                )
                continue
            if kind == "equal_radius":
                add_constraint(
                    sketch_obj, status, constraint, "Equal", int(a[0]), int(b[0])
                )
            else:
                add_constraint(
                    sketch_obj,
                    status,
                    constraint,
                    "Coincident",
                    int(a[0]),
                    3,
                    int(b[0]),
                    3,
                )
            continue

        if kind == "tangent" and len(targets) == 2:
            a = _target_entity_ref(targets[0], by_id, geom_by_entity)
            b = _target_entity_ref(targets[1], by_id, geom_by_entity)
            if (
                a is None
                or b is None
                or a[1] not in {"line", "circle", "arc"}
                or b[1] not in {"line", "circle", "arc"}
            ):
                _sketch_constraint_status_append(
                    status,
                    constraint,
                    False,
                    reason="tangent requires two materialized line/circle/arc entities",
                )
                continue
            add_constraint(
                sketch_obj, status, constraint, "Tangent", int(a[0]), int(b[0])
            )
            continue

        if kind in {"distance", "distance_x", "distance_y"} and len(targets) == 2:
            a = _target_point_ref(targets[0], by_id, point_refs)
            b = _target_point_ref(targets[1], by_id, point_refs)
            if a is None or b is None:
                _sketch_constraint_status_append(
                    status,
                    constraint,
                    False,
                    reason=f"{kind} target is not represented by safe Sketcher geometry",
                )
                continue
            fc_kind = {
                "distance": "Distance",
                "distance_x": "DistanceX",
                "distance_y": "DistanceY",
            }[kind]
            add_constraint(
                sketch_obj,
                status,
                constraint,
                fc_kind,
                int(a[0]),
                int(a[1]),
                int(b[0]),
                int(b[1]),
                float(value),
                expr_ref=value_expr,
            )
            continue

        if kind == "length" and len(targets) == 1:
            entity_ref = _target_entity_ref(targets[0], by_id, geom_by_entity)
            if entity_ref is None or entity_ref[1] != "line":
                _sketch_constraint_status_append(
                    status,
                    constraint,
                    False,
                    reason="length requires a materialized line",
                )
                continue
            add_constraint(
                sketch_obj,
                status,
                constraint,
                "Distance",
                int(entity_ref[0]),
                float(value),
                expr_ref=value_expr,
            )
            continue

        if kind in {"radius", "diameter"} and len(targets) == 1:
            entity_ref = _target_entity_ref(targets[0], by_id, geom_by_entity)
            if entity_ref is None or entity_ref[1] not in {"circle", "arc"}:
                _sketch_constraint_status_append(
                    status,
                    constraint,
                    False,
                    reason=f"{kind} requires a materialized circle or arc",
                )
                continue
            add_constraint(
                sketch_obj,
                status,
                constraint,
                "Radius" if kind == "radius" else "Diameter",
                int(entity_ref[0]),
                float(value),
                expr_ref=value_expr,
            )
            continue

        if kind in {"major_radius", "minor_radius"} and len(targets) == 1:
            entity_ref = _target_entity_ref(targets[0], by_id, geom_by_entity)
            if entity_ref is None or entity_ref[1] != "ellipse":
                _sketch_constraint_status_append(
                    status,
                    constraint,
                    False,
                    reason=f"{kind} requires a materialized ellipse",
                )
                continue
            ellipse = int(entity_ref[0])
            if ellipse not in ellipse_axes:
                first = sketch_obj.GeometryCount
                sketch_obj.exposeInternalGeometry(ellipse)
                ellipse_axes[ellipse] = (first, first + 1)
            major, minor = ellipse_axes[ellipse]
            axis = major if kind == "major_radius" else minor
            idx = add_constraint(sketch_obj, status, constraint, "Distance",
                                 ellipse, 3, axis, 1, float(value), expr_ref=value_expr)
            if idx is not None:
                sketch_obj.renameConstraint(idx, f"Ellipse{ellipse}_{kind}")
            # An isolated ellipse has no neighboring geometry to hold its frame.
            if len(constraints) == 1 and len(geom_by_entity) == 1:
                g = sketch_obj.Geometry[ellipse]
                other = minor if axis == major else major
                radius = g.MinorRadius if axis == major else g.MajorRadius
                add_constraint(sketch_obj, status, constraint, "Distance",
                               ellipse, 3, other, 1, float(radius), synthetic=True)
                if g.Center.Length < 1.e-8:
                    add_constraint(sketch_obj, status, constraint, "Coincident",
                                   ellipse, 3, -1, 1, synthetic=True)
                if abs(g.XAxis.y) < 1.e-8:
                    add_constraint(sketch_obj, status, constraint, "Horizontal", major, synthetic=True)
            continue

        if kind == "fix" and len(targets) == 1:
            target = targets[0]
            entity_id = str(target.get("entity_id")) if isinstance(target, dict) else ""
            entity = by_id.get(entity_id)
            if not isinstance(entity, dict):
                _sketch_constraint_status_append(
                    status, constraint, False, reason="fix target entity is missing"
                )
                continue
            entity_kind = str(entity.get("kind"))
            if entity_kind == "point":
                point_id = entity_id
                x_value, y_value = _sketch_solved_point(
                    point_id, sketch_payload, solve_snapshot
                )
                expr_meta = _sketch_entity_expr(
                    param_exprs, entity_index_by_id[point_id]
                )
                _fix_point_constraint(
                    sketch_obj,
                    status,
                    constraint,
                    _target_point_ref(target, by_id, point_refs),
                    x_value,
                    y_value,
                    _nested_expr_ref(expr_meta, "x"),
                    _nested_expr_ref(expr_meta, "y"),
                    add_constraint=add_constraint,
                )
            elif entity_kind == "line":
                for point_key in ("start", "end"):
                    point_id = str(entity.get(point_key))
                    x_value, y_value = _sketch_solved_point(
                        point_id, sketch_payload, solve_snapshot
                    )
                    point_entity_index = entity_index_by_id.get(point_id)
                    expr_meta = (
                        _sketch_entity_expr(param_exprs, point_entity_index)
                        if point_entity_index is not None
                        else None
                    )
                    refs = point_refs.get(point_id) or []
                    _fix_point_constraint(
                        sketch_obj,
                        status,
                        constraint,
                        refs[0] if refs else None,
                        x_value,
                        y_value,
                        _nested_expr_ref(expr_meta, "x"),
                        _nested_expr_ref(expr_meta, "y"),
                        add_constraint=add_constraint,
                    )
            elif entity_kind == "circle":
                center_id = str(entity.get("center"))
                x_value, y_value = _sketch_solved_point(
                    center_id, sketch_payload, solve_snapshot
                )
                center_entity_index = entity_index_by_id.get(center_id)
                expr_meta = (
                    _sketch_entity_expr(param_exprs, center_entity_index)
                    if center_entity_index is not None
                    else None
                )
                refs = point_refs.get(center_id) or []
                _fix_point_constraint(
                    sketch_obj,
                    status,
                    constraint,
                    refs[0] if refs else None,
                    x_value,
                    y_value,
                    _nested_expr_ref(expr_meta, "x"),
                    _nested_expr_ref(expr_meta, "y"),
                    add_constraint=add_constraint,
                )
                entity_ref = _target_entity_ref(target, by_id, geom_by_entity)
                if entity_ref is not None:
                    circle_index = entity_index_by_id.get(entity_id)
                    radius_expr = _nested_expr_ref(
                        (
                            _sketch_entity_expr(param_exprs, circle_index)
                            if circle_index is not None
                            else None
                        ),
                        "radius",
                    )
                    add_constraint(
                        sketch_obj,
                        status,
                        constraint,
                        "Radius",
                        int(entity_ref[0]),
                        _sketch_solved_radius(entity_id, entity, solve_snapshot),
                        expr_ref=radius_expr,
                    )
            elif entity_kind == "arc":
                for point_key in ("start", "end", "center"):
                    point_id = str(entity.get(point_key))
                    x_value, y_value = _sketch_solved_point(
                        point_id, sketch_payload, solve_snapshot
                    )
                    point_entity_index = entity_index_by_id.get(point_id)
                    expr_meta = (
                        _sketch_entity_expr(param_exprs, point_entity_index)
                        if point_entity_index is not None
                        else None
                    )
                    refs = point_refs.get(point_id) or []
                    _fix_point_constraint(
                        sketch_obj,
                        status,
                        constraint,
                        refs[0] if refs else None,
                        x_value,
                        y_value,
                        _nested_expr_ref(expr_meta, "x"),
                        _nested_expr_ref(expr_meta, "y"),
                        add_constraint=add_constraint,
                    )
            else:
                _sketch_constraint_status_append(
                    status,
                    constraint,
                    False,
                    reason=f"Cannot fix unsupported sketch entity kind {entity_kind!r}",
                )
            continue

        if kind in {"midpoint", "symmetric"}:
            _sketch_constraint_status_append(
                status,
                constraint,
                False,
                reason=f"{kind} has no crash-safe FreeCAD Sketcher mapping in this translator",
            )
            continue

        _sketch_constraint_status_append(
            status,
            constraint,
            False,
            reason=f"Unsupported sketch constraint kind {kind!r}",
        )

    # Source dimensions take precedence. Recover parametric initial geometry
    # only when the solver can still accept an independent driving dimension.
    def bind_initial(source, kind, args, solved, expression):
        value = _resolve_expr_ref(expression)
        if value is None or not math.isclose(value, solved, rel_tol=1e-8, abs_tol=1e-8):
            return
        add_constraint(
            sketch_obj, status, source, kind, *args, solved,
            expr_ref=expression, synthetic=True,
        )

    constrained_points = {
        _target_point_id(target, by_id)
        for constraint in constraints
        if constraint.get("kind") in {"fix", "distance", "distance_x", "distance_y"}
        for target in constraint.get("targets", ())
    }
    dimensioned_circles = {
        str(target.get("entity_id"))
        for constraint in constraints
        if constraint.get("kind") in {"fix", "radius", "diameter"}
        for target in constraint.get("targets", ())
    }
    for point_id, refs in point_refs.items():
        if point_id in constrained_points or point_id not in entity_index_by_id:
            continue
        meta = _sketch_entity_expr(param_exprs, entity_index_by_id[point_id])
        if not meta:
            continue
        x, y = _sketch_solved_point(point_id, sketch_payload, solve_snapshot)
        source = {"id": f"initial_point:{point_id}", "kind": "initial_point"}
        for axis, kind, value in (("x", "DistanceX", x), ("y", "DistanceY", y)):
            bind_initial(source, kind, refs[0], value, _nested_expr_ref(meta, axis))
    for entity_id, index in geom_by_entity.items():
        entity = by_id[entity_id]
        if entity.get("kind") != "circle" or entity_id in dimensioned_circles:
            continue
        meta = _sketch_entity_expr(param_exprs, entity_index_by_id[entity_id])
        source = {"id": f"initial_radius:{entity_id}", "kind": "initial_radius"}
        radius = _sketch_solved_radius(entity_id, entity, solve_snapshot)
        bind_initial(source, "Radius", (index,), radius, _nested_expr_ref(meta, "radius"))
    for entity_id, pole_index, ref, point, expr_meta in spline_pole_dimensions:
        source = {"id": f"initial_pole:{entity_id}:{pole_index}", "kind": "initial_pole"}
        for axis, kind, value in ((0, "DistanceX", point.x), (1, "DistanceY", point.y)):
            bind_initial(source, kind, ref, value, _nested_expr_ref(expr_meta, axis))
    for offset in range(0, len(pending), 64):
        _apply_sketch_constraint_batch(sketch_obj, status, pending[offset:offset + 64])
    return status


def _expose_sketch_spline_poles(sketch, index, entity, points, expressions, point_refs):
    controls = entity.get("control_points", [])
    start_id, end_id = str(entity.get("start")), str(entity.get("end"))
    pending = []
    for pole, control in enumerate(controls):
        point_id = None
        if isinstance(control, dict):
            point_id = str(control.get("point_id", control.get("point")))
            # Clamped end poles are already the sketch's curve endpoints.
            if not entity.get("periodic") and (
                (pole == 0 and point_id == start_id and (points[pole] - sketch.getPoint(index, 1)).Length < 1e-8)
                or (pole == len(controls) - 1 and point_id == end_id
                    and (points[pole] - sketch.getPoint(index, 2)).Length < 1e-8)
            ):
                continue
        expr = _nested_expr_ref(expressions, "control_points", pole)
        if point_id is not None or expr:
            pending.append((pole, point_id, expr))
    if not pending:
        return []
    first = sketch.GeometryCount
    sketch.exposeInternalGeometry(index)
    # Sketcher's native weight circles are created in pole order. Check the
    # count and coordinates before using their centers as source point refs.
    circles = [(i, geom.Center) for i, geom in enumerate(sketch.Geometry[first:], first)
               if isinstance(geom, Part.Circle)]
    if len(circles) != len(points) or any(
        (center - point).Length > 1e-8 for (_, center), point in zip(circles, points)
    ):
        return []
    dimensions = []
    for pole, point_id, expression in pending:
        ref = (circles[pole][0], 3)
        if point_id is not None:
            point_refs.setdefault(point_id, []).append(ref)
        else:
            dimensions.append((entity["id"], pole, ref, points[pole], expression))
    return dimensions


def _bind_wire_line_endpoints(sketch, line_data, origin, x_axis, y_axis, translation):
    status = {"mapped": [], "skipped": []}
    ends = {}
    # Coincident endpoints form a single vertex. Merge constraints only when
    # they refer to this same vertex in the sketch.
    for constraint in sketch.Constraints:
        if constraint.Type == "Coincident":
            ends[(constraint.Second, constraint.SecondPos)] = (constraint.First, constraint.FirstPos)
    points = {}
    for index, params, expressions in line_data:
        for pos, path in ((1, "start"), (2, "end")):
            reference = (index, pos)
            vertex = ends.get(reference, reference)
            point = sketch.getPoint(*reference)
            current = points.setdefault(vertex, [reference, point, {}])
            for axis, frame in (("x", x_axis), ("y", y_axis)):
                expr = _local_point_component_formula(params, expressions, path, origin, frame, translation)
                if expr and (axis not in current[2] or "<<" in expr):
                    current[2][axis] = expr
    for (index, pos), point, bindings in points.values():
        source = {"id": f"wire_point:{index}:{pos}", "kind": "line_endpoint"}
        for axis, kind in (("x", "DistanceX"), ("y", "DistanceY")):
            expression = bindings.get(axis)
            _safe_add_sketch_constraint(
                sketch, status, source, kind, index, pos, float(getattr(point, axis)),
                expr_ref=expression if expression and "<<" in expression else None,
                synthetic=True,
            )
    return status


def _attach_sketch_promotion_metadata(obj, params, constraint_status):
    _ensure_string_property(obj, "SimpleCADSketch")
    _ensure_string_property(obj, "SimpleCADSketchSolve")
    _ensure_string_property(obj, "SimpleCADSketchPromotion")
    _ensure_string_property(obj, "SimpleCADSketchConstraints")
    obj.SimpleCADSketch = json.dumps(
        params.get("sketch") or {}, ensure_ascii=True, sort_keys=True
    )
    obj.SimpleCADSketchSolve = json.dumps(
        params.get("solve_snapshot") or {}, ensure_ascii=True, sort_keys=True
    )
    obj.SimpleCADSketchPromotion = json.dumps(
        params.get("promotion_map") or {}, ensure_ascii=True, sort_keys=True
    )
    obj.SimpleCADSketchConstraints = json.dumps(
        constraint_status or {}, ensure_ascii=True, sort_keys=True
    )


def _make_sketch_promotion_object(
    name,
    *,
    node_id,
    op,
    params,
    inputs,
    tags,
    context,
    output_count,
    param_exprs=None,
    plane_frame=None,
    semantic_delta=None,
    topo_delta=None,
):
    sketch_payload = params.get("sketch") or {}
    solve_snapshot = params.get("solve_snapshot") or {}
    if Sketcher is None:
        obj = doc.addObject("Part::Feature", name)
        obj.Shape = _sketch_wire_shape_from_promotion(params)
        constraint_status = {
            "mapped": [],
            "skipped": [{"reason": "Sketcher module is unavailable"}],
        }
        _attach_sketch_promotion_metadata(obj, params, constraint_status)
        return _register_graph_object(
            obj,
            node_id=node_id,
            op=op,
            params=params,
            inputs=inputs,
            tags=tags,
            context=context,
            output_count=output_count,
            param_exprs=param_exprs,
            semantic_delta=semantic_delta,
            topo_delta=topo_delta,
        )

    obj = doc.addObject("Sketcher::SketchObject", name)
    origin, x_axis, y_axis, z_axis = _sketch_plane_frame(
        sketch_payload.get("plane", "XY")
    )
    obj.Placement = _placement_from_frame(origin, x_axis, y_axis, z_axis)
    if not _attach_sketch_workplane(obj, inputs):
        _bind_sketch_plane(obj, node_id, plane_frame)
    profile_ids = set(_sketch_profile_entity_ids(params, sketch_payload))
    entities, by_id = _sketch_entity_maps(sketch_payload)
    geom_by_entity = {}
    point_refs = {}
    spline_pole_dimensions = []

    for entity_index, entity in enumerate(entities):
        entity_id = str(entity.get("id"))
        kind = str(entity.get("kind"))
        construction = bool(entity.get("construction", False)) or (
            kind in {"line", "circle", "arc", "bspline", "ellipse"}
            and entity_id not in profile_ids
        )
        if kind == "line":
            start_id = str(entity.get("start"))
            end_id = str(entity.get("end"))
            start = _sketch_local_point(start_id, sketch_payload, solve_snapshot)
            end = _sketch_local_point(end_id, sketch_payload, solve_snapshot)
            geom_index = int(
                obj.addGeometry(Part.LineSegment(start, end), construction)
            )
            geom_by_entity[entity_id] = geom_index
            point_refs.setdefault(start_id, []).append((geom_index, 1))
            point_refs.setdefault(end_id, []).append((geom_index, 2))
        elif kind == "circle":
            center_id = str(entity.get("center"))
            center = _sketch_local_point(center_id, sketch_payload, solve_snapshot)
            radius = _sketch_solved_radius(entity_id, entity, solve_snapshot)
            geom_index = int(
                obj.addGeometry(
                    Part.Circle(center, App.Vector(0.0, 0.0, 1.0), radius), construction
                )
            )
            geom_by_entity[entity_id] = geom_index
            point_refs.setdefault(center_id, []).append((geom_index, 3))
        elif kind == "arc":
            start_id = str(entity.get("start"))
            end_id = str(entity.get("end"))
            center_id = str(entity.get("center"))
            start = _sketch_local_point(start_id, sketch_payload, solve_snapshot)
            end = _sketch_local_point(end_id, sketch_payload, solve_snapshot)
            center = _sketch_local_point(center_id, sketch_payload, solve_snapshot)
            import math as _math

            radius = _math.hypot(start.x - center.x, start.y - center.y)
            arc = Part.ArcOfCircle(
                Part.Circle(center, App.Vector(0.0, 0.0, 1.0), radius),
                _math.atan2(start.y - center.y, start.x - center.x),
                _math.atan2(end.y - center.y, end.x - center.x),
            )
            geom_index = int(obj.addGeometry(arc, construction))
            geom_by_entity[entity_id] = geom_index
            point_refs.setdefault(start_id, []).append((geom_index, 1))
            point_refs.setdefault(end_id, []).append((geom_index, 2))
            point_refs.setdefault(center_id, []).append((geom_index, 3))
        elif kind == "ellipse":
            center_id = str(entity.get("center"))
            center = _sketch_local_point(center_id, sketch_payload, solve_snapshot)
            major = _sketch_local_point(
                str(entity.get("major")), sketch_payload, solve_snapshot
            )
            minor = _sketch_local_point(
                str(entity.get("minor")), sketch_payload, solve_snapshot
            )
            geom_index = int(
                obj.addGeometry(
                    Part.Ellipse(major, minor, center), construction
                )
            )
            geom_by_entity[entity_id] = geom_index
            point_refs.setdefault(center_id, []).append((geom_index, 3))
        elif kind == "bspline":
            cps_data = entity.get("control_points", [])
            degree = int(entity.get("degree", 3))
            knots = entity.get("knots")
            mults = entity.get("multiplicities")
            weights = entity.get("weights")
            periodic = bool(entity.get("periodic", False))
            cps = [
                App.Vector(
                    *_sketch_control_point_xy(p, sketch_payload, solve_snapshot), 0.0
                )
                for p in cps_data
            ]
            curve = Part.BSplineCurve()
            if weights:
                curve.buildFromPolesMultsKnots(
                    cps, mults, knots, periodic, degree, weights
                )
            else:
                curve.buildFromPolesMultsKnots(cps, mults, knots, periodic, degree)
            geom_index = int(obj.addGeometry(curve, construction))
            geom_by_entity[entity_id] = geom_index
            start_id = str(entity.get("start"))
            end_id = str(entity.get("end"))
            point_refs.setdefault(start_id, []).append((geom_index, 1))
            point_refs.setdefault(end_id, []).append((geom_index, 2))
            spline_pole_dimensions.extend(_expose_sketch_spline_poles(
                obj, geom_index, entity, cps,
                _sketch_entity_expr(param_exprs, entity_index), point_refs,
            ))

    if not geom_by_entity:
        raise RuntimeError(
            "Sketch promotion contains no materialized line or circle geometry"
        )
    # A fixed datum may anchor dimensions without belonging to the profile.
    for constraint in sketch_payload.get("constraints", ()):
        if constraint.get("kind") != "fix":
            continue
        for target in constraint.get("targets", ()):
            point_id = str(target.get("entity_id"))
            if point_id in point_refs or by_id.get(point_id, {}).get("kind") != "point":
                continue
            point = _sketch_local_point(point_id, sketch_payload, solve_snapshot)
            index = int(obj.addGeometry(Part.Point(point), True))
            point_refs[point_id] = [(index, 1)]

    constraint_status = _materialize_sketch_constraints(
        obj, sketch_payload, params, param_exprs or {}, geom_by_entity, point_refs,
        spline_pole_dimensions,
    )
    width = _edited_rectangle(inputs, GRAPH_METADATA, sketch_payload)
    if width:
        a,b,c,left = [i for i in range(obj.GeometryCount) if not obj.getConstruction(i)]
        start, end = obj.getPoint(left,1), obj.getPoint(left,2)
        obj.addConstraint([
            Sketcher.Constraint('Horizontal',a), Sketcher.Constraint('Horizontal',c),
            Sketcher.Constraint('Vertical',left), Sketcher.Constraint('Vertical',b),
            Sketcher.Constraint('DistanceX',left,1,start.x),
            Sketcher.Constraint('DistanceY',left,1,start.y),
            Sketcher.Constraint('DistanceY',left,2,end.y),
        ])
        idx = obj.addConstraint(Sketcher.Constraint('DistanceX',a,width))
        obj.renameConstraint(idx,'BoundaryWidth')
    try:
        obj.solve()
    except Exception:
        pass
    try:
        doc.recompute()
    except Exception:
        pass
    _attach_sketch_promotion_metadata(obj, params, constraint_status)
    _attach_simplecad_metadata(
        obj,
        node_id=node_id,
        op=op,
        params=params,
        inputs=inputs,
        tags=tags,
        context=context,
        output_count=output_count,
        param_exprs=param_exprs,
        semantic_delta=semantic_delta,
        topo_delta=topo_delta,
    )
    SKETCH_REGISTRY.append(
        {
            "node_id": node_id,
            "op": op,
            "object": obj.Name,
            "constraint_status": constraint_status,
        }
    )
    registered = _register_graph_object(
        obj,
        node_id=node_id,
        op=op,
        params=params,
        inputs=inputs,
        tags=tags,
        context=context,
        output_count=output_count,
        param_exprs=param_exprs,
        semantic_delta=semantic_delta,
        topo_delta=topo_delta,
    )
    return registered
