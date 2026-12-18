"""Resolve parameter edits against the native sketch created for a profile."""


def _profile_values(expressions, variable, replacement):
    """Evaluate only the supported coordinate expressions in the captured graph."""
    import operator
    functions = {'add': operator.add, 'sub': operator.sub, 'mul': operator.mul,
                 'div': operator.truediv, 'neg': operator.neg, 'pow': math.pow,
                 'sqrt': math.sqrt, 'sin': lambda a: math.sin(math.radians(a)),
                 'cos': lambda a: math.cos(math.radians(a))}
    values = {variable: float(replacement)}

    def value(key):
        if key not in values:
            item = expressions[key]
            if item['kind'] == 'var':
                values[key] = float(item['default'])
            elif item['kind'] == 'const':
                values[key] = float(item['value'])
            else:
                values[key] = functions[item['op']](*(value(k) for k in item['args']))
        return values[key]
    return value


def _profile_delta(raw, bindings, before, after, dependencies):
    coords = list(raw)
    for i, ref in enumerate(bindings):
        key = (ref or {}).get('expr_id')
        if key in dependencies:
            if abs(before(key) - raw[i]) > 1.e-7:
                raise ValueError('Source expressions do not match the solved profile')
            coords[i] = after(key)
    return tuple(coords)


def _profile_targets(node, before, after, dependencies):
    """Build the edit from the original graph without consulting a target shape."""
    params = node['params']
    refs = node.get('param_exprs') or {}
    if node['op'] == 'make_line_redge':
        changes = {}
        for side in ('start', 'end'):
            point = tuple(params[side])
            desired = _profile_delta(point, refs.get(side) or (), before, after, dependencies)
            if math.dist(point, desired) > 1.e-10:
                changes[side] = (point, desired)
        return changes
    sketch = params['sketch']
    solved = params['solve_snapshot']['solved_points']
    bindings = refs.get('sketch', {}).get('entities') or ()
    changes = {}
    for entity, binding in zip(sketch['entities'], bindings):
        if entity['kind'] != 'point' or not binding:
            continue
        key = entity['id']
        point = tuple(solved[key])
        desired = _profile_delta(point, [binding.get('x'), binding.get('y')], before, after, dependencies)
        if math.dist(point, desired) > 1.e-10:
            changes[key] = (point, desired)
    return changes


def _profile_frame_angle(plane, refs, before, after, dependencies):
    """Allow a rigid in-plane turn only. Keep the extrusion axis unchanged."""
    axes = []
    for key in ('x_axis', 'y_axis'):
        axes.append(_profile_delta(plane[key], refs.get(key) or (), before, after, dependencies))
    x, y = axes
    if (abs(x[2]) + abs(y[2]) > 1.e-9 or abs(math.hypot(*x) - 1.) > 1.e-9
            or math.dist(y, (-x[1], x[0], 0.)) > 1.e-9):
        raise ValueError('The requested axes are not a rotation in the XY plane')
    return math.degrees(math.atan2(x[1], x[0]))


