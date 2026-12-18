"""SolidWorks feature builders that retain the source body's dependencies."""


class AdvancedFeatureRuntimeMixin:
    def _multisection_sweep(self, refs, params, node_id):
        values = [self._referenced_output(ref) for ref in refs]
        count = int(params['profile_count'])
        wire_binormal = bool(params.get('binormal_is_wire'))
        if len(values) != count + 1 + wire_binormal:
            raise RuntimeError('Multi-section sweep requires the path and every recorded profile')
        profiles, path = values[:count], values[count]

        def straight_direction(wire):
            edges = wire.get('edges') or ()
            if len(edges) == 1 and edges[0].get('type') == 'line':
                return _unit(_sub(edges[0]['end'], edges[0]['start']))
            return None

        direction = straight_direction(path)
        vector = params.get('binormal')
        if wire_binormal or vector is not None:
            if wire_binormal:
                auxiliary = straight_direction(values[-1])
                supported = (direction is not None and auxiliary is not None
                             and _norm(_cross(direction, auxiliary)) <= 1e-8)
            else:
                binormal = _surface_vector(vector, params.get('_feature_context') or {})
                supported = direction is not None and _norm(_cross(direction, _unit(binormal))) > 1e-8
            if not supported:
                raise SimpleCADUnsupportedOpError('SolidWorks centerline Loft cannot apply this sweep binormal to its path')
            self._mark_degraded(node_id, 'Straight centerline Loft keeps section and path references; the binormal has no native edit control')
        elif direction is None:
            self._mark_degraded(node_id, 'Centerline Loft keeps section and path references with SolidWorks curve orientation')
        centerline = path.get('native_boundary') or self._create_3d_path_sketch(
            path, f'SimpleCADSketch_{node_id}_centerline',
        )
        return self._loft_profiles(profiles, {'_centerline': centerline, 'profile_count': count}, node_id)

    def _point_datum_plane(self, origin, normal, name, *, axes=None):
        x_axis, y_axis = axes or _plane_axes(normal)
        points = [origin, _add(origin, _mul(x_axis, 10.)), _add(origin, _mul(y_axis, 10.))]
        refs = [self._native_datum_point(p, f'{name}_{label}')[0]
                for p, label in zip(points, ('origin', 'x', 'y'))]
        return self._ref_plane([(point, 4, 0.) for point in refs], name)

    def _fixed_datum_plane(self, origin, normal, name, *, axes=None):
        x_axis, y_axis = axes or _plane_axes(normal)
        coordinates = [_surface_doubles(_pt_m(point)) for point in
                       (origin, _add(origin, _mul(x_axis, 10.)), _add(origin, _mul(y_axis, 10.)))]
        before = {self._feature_identity(feature) for feature in self._features({'RefPlane'})}
        self._clear_selection()
        result = self.model.CreatePlaneFixed2(*coordinates, False)
        planes = [feature for feature in self._features({'RefPlane'})
                  if self._feature_identity(feature) not in before]
        if result is None or len(planes) != 1:
            raise RuntimeError(f'SolidWorks could not create datum plane {name}')
        feature, = planes
        feature.Name = name
        return feature

    def _mirror_body_feature(self, body, origin, normal, name):
        probe = self._copy_temp_body(body)
        self._apply_transform_to_temp_body(probe, _mirror_matrix(origin, normal))
        expected = self._box_from_entity(probe)
        before = self._body_names()
        plane = self._point_datum_plane(_v3(origin), _unit(normal), f'{name}_mirror_plane')
        self._clear_selection()
        try:
            if not self._select_entity(plane, mark=1):
                raise RuntimeError(f'Could not select mirror plane for {name}')
            if not self._select_solid_body(body, append=True, mark=256):
                raise RuntimeError(f'Could not select body to mirror for {name}')
            feature = self.model.FeatureManager.InsertMirrorFeature2(True, False, False, False, 2)
        finally:
            self._clear_selection()
        if feature is None:
            raise SimpleCADUnsupportedOpError(f'SolidWorks rejected native body Mirror {name}')
        feature.Name = name
        return self._capture_new_body(before, feature, expected_bbox=expected)

    def _rotate_about_direction(self, body, axis, degrees, origin, name):
        # Align the source axis with world Z, rotate about it and restore the frame.
        azimuth = math.degrees(math.atan2(axis[1], axis[0]))
        inclination = math.degrees(math.atan2(math.hypot(*axis[:2]), axis[2]))
        z, y = (0., 0., 1.), (0., 1., 0.)
        steps = [
            (z, -azimuth, '_axis_azimuth'), (y, -inclination, '_axis_inclination'),
            (z, float(degrees), '_angle'),
            (y, inclination, '_restore_inclination'), (z, azimuth, ''),
        ]
        nonzero = [(direction, angle, suffix) for direction, angle, suffix in steps if abs(angle) > 1e-12]
        for index, (direction, angle, suffix) in enumerate(nonzero):
            feature_name = name if index == len(nonzero) - 1 else name + suffix
            body = self._rotate_body_feature(body, direction, angle, origin, feature_name, require_native=True)
        return body

    def _affine_body(self, body, factors, name):
        origin = (0., 0., 0.)
        axes = ((1., 0., 0.), (0., 1., 0.), (0., 0., 1.))
        for phase in ('before', 'after'):
            for index, (axis, angle) in enumerate(zip(axes, factors[phase], strict=True)):
                if abs(angle) > 1e-10:
                    body = self._rotate_body_feature(body, axis, angle, origin,
                                                     f'{name}_{phase}_{index + 1}', require_native=True)
            if phase == 'before':
                scales = factors['scale']
                for index, (axis, scale) in enumerate(zip(axes, scales, strict=True)):
                    if scale < 0.:
                        body = self._mirror_body_feature(body, origin, axis, f'{name}_reflect_{index + 1}')
                if any(abs(abs(scale) - 1.) > 1e-12 for scale in scales):
                    body = self._scale_body_feature(
                        body, {'factors': [abs(scale) for scale in scales], 'center': origin},
                        name.removeprefix('SimpleCAD_'),
                    )
        return self._transform_body_feature(body, _translation_matrix(factors['translation']),
                                            name, require_native=True)

    def _select_at_mark(self, entity, mark, *, append):
        data = _maybe_call(self.model.SelectionManager.CreateSelectData)
        data.Mark = mark
        try:
            return bool(entity.Select4(append, data))
        except AttributeError:
            return self._select_entity(entity, append=append, mark=mark)

    def _draft_body(self, refs, params, node_id):
        source = self._body_from_value(self._referenced_output(refs[0]))
        angle = float(params['angle'])
        if abs(angle) < 1e-12:
            return source
        context = params.get('_feature_context') or {}
        origin = _surface_point(params['plane_origin'], context)
        normal = _unit(_surface_vector(params['plane_normal'], context))
        name = f'SimpleCAD_{node_id}_draft'
        copy = self._transform_body_feature(source, _identity_matrix(), f'{name}_input', require_native=True)
        before = self._body_names() - {self._body_name(copy)}
        signatures = [(face, self._face_signature(face)) for face in self._body_faces(copy)]
        selectors = [self._referenced_output(ref)['params'] for ref in refs[1:]
                     if self._referenced_output(ref).get('kind') == 'face']
        if len(selectors) != int(params['selected_face_count']):
            raise SimpleCADUnsupportedOpError('SolidWorks Draft requires a recorded reference for each selected face')
        faces = [_best_by_geometry(signatures, selector, f'{name} face') for selector in selectors]
        plane = self._point_datum_plane(origin, normal, f'{name}_neutral')
        plane_normal = self._reference_plane_normal(plane)
        if plane_normal is None:
            raise RuntimeError('Could not read the direction of the draft neutral plane')
        self._clear_selection()
        try:
            if not self._select_entity(plane, mark=1):
                raise RuntimeError('Could not select the draft neutral plane')
            for face in faces:
                if not self._select_at_mark(face, 2, append=True):
                    raise RuntimeError('Could not select a face for native Draft')
            reverse = (angle < 0.) != (_dot(normal, plane_normal) < 0.)
            feature = self.model.FeatureManager.InsertMultiFaceDraft(
                math.radians(abs(angle)), reverse, False, 0, False, False,
            )
        finally:
            self._clear_selection()
        if feature is None:
            raise SimpleCADUnsupportedOpError(f'SolidWorks could not create native Draft {name}')
        feature.Name = name
        return self._capture_new_body(before, feature)

    def _referenced_faces_on_body(self, body, refs, count, name):
        selectors = [value['params'] for ref in refs
                     if (value := self._referenced_output(ref)).get('kind') == 'face' and 'params' in value]
        if len(selectors) != count:
            raise SimpleCADUnsupportedOpError(f'{name} requires all selected faces to have recorded references')
        candidates = [(face, self._face_signature(face)) for face in self._body_faces(body)]
        return [_best_by_geometry(candidates, selector, f'{name} face') for selector in selectors]

    def _offset_solid(self, refs, params, node_id):
        source = self._body_from_value(self._referenced_output(refs[0]))
        name = f'SimpleCAD_{node_id}_offset'
        amount = float(params['amount'])
        opening_count = int(params['removed_face_count'])
        source_faces = self._body_faces(source)
        round_offset = params['kind'] == 'ARC' and amount > 0. and len(source_faces) > 1
        if round_offset:
            bounds = self._box_from_entity(source)
            box_volume = math.prod(upper - lower for lower, upper in zip(bounds['min'], bounds['max']))
            cuboid = (len(source_faces) == 6 and
                      all(self._face_signature(face)['geom_type'] == 'PLANE' for face in source_faces) and
                      math.isclose(self._body_volume(source), box_volume, rel_tol=1e-7))
            if opening_count or not cuboid:
                raise SimpleCADUnsupportedOpError(
                    'Outward ARC offsets currently require a closed rectangular box aligned with the document axes'
                )
        copied = self._transform_body_feature(source, _identity_matrix(), f'{name}_input', require_native=True)
        before = self._body_names() - {self._body_name(copied)}
        faces = (self._referenced_faces_on_body(copied, refs[1:], opening_count, name) if opening_count
                 else self._body_faces(copied))
        self._clear_selection()
        try:
            for index, face in enumerate(faces):
                if not self._select_at_mark(face, 1, append=index > 0):
                    raise RuntimeError(f'Could not select offset face {index + 1} for {name}')
            if opening_count:
                existing = {self._feature_identity(item) for item in self._features({'Shell'})}
                self.model.InsertFeatureShell(_as_m(abs(amount)), amount > 0.)
                features = [item for item in self._features({'Shell'}) if self._feature_identity(item) not in existing]
                feature = features[0] if len(features) == 1 else None
            else:
                feature = self.model.FeatureManager.InsertMoveFace3(
                    0, amount < 0., 0., _as_m(abs(amount)), None, None, 0, 0.,
                )
        finally:
            self._clear_selection()
        if feature is None:
            raise SimpleCADUnsupportedOpError(f'SolidWorks rejected {name} with amount {amount}')
        feature.Name = name
        result = self._capture_new_body(before, feature)
        return self._round_box_offset(result, name, amount) if round_offset else result

    def _round_box_offset(self, expanded, offset_name, amount):
        name = f'{offset_name}_round'
        before = self._body_names() - {self._body_name(expanded)}
        edges = self._body_edges(expanded)
        if len(edges) != 12:
            raise RuntimeError(f'Expanded rectangular box for {name} has {len(edges)} edges')
        self._clear_selection()
        try:
            for index, edge in enumerate(edges):
                if not self._select_at_mark(edge, 1, append=index > 0):
                    raise RuntimeError(f'Could not select edge {index + 1} for {name}')
            feature = self.model.FeatureManager.FeatureFillet(2, _as_m(amount), 0, 0, None, None, None)
        finally:
            self._clear_selection()
        if feature is None:
            raise SimpleCADUnsupportedOpError(f'SolidWorks did not create the rolling-ball fillet {name}')
        feature.Name = name
        body = self._capture_new_body(before, feature)
        amount_form = {'amount': 1.}
        dimensions = self._source_equation_dimensions([
            (offset_name, None, amount, amount_form, 0.),
            (name, None, amount, amount_form, 0.),
        ], {'amount': amount})
        offset, fillet = dimensions
        equations = _maybe_call(self.model.GetEquationMgr)
        equation = f'"{fillet}" = "{offset}"'
        if equations.Add2(-1, equation, False) < 0:
            raise RuntimeError(f'SolidWorks could not link the rounding radius to {offset}')
        _maybe_call(equations.EvaluateAll)
        if not math.isclose(float(dimensions[fillet][0].SystemValue), _as_m(amount), rel_tol=1e-7):
            raise RuntimeError(f'The rolling-ball radius of {name} did not follow the offset')
        return body

    def _inset_face(self, refs, params, node_id):
        source = self._body_from_value(self._referenced_output(refs[0]))
        name = f'SimpleCAD_{node_id}_inset'
        copied = self._transform_body_feature(source, _identity_matrix(), f'{name}_input', require_native=True)
        before = self._body_names() - {self._body_name(copied)}
        face, = self._referenced_faces_on_body(copied, refs[1:], 1, name)
        faces = {self._feature_identity(feature) for feature in self._features({'ProfileFeature'})}
        self._clear_selection()
        manager = self.model.SketchManager
        if not self._select_at_mark(face, 0, append=False):
            raise RuntimeError(f'Could not select the planar inset support for {name}')
        manager.InsertSketch(True)
        try:
            if manager.ActiveSketch is None:
                raise RuntimeError('Could not enter an inset sketch supported by the selected face')
            self._clear_selection()
            if not self._select_at_mark(face, 0, append=False):
                raise RuntimeError('Could not select the face boundary for sketch offset')
            if not self.model.SketchOffsetEntities2(-_as_m(params['distance']), False, False):
                raise SimpleCADUnsupportedOpError('SolidWorks rejected a native offset of the selected face boundary')
        finally:
            manager.InsertSketch(True)
            self._clear_selection()
        sketch, = [item for item in self._features({'ProfileFeature'}) if self._feature_identity(item) not in faces]
        sketch.Name = f'SimpleCADSketch_{node_id}_inset'
        features = {self._feature_identity(feature) for feature in self._features()}
        try:
            if not self._select_entity(sketch, mark=4) or not self._select_at_mark(face, 1, append=True):
                raise RuntimeError('Could not select the sketch and face for the inset split')
            self.model.InsertSplitLineProject(0, 0)
        finally:
            self._clear_selection()
        new_features = [item for item in self._features() if self._feature_identity(item) not in features]
        if len(new_features) != 1:
            raise SimpleCADUnsupportedOpError('SolidWorks could not project the inset loop as a native split line')
        feature, = new_features
        feature.Name = name
        return self._capture_new_body(before, feature)

    def _twisted_sweep(self, profile, params, node_id):
        context = params.get('_feature_context') or {}
        axis = _unit(_surface_vector(params['axis'], context))
        origin = _surface_point(params['origin'], context)
        normal = self._profile_normal(profile)
        points = self._profile_points(profile)
        projection = _dot(normal, axis)
        if not points or abs(abs(projection) - 1.) > 1e-7:
            raise SimpleCADUnsupportedOpError('Native twisted sweep requires a section normal to its axis')
        start = _add(origin, _mul(axis, _dot(_sub(points[0], origin), normal) / projection))
        distance = float(params['distance'])
        angle = float(params['twist_angle'])
        if abs(angle) < 1e-12:
            return self._extrude_profile(profile, {'direction': axis, 'distance': distance}, node_id)
        before = self._body_names()
        section, *_ = self._create_profile_sketch(
            profile, normal, f'SimpleCADSketch_{node_id}_profile', use_profile_offset=True,
        )
        path = self._create_3d_path_sketch({
            'kind': 'edge', 'type': 'line', 'start': start, 'end': _add(start, _mul(axis, distance)),
        }, f'SimpleCADSketch_{node_id}_path')
        manager = self.model.FeatureManager
        self._clear_selection()
        try:
            if not self._select_entity(section, mark=1) or not self._select_entity(path, append=True, mark=4):
                raise RuntimeError('SolidWorks could not select the twisted sweep profile and path')
            feature = manager.InsertProtrusionSwept4(
                False, False, 8, False, False, 0, 0, False,
                0., 0., 0, 0, False, False, True, math.radians(abs(angle)),
                True, False, 0., 0,
            )
        finally:
            self._clear_selection()
        if feature is None:
            raise SimpleCADUnsupportedOpError('SolidWorks rejected the native twist and path settings')
        if angle < 0.:
            feature = _solidworks_interface(feature, 'IFeature', self.actual_type_library)
            model = _solidworks_interface(self.model, 'IModelDoc2', self.actual_type_library)
            definition = _solidworks_interface(_maybe_call(feature.GetDefinition), 'ISweepFeatureData',
                                               self.actual_type_library)
            if not definition.AccessSelections(model, None):
                raise RuntimeError('Could not access the native twist direction')
            modified = False
            try:
                definition.D1ReverseTwistDir = True
                modified = bool(feature.ModifyDefinition(definition, model, None))
                if not modified:
                    raise RuntimeError('SolidWorks rejected the reverse twist direction')
            finally:
                if not modified:
                    definition.ReleaseSelectionAccess()
        feature.Name = f'SimpleCAD_{node_id}_twisted_sweep'
        return self._capture_new_body(before, feature)
