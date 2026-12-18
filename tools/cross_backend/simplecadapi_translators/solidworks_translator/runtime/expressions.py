"""Bind source length variables to persisted SolidWorks equations."""


class NativeEquationMixin:
    def rotation_targets(self, expression):
        """Find a direct or sign-reversed angle of a principal-axis body rotation."""
        if not expression:
            return []
        expressions = {n['expr_id']: n for n in self.payload['expression_graph']['nodes']}
        if expressions.get(expression, {}).get('unit') != 'deg':
            return []
        result = []
        for node in self.nodes:
            if node['op'] != 'make_rotate_rshape' or node['node_id'] not in self.outputs:
                continue
            angle = (node.get('param_exprs') or {}).get('angle') or {}
            ref = angle.get('expr_id')
            source = expressions.get(ref, {})
            if ref == expression:
                sign = 1
            elif source.get('op') == 'neg' and source['args'] == [expression]:
                sign = -1
            else:
                continue
            axis = _unit(node['params'].get('axis') or (0., 0., 1.))
            i = max(range(3), key=lambda j: abs(axis[j]))
            if abs(axis[i]) < 1. - 1.e-10:
                return []
            out = self._first_output(node['node_id'])
            if out.get('kind') not in ('body', 'compound'):
                return []
            count = len(out['bodies']) if out['kind'] == 'compound' else 1
            for j in range(count):
                result.append((f"SimpleCAD_{node['node_id']}_{j+1}", 'Transform' + 'XYZ'[i], sign * axis[i]))
        return result

    def edit_rotation(self, target, before_deg, after_deg):
        name, prop, sign = target
        feature = self.model.FeatureByName(name)
        if feature is None or _maybe_call(feature.GetTypeName2) != 'MoveCopyBody':
            raise RuntimeError(f'Missing native rotation: {name}')
        feature = _solidworks_interface(feature, 'IFeature', self.actual_type_library)
        model = _solidworks_interface(self.model, 'IModelDoc2', self.actual_type_library)
        def access():
            data = _solidworks_interface(_maybe_call(feature.GetDefinition), 'IMoveCopyBodyFeatureData',
                                         self.actual_type_library)
            if not data.AccessSelections(model, None):
                raise RuntimeError(f'Cannot access rotation: {name}')
            return data
        data = access()
        try:
            old = float(getattr(data, prop))
            if abs(math.remainder(old - math.radians(before_deg * sign), math.tau)) > 1.e-7:
                raise ValueError(f'{name}.{prop}: expected {before_deg * sign} degrees, found {math.degrees(old)}')
            goal = math.radians(after_deg * sign)
            setattr(data, prop, goal)
            if not feature.ModifyDefinition(data, model, None):
                raise RuntimeError(f'Cannot modify rotation: {name}')
        except Exception:
            data.ReleaseSelectionAccess()
            raise
        self.model.ForceRebuild3(False)
        data = access()
        try:
            read = float(getattr(data, prop))
            if abs(math.remainder(read - goal, math.tau)) > 1.e-7:
                raise ValueError(f'Native rotation readback differs from {goal} radians')
            return math.degrees(read)
        finally:
            data.ReleaseSelectionAccess()

    _EQUATION_FIELDS = {
        'make_box_rsolid': {'depth': 'extrude', 'width': 'sketch', 'height': 'sketch'},
        'make_cylinder_rsolid': {'height': 'extrude', 'radius': 'sketch'},
        'make_cone_rsolid': {'height': 'sketch', 'bottom_radius': 'sketch', 'top_radius': 'sketch'},
        'make_sphere_rsolid': {'radius': 'sketch'},
        'make_extrude_rsolid': {'distance': 'extrude'},
        'make_fillet_rsolid': {'radius': 'fillet'},
        'make_chamfer_rsolid': {'distance': 'chamfer'},
        'make_shell_rsolid': {'thickness': 'shell'},
        'make_offset_rsolid': {'amount': 'offset'},
    }
    _NAMED_SKETCH_DIMENSIONS = {
        ('make_box_rsolid', 'width'): 'BoxWidth',
        ('make_box_rsolid', 'height'): 'BoxHeight',
        ('make_cylinder_rsolid', 'radius'): 'CylinderRadius',
        ('make_cone_rsolid', 'height'): 'ConeHeight',
        ('make_cone_rsolid', 'bottom_radius'): 'ConeBottomRadius',
        ('make_cone_rsolid', 'top_radius'): 'ConeTopRadius',
        ('make_sphere_rsolid', 'radius'): 'SphereRadius',
    }
    _LENGTH_TO_MM = {None: 1.0, 'mm': 1.0, 'cm': 10.0, 'm': 1000.0, 'in': 25.4}

    def _source_equation_dimensions(self, targets, values):
        dimensions = {}
        for name, named_dimension, actual, terms, offset in targets:
            expected_value = offset + sum(values[key] * coefficient for key, coefficient in terms.items())
            if expected_value <= 0 or not math.isclose(actual, expected_value, rel_tol=1e-8, abs_tol=1e-8):
                raise ValueError(f'{name} cannot be bound to the recorded length')
            expected_meters = _as_m(expected_value)
            if named_dimension:
                label = f'{named_dimension}@{name}'
                raw = self.model.Parameter(label)
                if raw is None:
                    raise ValueError(f'{label} is absent from the feature tree')
                dimension = _solidworks_interface(raw, 'IDimension', self.actual_type_library)
                if int(dimension.DrivenState) != 2 or not math.isclose(
                        float(dimension.SystemValue), expected_meters, rel_tol=1e-6, abs_tol=1e-10):
                    raise ValueError(f'{label} is not a driving dimension with the recorded value')
            else:
                feature = self.model.FeatureByName(name)
                if feature is None:
                    raise ValueError(f'{name} is absent from the feature tree')
                candidates = {}
                display = _maybe_call(feature.GetFirstDisplayDimension)
                for _ in range(64):
                    if display is None:
                        break
                    dimension = display.GetDimension2(0)
                    if (dimension is not None and int(_maybe_call(display.GetType)) != 3  # swAngularDimension
                            and math.isclose(float(dimension.SystemValue), expected_meters,
                                             rel_tol=1e-6, abs_tol=1e-10)):
                        candidates[str(dimension.Name)] = dimension
                    display = feature.GetNextDisplayDimension(display)
                if len(candidates) != 1:
                    raise ValueError(f'{name} has no unique native length dimension')
                short_name, dimension = next(iter(candidates.items()))
                label = f'{short_name}@{name}'
            entry = (dimension, expected_value, terms, offset)
            if dimensions.setdefault(label, entry)[1:] != entry[1:]:
                raise ValueError(f'{label} has conflicting source equations')
        return dimensions

    def _source_length_form(self, expr_id, expressions, cache):
        """Return the coefficients by variable and the constant term of a length expression."""
        if expr_id in cache:
            return cache[expr_id]
        expr = expressions.get(expr_id, {})
        kind = expr.get('kind')
        if kind == 'var' and expr.get('unit') in self._LENGTH_TO_MM:
            result = ({expr_id: 1.}, 0.)
        elif kind == 'const':
            result = ({}, float(expr['value']))
        else:
            args = [self._source_length_form(arg, expressions, cache) for arg in expr.get('args', ())]
            result = self._combine_length_forms(expr.get('op'), args)
        if result is not None and not all(math.isfinite(value) for value in (*result[0].values(), result[1])):
            result = None
        cache[expr_id] = result
        return result

    @staticmethod
    def _combine_length_forms(operator, args):
        if any(value is None for value in args):
            return None
        if operator == 'neg' and len(args) == 1:
            terms, offset = args[0]
            return {key: -value for key, value in terms.items()}, -offset
        if operator == 'sqrt' and len(args) == 1 and not args[0][0]:
            offset = args[0][1]
            if offset < 0.0:
                return None
            return {}, math.sqrt(offset)
        if len(args) != 2:
            return None
        (left, left_offset), (right, right_offset) = args
        if operator in {'add', 'sub'}:
            sign = 1. if operator == 'add' else -1.
            terms = {key: left.get(key, 0.) + sign * right.get(key, 0.) for key in left.keys() | right.keys()}
            offset = left_offset + sign * right_offset
        elif operator == 'mul' and (not left or not right):
            terms = ({key: value * right_offset for key, value in left.items()} if left else
                     {key: value * left_offset for key, value in right.items()})
            offset = left_offset * right_offset
        elif operator == 'div' and not right and right_offset:
            terms = {key: value / right_offset for key, value in left.items()}
            offset = left_offset / right_offset
        else:
            return None
        return {key: value for key, value in terms.items() if value}, offset

    @staticmethod
    def _source_length_formula(terms, offset, names):
        pieces = []
        for key, coefficient in sorted(terms.items()):
            magnitude = abs(coefficient)
            term = f'"{names[key]}"'
            if magnitude != 1.0:
                term = f'({term} * {magnitude:.16g})'
            pieces.append((coefficient, term))
        if offset:
            pieces.append((offset, f'{abs(offset):.16g}mm'))
        sign, first = pieces[0]
        formula = first if sign > 0 else f'-{first}'
        formula += ''.join(f' {"+" if sign > 0 else "-"} {term}' for sign, term in pieces[1:])
        return formula if MODEL_SCALE == 1.0 else f'({formula}) * {MODEL_SCALE:.16g}'

    @staticmethod
    def _source_equation_groups(bindings):
        by_variable = {}
        for index, (_, _, _, terms, _) in enumerate(bindings):
            for key in terms:
                by_variable.setdefault(key, set()).add(index)
        visited = set()
        for key in by_variable:
            if key in visited:
                continue
            group = set()
            indices = set()
            pending = [key]
            while pending:
                variable = pending.pop()
                if variable in group:
                    continue
                group.add(variable)
                for index in by_variable[variable] - indices:
                    indices.add(index)
                    pending.extend(bindings[index][3])
            visited.update(group)
            yield sorted(group), [bindings[index] for index in sorted(indices)]

    def _install_source_equations(self, dims, values, names):
        equations = _maybe_call(self.model.GetEquationMgr)
        statements = [f'"{name}" = {values[key]:.16g}mm' for key, name in names.items()]
        created = []
        try:
            for statement in statements:
                index = equations.Add2(-1, statement, False)
                if index < 0:
                    raise RuntimeError(f'SolidWorks rejected equation {statement}')
                created.append(index)
            _maybe_call(equations.EvaluateAll)
        except Exception:
            for index in reversed(created):
                equations.Delete(index)
            raise
        installed = {}
        rejected = {}
        for label, entry in dims.items():
            dimension, expected, terms, offset = entry
            statement = f'"{label}" = {self._source_length_formula(terms, offset, names)}'
            index = -1
            try:
                index = equations.Add2(-1, statement, False)
                if index < 0:
                    raise RuntimeError(f'SolidWorks rejected equation {statement}')
                _maybe_call(equations.EvaluateAll)
                if not math.isclose(float(dimension.SystemValue), _as_m(expected),
                                    rel_tol=1e-6, abs_tol=1e-10):
                    raise RuntimeError('SolidWorks equation changed the baseline dimension')
                installed[label] = entry
            except Exception as error:
                if index >= 0:
                    equations.Delete(index)
                    _maybe_call(equations.EvaluateAll)
                rejected[label] = str(error)
        return installed, rejected

    @staticmethod
    def _equation_refs(item):
        if isinstance(item, dict):
            if 'expr_id' in item:
                yield item['expr_id']
            else:
                for child in item.values():
                    yield from NativeEquationMixin._equation_refs(child)
        elif isinstance(item, list):
            for child in item:
                yield from NativeEquationMixin._equation_refs(child)

    def _persist_source_equations(self):
        expressions = (self.payload.get('expression_graph') or {}).get('nodes') or []
        variables = {item['expr_id']: item for item in expressions if item['kind'] == 'var'}
        dependencies = {}
        def source_variables(expr_id):
            if expr_id not in dependencies:
                expr = expression_by_id.get(expr_id, {})
                dependencies[expr_id] = ({expr_id} if expr_id in variables else
                                         set().union(*(source_variables(arg) for arg in expr.get('args', ()))))
            return dependencies[expr_id]

        expression_by_id = {item['expr_id']: item for item in expressions}
        bindings = []
        unsupported = {}
        length_forms = {}

        def additive_terms(expr_id):
            """Keep exact linear terms only when absent from the nonlinear remainder."""
            form = self._source_length_form(expr_id, expression_by_id, length_forms)
            if form is not None:
                return form[0], set()
            expr = expression_by_id[expr_id]
            if expr.get('op') not in ('add', 'sub'):
                return {}, source_variables(expr_id)
            left, right = (additive_terms(arg) for arg in expr['args'])
            excluded = left[1] | right[1]
            sign = 1 if expr['op'] == 'add' else -1
            terms = {k: left[0].get(k, 0.) + sign * right[0].get(k, 0.)
                     for k in (left[0].keys() | right[0].keys()) - excluded}
            return {k: v for k, v in terms.items() if v}, excluded

        def bind_length(binding, targets, field):
            expr_id = binding.get('expr_id') if isinstance(binding, dict) else None
            form = self._source_length_form(expr_id, expression_by_id, length_forms) if expr_id else None
            if expr_id and targets and form is None:
                terms, excluded = additive_terms(expr_id)
                if terms:
                    for key in excluded:
                        unsupported.setdefault(key, set()).add(field)
                    offset = targets[0][2] - sum(float(variables[k]['default']) *
                        self._LENGTH_TO_MM[variables[k].get('unit')] * v for k, v in terms.items())
                    form = terms, offset
            if form is not None and (targets or not form[0]):
                terms, offset = form
                if terms:
                    bindings.extend(
                        (name, dimension, actual * sign,
                         {key: value * sign for key, value in terms.items()}, offset * sign)
                        for name, dimension, actual, sign in targets
                    )
                return
            for reference in self._equation_refs(binding):
                for variable in source_variables(reference):
                    unsupported.setdefault(variable, set()).add(field)

        for node in self.nodes:
            node_id, op = node['node_id'], node['op']
            if node_id not in self.outputs or op.endswith('_rsketch'):
                continue
            routes = self._EQUATION_FIELDS.get(op, {})
            for field, binding in (node.get('param_exprs') or {}).items():
                if field in ('height', 'pitch') and op == 'make_helix_redge':
                    label = 'D3' if field == 'height' else 'D4'
                    targets = [(feature, label, node['params'][field], 1.)
                               for feature in self.helix_features.get(node_id, ())]
                    bind_length(binding, targets, f'{op}.{field}')
                    continue
                if (node_id, field) in self.position_dimensions:
                    continue
                if field == 'bottom_face_center' and op in ('make_box_rsolid', 'make_cylinder_rsolid') and isinstance(binding, list):
                    center = node['params'][field]
                    center_bindings = self.primitive_center_dimensions.get(node_id, {})
                    for index, ref in enumerate(binding):
                        targets = []
                        if index in center_bindings:
                            feature, label = center_bindings[index]
                            sign = -1 if center[index] < 0. else 1
                            targets.append((feature, label, center[index], sign))
                        bind_length(ref, targets, f'{op}.{field}[{index}]')
                    continue
                if field == 'sketch' and op in {'make_wire_from_sketch_rwire', 'make_face_from_sketch_rface'}:
                    mapped = self.sketch_constraint_dimensions.get(node_id, {})
                    sketch = node['params']['sketch']
                    driving_radii = {}
                    for index, item in enumerate(binding.get('constraints') or []):
                        if not item:
                            continue
                        constraint = sketch['constraints'][index]
                        targets = []
                        drivers = mapped.get(index, ()) if constraint['kind'] != 'angle' else ()
                        for label, sign in drivers:
                            dimension, feature = label.split('@', 1)
                            targets.append((feature, dimension, float(constraint['value']), sign))
                        value_binding = item.get('value')
                        if drivers and constraint['kind'] == 'radius' and value_binding:
                            target, = constraint['targets']
                            driving_radii[target['entity_id']] = value_binding
                        bind_length(value_binding, targets, f"{op}.constraint[{constraint['id']}]")
                        bind_length({key: value for key, value in item.items() if key != 'value'}, (),
                                    f"{op}.constraint[{constraint['id']}]")
                    geometry_dimensions = self.sketch_geometry_dimensions.get(node_id, {})
                    for entity, item in zip(sketch['entities'], binding.get('entities') or ()):
                        if not item:
                            continue
                        if entity['kind'] == 'point':
                            mapped = geometry_dimensions.get(entity['id'], {})
                            for coordinate in ('x', 'y'):
                                value_binding = item.get(coordinate)
                                if value_binding is None:
                                    continue
                                entry = mapped.get(coordinate, {})
                                if entry.get('covered'):
                                    target = entry.get('target')
                                    if target is not None:
                                        bind_length(
                                            value_binding, (target,),
                                            f"{op}.point[{entity['id']}].{coordinate}",
                                        )
                                    continue
                                bind_length(value_binding, (), f'{op}.sketch geometry')
                            remaining = {key: value for key, value in item.items() if key not in {'x', 'y'}}
                            bind_length(remaining, (), f'{op}.sketch geometry')
                            continue
                        remaining = dict(item)
                        if entity['kind'] == 'circle' and 'radius' in remaining:
                            radius_binding = remaining.pop('radius')
                            # The seed and the explicit driving radius can carry the same expression.
                            if radius_binding != driving_radii.get(entity['id']):
                                targets = geometry_dimensions.get(entity['id'], {}).get('radius', ())
                                bind_length(radius_binding, targets, f"{op}.circle[{entity['id']}].radius")
                        bind_length(remaining, (), f'{op}.sketch geometry')
                    bind_length({key: value for key, value in binding.items() if key not in {'constraints', 'entities'}}, (),
                                f'{op}.sketch geometry')
                    continue
                if op == 'make_translate_rshape' and field == 'vector':
                    vector = node['params'][field]
                    source_bodies = self._bodies_from_value(
                        self._referenced_output(node['inputs'][0])
                    )
                    for axis, value_binding in enumerate(binding):
                        value = float(vector[axis])
                        if abs(value) <= 1e-12:
                            continue
                        sign = -1.0 if value < 0.0 else 1.0
                        targets = [
                            (
                                f'SimpleCAD_{node_id}_{body_index + 1}',
                                f'D{axis + 1}',
                                value,
                                sign,
                            )
                            for body_index, _body in enumerate(source_bodies)
                        ]
                        bind_length(
                            value_binding,
                            targets,
                            f'{op}.vector[{axis}]',
                        )
                    continue
                role = routes.get(field)
                targets = []
                if role:
                    feature = f'SimpleCADSketch_{node_id}' if role == 'sketch' else f'SimpleCAD_{node_id}_{role}'
                    value = float(node['params'][field])
                    sign = -1 if role == 'offset' and value < 0. else 1
                    # The display list of a boss includes its absorbed sketch dimensions.
                    label = 'D1' if role == 'extrude' else self._NAMED_SKETCH_DIMENSIONS.get((op, field))
                    targets.append((feature, label, value, sign))
                bind_length(binding, targets, f'{op}.{field}')
        for positions in self.position_dimensions.values():
            for binding, target in positions:
                bind_length(binding, [target], 'profile position')
        owned_dimensions = set()
        for group, targets in self._source_equation_groups(bindings):
            values = {}
            names = {}
            for key in group:
                parameter = variables[key]
                values[key] = float(parameter['default']) * self._LENGTH_TO_MM[parameter.get('unit')]
                readable = ''.join(char if char.isascii() and char.isalnum() else '_'
                                   for char in parameter['name'])[:40]
                names[key] = f'SimpleCAD_{readable}_{key[-12:]}'
            dims = {}
            failed_targets = {}
            for target in targets:
                name, _, _, terms, _ = target
                try:
                    candidate = self._source_equation_dimensions([target], values)
                    conflict = owned_dimensions & candidate.keys()
                    if conflict:
                        raise ValueError(
                            'A native dimension is already bound to other source parameters: '
                            + ', '.join(sorted(conflict))
                        )
                    dims.update(candidate)
                except Exception as error:
                    failed_targets[name] = str(error)
                    for key in terms:
                        unsupported.setdefault(key, set()).add(f'native dimension {name}: {error}')
            if not dims:
                reason = '; '.join(f'{name}: {error}' for name, error in failed_targets.items())
                if not reason:
                    reason = 'No independent driving dimension was available for the source variable'
                for key in group:
                    self.source_equation_limits[key] = reason
                    self._mark_degraded(names[key], f'global variable equation was not retained: {reason}')
                continue
            try:
                installed, rejected = self._install_source_equations(dims, values, names)
            except Exception as error:
                for key in group:
                    self.source_equation_limits[key] = str(error)
                    self._mark_degraded(names[key], f'global variable equation was not retained: {error}')
                continue
            owned_dimensions.update(installed)
            for label, error in rejected.items():
                failed_targets[label] = error
                for _, _, terms, _ in (dims[label],):
                    for key in terms:
                        unsupported.setdefault(key, set()).add(f'native equation {label}: {error}')
            for key in group:
                forms = {
                    label: [terms[key], offset + sum(values[other] * factor
                                                    for other, factor in terms.items() if other != key)]
                    for label, (_, _, terms, offset) in installed.items() if key in terms
                }
                if forms:
                    self.source_equations[key] = {
                        'name': names[key],
                        'dimensions': sorted(forms),
                        'length_form_by_dimension': forms,
                    }
                failures = [f'{label}: {error}' for label, error in failed_targets.items()]
                if failures:
                    reason = 'Some consumers could not be bound: ' + '; '.join(failures[:5])
                    self.source_equation_limits[key] = reason
                    self._mark_degraded(names[key], reason)

        for expr_id, fields in unsupported.items():
            if expr_id in self.source_equations:
                reason = (
                    'Native dimensions are linked, but some sketch geometry inputs '
                    'remain unbound: ' + ', '.join(sorted(fields)[:5])
                )
            else:
                reason = 'No native equation for ' + ', '.join(sorted(fields)[:5])
            self.source_equation_limits[expr_id] = reason
            if any(field.startswith(('make_wire_from_sketch_rwire.', 'make_face_from_sketch_rface.'))
                   for field in fields):
                self._mark_degraded(variables[expr_id]['name'], reason)