class ProfileEditMixin:
    def _profile_turn(self, profile, params):
        refs = profile.get('plane_refs') or {}
        if not refs.get('x_axis') or not refs.get('y_axis') or profile.get('workplane'):
            return profile, None
        source = profile['source_sketch']
        x, y = source['axes']
        axis = (0., 0., 1.)
        direction = params.get('direction') or axis
        if (math.dist(_cross(x, y), axis) > 1.e-9
                or _norm(_cross(direction, axis)) > 1.e-9):
            return profile, None
        angle = math.degrees(math.atan2(x[1], x[0]))
        if abs(angle) < 1.e-10:
            return profile, None
        origin = source['origin']
        aligned = _transform_geometry_value(
            profile, lambda p: _rotate_point_payload(p, axis, -angle, origin),
            lambda d: _rotate_direction_payload(d, axis, -angle))
        return aligned, (angle, origin, {'x_axis': x, 'y_axis': y}, refs)

    def _record_profile_bindings(self, profile, edges, segments, mapper, name):
        source = profile.get('source_sketch')
        if source and profile.get('source_sketch_node'):
            key = profile['source_sketch_node']
            origin = source['origin']
            local = mapper(origin)
            axes = [tuple(a - b for a, b in zip(mapper(_add(origin, axis)), local))
                    for axis in source['axes']]
            ids = [self._native_segment_id(s) if e['type'] in ('spline', 'three_point_arc') else None
                   for e, s in zip(edges, segments)]
            self.profile_bindings.setdefault(key, []).append((name, local, axes, edges, ids))
        elif not source:
            for edge, segment in zip(edges, segments):
                if edge.get('line_node'):
                    coordinates = [mapper(edge[k]) for k in ('start', 'end')]
                    normal = self._profile_normal(profile)
                    u,v = _plane_axes(normal)
                    basis = []
                    for a in (u,v):
                        xy = mapper(_add(edge['start'], a))
                        basis.append(tuple(x-y for x,y in zip(xy, coordinates[0])))
                    axes = [_add(_mul(u, basis[0][i]), _mul(v, basis[1][i])) for i in (0,1)]
                    self.profile_bindings.setdefault(edge['line_node'], []).append(
                        (name, coordinates, self._native_segment_id(segment), [*axes, normal]))

    def _native_segment_id(self, segment):
        typed = self._profile_cast(segment, 'ISketchSegment')
        return (int(_maybe_call(typed.GetType)), *tuple(_maybe_call(typed.GetID)))

    def profile_edit_plan(self, edit):
        key = edit.get('expression')
        if not key or key in self.source_equations:
            return []
        expr = {v['expr_id']: v for v in self.payload['expression_graph']['nodes']}
        if expr[key].get('unit') not in ('mm', 'deg'):
            return []
        deps = set(edit['expression_dependencies'])
        before = _profile_values(expr, key, edit['native_before'])
        after = _profile_values(expr, key, edit['native_after'])
        plan = []
        for node in self.nodes:
            nid = node['node_id']
            if nid not in self.outputs:
                continue
            if nid in self.profile_turns:
                feature, plane, refs = self.profile_turns[nid]
                axes = [refs.get(k) for k in ('x_axis', 'y_axis')]
                if deps.intersection(self._equation_refs(axes)):
                    old = math.degrees(math.atan2(plane['x_axis'][1], plane['x_axis'][0]))
                    new = _profile_frame_angle(plane, refs, before, after, deps)
                    plan.append(dict(kind='turn', feature=feature, old=old, new=new))
            refs = node.get('param_exprs') or {}
            if not deps.intersection(self._equation_refs(refs)) or node['op'].endswith('_rsketch'):
                continue
            if nid not in self.profile_bindings:
                return []
            changes = _profile_targets(node, before, after, deps)
            if not changes:
                return []
            for record in self.profile_bindings[nid]:
                if node['op'] == 'make_line_redge':
                    name, coords, segment, axes = record
                    for side, (old, new) in changes.items():
                        xy = coords[int(side == 'end')]
                        delta = _sub(new, old)
                        if abs(_dot(delta, axes[2])) > 1.e-8:
                            return []
                        desired = [v + _dot(delta, axis) for v, axis in zip(xy, axes)]
                        plan.append(dict(kind='line', feature=name, segment=segment,
                                         point=side, old=xy, new=desired))
                    continue
                name, origin, axes, edges, segments = record
                sketch = node['params']['sketch']
                entities = {e['id']: e for e in sketch['entities']}
                def local(p):
                    return tuple(origin[i] + sum(p[j] * axes[j][i] for j in (0, 1)) for i in (0, 1))
                found = set()
                for edge, seg in zip(edges, segments):
                    ident = edge['sketch_entity_id']
                    entity = entities[ident]
                    if entity['kind'] == 'bspline':
                        controls = entity['control_points']
                        points = []
                        for i, c in enumerate(controls, 1):
                            if isinstance(c, dict):
                                pid = c.get('point_id', c.get('point'))
                            elif i in (1, len(controls)) and not entity.get('periodic'):
                                pid = entity['start' if i == 1 else 'end']
                                if pid in changes and math.dist(changes[pid][0], c) > 1.e-8:
                                    return []
                            else:
                                continue
                            points.append((i, pid))
                    elif entity['kind'] == 'arc':
                        points = [(s, entity[s]) for s in ('start', 'end')]
                    else:
                        continue
                    for index, pid in points:
                        if pid not in changes:
                            continue
                        found.add(pid)
                        old, new = changes[pid]
                        plan.append(dict(kind=entity['kind'], feature=name, segment=seg, entity=ident,
                                         point=index, old=local(old), new=local(new)))
                if found != set(changes):
                    return []
                if any(e['kind'] == 'line' and e['start'] in found and e['end'] in found
                       for e in entities.values()):
                    plan[-1]['linked'] = True
                mapped = self.sketch_constraint_dimensions.get(nid, {})
                for i, binding in enumerate(refs['sketch'].get('constraints') or ()):
                    ref = ((binding or {}).get('value') or {}).get('expr_id')
                    if ref not in deps or i not in mapped:
                        continue
                    if math.isclose(before(ref), after(ref), abs_tol=1.e-10):
                        continue
                    for label, sign in mapped[i]:
                        plan.append(dict(kind='dimension', feature=name, label=label,
                                         old=before(ref)*sign, new=after(ref)*sign))
        return plan

    def _profile_cast(self, obj, name):
        return _solidworks_interface(obj, name, self.actual_type_library)

    def _profile_segments(self, feature):
        sketch = self._profile_cast(_maybe_call(feature.GetSpecificFeature2), 'ISketch')
        by_id = {}
        for seg in _maybe_call(sketch.GetSketchSegments) or ():
            key = self._native_segment_id(seg)
            if key in by_id:
                raise ValueError(f'Ambiguous segment {key} in native sketch')
            by_id[key] = self._profile_cast(seg, 'ISketchSegment')
        return by_id

    def _spline_polygon(self, segment):
        curve = self._profile_cast(_maybe_call(segment.GetCurve), 'ICurve')
        data = curve.GetBCurveParams5(False, False, False, False)
        ok, coords = data.GetControlPoints()
        if not ok or not data.ControlPointsCount:
            raise ValueError('Cannot read the native spline control polygon')
        width = len(coords) // data.ControlPointsCount
        return [tuple(coords[i:i+3]) for i in range(0, len(coords), width)]

    def _spline_xy(self, segment, index):
        return self._spline_polygon(segment)[index-1][:2]

    def _profile_endpoint(self, segment, target, expected):
        kind = 'ISketchLine' if target['kind'] == 'line' else 'ISketchArc'
        curve = self._profile_cast(segment, kind)
        points = [self._profile_cast(_maybe_call(fn), 'ISketchPoint')
                  for fn in (curve.GetStartPoint2, curve.GetEndPoint2)]
        point, = [p for p in points if math.dist((p.X, p.Y), expected) <= 1.e-8]
        return point

    def _verify_profile(self, targets, field):
        segments = {}
        observed = []
        for t in targets:
            if t['kind'] == 'dimension':
                dim = self.model.Parameter(t['label'])
                if dim is None or int(dim.DrivenState) != 2:
                    raise ValueError(f"No driving dimension {t['label']}")
                value = float(dim.SystemValue)
                if abs(value - _as_m(t[field])) > 1.e-9:
                    raise ValueError(f"Unexpected dimension value for {t['label']}")
                observed.append(value)
                continue
            name = t['feature']
            if name not in segments:
                segments[name] = self._profile_segments(self.model.FeatureByName(name))
            seg = segments[name][t['segment']]
            expected = tuple(map(_as_m, t[field]))
            if t['kind'] == 'bspline':
                actual = self._spline_xy(seg, t['point'])
                if math.dist(expected, actual) > 1.e-8:
                    raise ValueError(f"Spline {t['segment']} control {t['point']} in {name}: "
                                     f"expected {field} {expected} m, read {actual} m")
            else:
                p = self._profile_endpoint(seg, t, expected)
                actual = (float(p.X), float(p.Y))
            observed.extend(actual)
        return observed

    def _move_profile_points(self, name, targets):
        feature = self.model.FeatureByName(name)
        self.model.ClearSelection2(True)
        if not feature.Select2(False, 0):
            raise RuntimeError(f'Cannot select native sketch {name}')
        self.model.EditSketch()
        manager = self.model.SketchManager
        try:
            active = self._profile_cast(manager.ActiveSketch, 'ISketch')
            relations = self._profile_cast(active.RelationManager, 'ISketchRelationManager')
            segments = self._profile_segments(feature)
            fixed = {}
            points = {}
            for t in targets:
                seg = segments[t['segment']]
                if t['kind'] == 'bspline':
                    if t['segment'] in fixed:
                        continue
                    for raw in _maybe_call(seg.GetRelations) or ():
                        relation = self._profile_cast(raw, 'ISketchRelation')
                        if _maybe_call(relation.GetRelationType) == 17:
                            if not relations.DeleteRelation(relation):
                                raise RuntimeError(f'Cannot release fixed spline in {name}')
                            fixed[t['segment']] = seg
                else:
                    point = self._profile_endpoint(seg, t, tuple(map(_as_m, t['old'])))
                    points[tuple(_maybe_call(point.GetID))] = (point, t['new'])
            linked = any(t.get('linked') for t in targets)
            if linked:
                transform = _maybe_call(active.ModelToSketchTransform)
                matrix = tuple(_maybe_call(_maybe_call(transform.Inverse).ArrayData))
                original = {key: self._spline_polygon(seg) for key, seg in fixed.items()}
            for t in targets:
                if t['kind'] == 'bspline':
                    spline = self._profile_cast(segments[t['segment']], 'ISketchSpline')
                    x, y = map(_as_m, t['new'])
                    point = (x, y, 0.)
                    if linked:
                        point = [matrix[12] * (x * matrix[i] + y * matrix[i+3]) + matrix[i+9]
                                 for i in range(3)]
                    if not spline.ModifyControlPoint(t['point'], *point):
                        raise RuntimeError(f'Cannot move spline pole in {name}')
            for point, xy in points.values():
                if not point.SetCoords(*map(_as_m, xy), 0.):
                    raise RuntimeError(f'Cannot move sketch endpoint in {name}')
            if linked:
                # The sketch solver can also drag the interior poles of an adjoining spline.
                moved = {(t['segment'], t['point']) for t in targets}
                for key, before in original.items():
                    current = self._spline_polygon(fixed[key])
                    for i in range(1, len(before)-1):
                        if (key, i+1) in moved or math.dist(current[i], before[i]) <= 1.e-9:
                            continue
                        spline = self._profile_cast(fixed[key], 'ISketchSpline')
                        if not spline.ModifyControlPoint(i+1, *before[i]):
                            raise RuntimeError(f'Cannot restore adjacent control point in {name}')
            for seg in fixed.values():
                self._add_sketch_relation(manager, 17, seg)
        finally:
            manager.InsertSketch(True)

    def _write_profile_dimensions(self, targets):
        if not targets:
            return
        equations = self._profile_cast(_maybe_call(self.model.GetEquationMgr), 'IEquationMgr')
        linked = {}
        for index in range(equations.GetCount()):
            lhs, sep, rhs = equations.Equation(index).partition('=')
            if sep and not equations.GlobalVariable(index):
                linked[lhs.strip().strip('"')] = (index, lhs, rhs)
        for t in targets:
            label = t['label']
            if label in linked:
                index, lhs, rhs = linked[label]
                change = (t['new'] - t['old']) * MODEL_SCALE
                sign = '+' if change > 0 else '-'
                equations.SetEquation(index, f'{lhs}= ({rhs.strip()}) {sign} {abs(change):.16g}mm')
            else:
                self.model.Parameter(label).SystemValue = _as_m(t['new'])
        equations.EvaluateAll()

    def edit_profile(self, plan):
        """Edit a reopened native document. The caller discards failed edits without saving."""
        if not plan:
            raise ValueError('No profile edit targets')
        if all(t['kind'] == 'arc' for t in plan):
            raise ValueError('Arc endpoints have no independent driving dimensions')
        if any(t['kind'] == 'turn' for t in plan):
            turn, = plan
            value = self.edit_rotation((turn['feature'], 'TransformZ', 1.), turn['old'], turn['new'])
            return [turn['feature']], [value]
        self._verify_profile(plan, 'old')
        self._write_profile_dimensions([t for t in plan if t['kind'] == 'dimension'])
        sketches = {}
        names = []
        for t in plan:
            if t['kind'] == 'dimension':
                names.append(t['label'])
            else:
                names.append(f"{t['feature']}.{t['kind']}[{t['segment']}].{t['point']}")
                if t['kind'] != 'arc':
                    sketches.setdefault(t['feature'], []).append(t)
        for name, items in sketches.items():
            self._move_profile_points(name, items)
        self.model.ForceRebuild3(False)
        return names, self._verify_profile(plan, 'new')
