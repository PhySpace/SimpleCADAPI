"""Create reference geometry and preserve links from source workplanes to sketches."""


class DatumRuntimeMixin:
    def _native_datum_point(self, coordinates, name):
        before = {self._feature_identity(item) for item in self._features({'3DProfileFeature'})}
        self._clear_selection()
        manager = self.model.SketchManager
        manager.Insert3DSketch(True)
        try:
            if manager.ActiveSketch is None:
                raise RuntimeError(f'Could not start a sketch for {name}')
            manager.AddToDB = True
            point = manager.CreatePoint(*_pt_m(coordinates))
            if point is None:
                raise RuntimeError(f'SolidWorks could not create point {name}')
        finally:
            manager.AddToDB = False
            manager.Insert3DSketch(True)
            self._clear_selection()
        feature, = [item for item in self._features({'3DProfileFeature'})
                    if self._feature_identity(item) not in before]
        feature.Name = name
        return point, feature

    def _ref_plane(self, references, name):
        before = {self._feature_identity(item) for item in self._features({'RefPlane'})}
        self._clear_selection()
        args = []
        try:
            for index, (reference, constraint, value) in enumerate(references):
                if not self._select_at_mark(reference, index, append=index > 0):
                    raise RuntimeError(f'Cannot select reference {index + 1} for {name}')
                args.extend((constraint, value))
            args.extend([0, 0.] * (3 - len(references)))
            result = self.model.FeatureManager.InsertRefPlane(*args)
        finally:
            self._clear_selection()
        planes = [item for item in self._features({'RefPlane'}) if self._feature_identity(item) not in before]
        if result is None or len(planes) != 1:
            raise SimpleCADUnsupportedOpError(f'SolidWorks could not create native workplane {name}')
        plane, = planes
        status, warning = _feature_error_status(plane)
        if status and not warning:
            raise RuntimeError(f'SolidWorks workplane {name} failed with feature error {status}')
        plane.Name = name
        return plane

    def _reference_point(self, source, name, *, fraction=None):
        self._clear_selection()
        try:
            if not self._select_at_mark(source, 0, append=False):
                raise RuntimeError(f'Could not select the support of reference point {name}')
            if fraction is None:
                raw = self.model.FeatureManager.InsertReferencePoint(7, 0, 0., 1)
            else:
                raw = self.model.FeatureManager.InsertReferencePoint(2, 1, 100. * fraction, 1)
        finally:
            self._clear_selection()
        if isinstance(raw, (list, tuple)):
            raw, = raw
        if raw is None:
            raise SimpleCADUnsupportedOpError(f'SolidWorks native Reference Point failed for {name}')
        raw.Name = name
        return raw

    def _native_reference_curve(self, value, name):
        if value.get('native_boundary') is not None:
            sketch = value['native_boundary']
        elif value.get('input') is not None and value['kind'] == 'edge':
            source = self._referenced_output(value['source_ref'])
            if source['kind'] == 'surface_body':
                bodies = [source['body']]
            elif source.get('kind') == 'wire':
                selected = self._selected_wire_edge_payload(value, name)
                sketch = self._create_3d_path_sketch(
                    {'kind': 'edge', **selected}, name,
                )
                segments = self._sketch_segments(sketch)
                if len(segments) != 1:
                    raise SimpleCADUnsupportedOpError(
                        f'{name} requires one native curve segment from its wire input'
                    )
                return segments[0]
            else:
                bodies = self._bodies_from_value(source)
            candidates = [(edge, self._edge_signature(edge)) for body in bodies for edge in self._body_edges(body)]
            return _best_by_geometry(candidates, value['params'], name)
        else:
            sketch = self._create_3d_path_sketch(value, name)
        segments = self._sketch_segments(sketch)
        if len(segments) != 1:
            raise SimpleCADUnsupportedOpError(f'{name} requires one native curve segment for an exact station')
        return segments[0]

    def _selected_wire_edge_payload(self, value, name):
        source = self._referenced_output(value['source_ref'])
        if source.get('kind') != 'wire':
            raise SimpleCADUnsupportedOpError(f'{name} does not reference a source wire')
        candidates = []
        for edge_value in source.get('edges') or ():
            if edge_value.get('kind') != 'edge':
                continue
            points = [point for point in self._edge_points_payload(edge_value)
                      if isinstance(point, (list, tuple)) and len(point) == 3]
            if len(points) < 2:
                continue
            bounds = {
                side: tuple((min if side == 'min' else max)(
                    float(point[axis]) for point in points
                ) for axis in range(3))
                for side in ('min', 'max')
            }
            candidates.append((edge_value, {
                'kind': 'edge',
                'geom_type': {
                    'line': 'LINE', 'spline': 'BSPLINE',
                    'three_point_arc': 'CIRCLE', 'angle_arc': 'CIRCLE',
                    'circle': 'CIRCLE', 'ellipse': 'ELLIPSE',
                }.get(edge_value.get('type'), ''),
                'start': tuple(float(coordinate) for coordinate in points[0]),
                'end': tuple(float(coordinate) for coordinate in points[-1]),
                'center': _bbox_center(bounds),
                'bbox': bounds,
            }))
        if not candidates:
            raise SimpleCADUnsupportedOpError(f'{name} cannot resolve a curve from its source wire')
        selector = value['params'].get('geo_selector') or value['params']
        return _best_by_geometry(candidates, selector, name)

    def _workplane_feature(self, op, refs, params, node_id):
        name = f'SimpleCAD_{node_id}_plane'
        frame = params['frame']
        origin = _v3(frame['origin'])
        axes = (_unit(frame['x_axis']), _unit(frame['y_axis']))
        normal = _unit(_cross(*axes))
        context = params.get('_feature_context') or {}
        origin_reference = None
        if op == 'make_workplane_rworkplane':
            plane = self._point_datum_plane(origin, normal, name, axes=axes)
        elif op == 'make_workplane_from_points_rworkplane':
            points = []
            for key in ('a', 'b', 'c'):
                value = params[key]
                if isinstance(value, dict):
                    point = self._referenced_output(refs[int(value['input'])])['point']
                else:
                    point, _ = self._native_datum_point(_surface_point(value, context), f'{name}_{key}')
                points.append((point, 4, 0.))
            plane = self._ref_plane(points, name)
            origin_reference = points[0][0]
        elif op == 'make_workplane_from_face_rworkplane':
            face = self._surface_support_face(refs[0])
            if face is None:
                raise SimpleCADUnsupportedOpError(f'{name} requires a live planar support face')
            offset = float(params.get('offset') or 0.)
            face_normal = _v3(_maybe_call(face.Normal))
            signed = offset * _dot(normal, _unit(face_normal))
            constraint = 4 if abs(signed) < 1e-12 else 8 | (256 if signed < 0. else 0)
            plane = self._ref_plane([(face, constraint, _as_m(abs(signed)))], name)
            if params.get('x_edge') is not None:
                self._mark_degraded(name, 'Workplane follows its support face; the in-plane X edge sets the initial sketch frame')
        elif op == 'make_workplane_midplane_rworkplane':
            faces = [self._surface_support_face(ref) for ref in refs]
            if len(faces) != 2 or any(face is None for face in faces):
                raise SimpleCADUnsupportedOpError(f'{name} requires two live planar faces')
            plane = self._ref_plane([(face, 128, 0.) for face in faces], name)
        elif op == 'make_workplane_from_axis_rworkplane':
            value = self._referenced_output(refs[0])
            axis = self._native_reference_curve(value, f'{name}_axis')
            if len(refs) > 1:
                base = self._surface_support_face(refs[1])
                if base is None:
                    raise SimpleCADUnsupportedOpError(f'{name} requires a live planar support face')
            else:
                direction = _rotate_direction_payload(normal, axes[0], -float(params['angle']))
                base = self._fixed_datum_plane(origin, direction, f'{name}_base')
            angle = float(params['angle'])
            plane = self._ref_plane([(base, 16 | (256 if angle < 0. else 0), math.radians(abs(angle))),
                                     (axis, 4, 0.)], name)
        elif op == 'make_workplane_normal_to_curve_rworkplane':
            curve = self._native_reference_curve(self._referenced_output(refs[0]), f'{name}_curve')
            point = self._reference_point(curve, f'{name}_station', fraction=float(params['at']))
            plane = self._ref_plane([(curve, 2, 0.), (point, 4, 0.)], name)
        else:
            current = params['base']
            base_x, base_y = (_unit(current['x_axis']), _unit(current['y_axis']))
            base_normal = _cross(base_x, base_y)
            base = (self._referenced_output(refs[0])['datum_feature'] if refs else
                    self._fixed_datum_plane(_v3(current['origin']), base_normal, f'{name}_base',
                                            axes=(base_x, base_y)))
            distance = _dot(_sub(origin, _v3(current['origin'])),
                            self._reference_plane_normal(base) or base_normal)
            constraint = 4 if abs(distance) < 1e-12 else 8 | (256 if distance < 0. else 0)
            rotations = [float(params['rx']), float(params['ry'])]
            plane = self._ref_plane([(base, constraint, _as_m(abs(distance)))],
                                    f'{name}_offset' if any(rotations) else name)
            directions = [base_x, base_y]
            for index, angle in enumerate(rotations):
                if abs(angle) <= 1e-12:
                    continue
                axis = directions[index]
                edge = {'kind': 'edge', 'type': 'line', 'start': origin,
                        'end': _add(origin, _mul(axis, 10.)), 'workplane': plane}
                sketch, *_ = self._create_profile_sketch(edge, base_normal, f'{name}_axis_{index}')
                line, = self._sketch_segments(sketch)
                origin_reference = _maybe_call(line.GetStartPoint2)
                plane = self._ref_plane([(plane, 16 | (256 if angle < 0. else 0), math.radians(abs(angle))),
                                         (line, 4, 0.)], f'{name}_turn_{index}')
                directions = [_rotate_direction_payload(item, axis, angle) for item in directions]
                base_normal = _unit(_cross(*directions))
            plane.Name = name
        return {'kind': 'workplane', 'datum_feature': plane, 'frame': frame, 'origin_reference': origin_reference}
