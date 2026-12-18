"""SolidWorks runtime fragment: FeatureRuntimeMixin."""


class FeatureRuntimeMixin:
    def _modeler(self):
        # The SolidWorks application object does not expose type information to
        # late-bound pywin32 clients, so GetModeler is unavailable by name even
        # though it is part of ISldWorks. DISP ID 34 is the documented
        # ISldWorks::GetModeler entry in the installed type library.
        raw_modeler = self.sw._oleobj_.InvokeTypes(
            34,
            0,
            pythoncom.DISPATCH_METHOD,
            (pythoncom.VT_DISPATCH, 0),
            (),
        )
        if raw_modeler is None:
            raise RuntimeError('SolidWorks did not provide the geometry modeler')
        return win32com.client.Dispatch(
            raw_modeler,
            resultCLSID='{83A33D73-27C5-11CE-BFD4-00400513BB57}',
        )

    def _create_loft_temp_body(self, sketches, args, *, use_legacy=True):
        modeler = self._modeler()
        # CreateLoftBody consumes the currently selected section sketches and
        # is available on older SolidWorks versions where the FeatureManager
        # loft signatures return None for the same selection.
        raw_body = None
        if use_legacy:
            raw_body = modeler._oleobj_.InvokeTypes(
                115,
                0,
                pythoncom.DISPATCH_METHOD,
                (pythoncom.VT_DISPATCH, 0),
                (
                    (pythoncom.VT_DISPATCH, pythoncom.PARAMFLAG_FIN),
                    (pythoncom.VT_BOOL, pythoncom.PARAMFLAG_FIN),
                    (pythoncom.VT_BOOL, pythoncom.PARAMFLAG_FIN),
                    (pythoncom.VT_BOOL, pythoncom.PARAMFLAG_FIN),
                    (pythoncom.VT_BOOL, pythoncom.PARAMFLAG_FIN),
                    (pythoncom.VT_R8, pythoncom.PARAMFLAG_FIN),
                    (pythoncom.VT_I2, pythoncom.PARAMFLAG_FIN),
                    (pythoncom.VT_I2, pythoncom.PARAMFLAG_FIN),
                ),
                self.model,
                False,
                False,
                False,
                True,
                1.0,
                0,
                0,
            )
        if raw_body is not None:
            return win32com.client.Dispatch(raw_body)
        raw_body = modeler._oleobj_.InvokeTypes(
            122,
            0,
            pythoncom.DISPATCH_METHOD,
            (pythoncom.VT_DISPATCH, 0),
            (
                (pythoncom.VT_DISPATCH, pythoncom.PARAMFLAG_FIN),
                (pythoncom.VT_VARIANT, pythoncom.PARAMFLAG_FIN),
                (pythoncom.VT_VARIANT, pythoncom.PARAMFLAG_FIN),
                (pythoncom.VT_DISPATCH, pythoncom.PARAMFLAG_FIN),
                (pythoncom.VT_BOOL, pythoncom.PARAMFLAG_FIN),
                (pythoncom.VT_I4, pythoncom.PARAMFLAG_FIN),
                (pythoncom.VT_R8, pythoncom.PARAMFLAG_FIN),
                (pythoncom.VT_R8, pythoncom.PARAMFLAG_FIN),
                (pythoncom.VT_BOOL, pythoncom.PARAMFLAG_FIN),
                (pythoncom.VT_BOOL, pythoncom.PARAMFLAG_FIN),
                (pythoncom.VT_BOOL, pythoncom.PARAMFLAG_FIN),
                (pythoncom.VT_BOOL, pythoncom.PARAMFLAG_FIN),
                (pythoncom.VT_BOOL, pythoncom.PARAMFLAG_FIN),
                (pythoncom.VT_R8, pythoncom.PARAMFLAG_FIN),
                (pythoncom.VT_R8, pythoncom.PARAMFLAG_FIN),
                (pythoncom.VT_R8, pythoncom.PARAMFLAG_FIN),
                (pythoncom.VT_BOOL, pythoncom.PARAMFLAG_FIN),
                (pythoncom.VT_BOOL, pythoncom.PARAMFLAG_FIN),
                (pythoncom.VT_I4, pythoncom.PARAMFLAG_FIN),
                (pythoncom.VT_I4, pythoncom.PARAMFLAG_FIN),
                (pythoncom.VT_BOOL, pythoncom.PARAMFLAG_FIN),
            ),
            self.model,
            tuple(sketches),
            None,
            None,
            *args,
        )
        return win32com.client.Dispatch(raw_body) if raw_body is not None else None

    def _create_swept_temp_body(self, args):
        modeler = self._modeler()
        raw_body = modeler._oleobj_.InvokeTypes(
            102,
            0,
            pythoncom.DISPATCH_METHOD,
            (pythoncom.VT_DISPATCH, 0),
            (
                (pythoncom.VT_DISPATCH, pythoncom.PARAMFLAG_FIN),
                (pythoncom.VT_BOOL, pythoncom.PARAMFLAG_FIN),
                (pythoncom.VT_BOOL, pythoncom.PARAMFLAG_FIN),
                (pythoncom.VT_I2, pythoncom.PARAMFLAG_FIN),
                (pythoncom.VT_BOOL, pythoncom.PARAMFLAG_FIN),
                (pythoncom.VT_BOOL, pythoncom.PARAMFLAG_FIN),
                (pythoncom.VT_I2, pythoncom.PARAMFLAG_FIN),
                (pythoncom.VT_I2, pythoncom.PARAMFLAG_FIN),
                (pythoncom.VT_BOOL, pythoncom.PARAMFLAG_FIN),
                (pythoncom.VT_R8, pythoncom.PARAMFLAG_FIN),
                (pythoncom.VT_R8, pythoncom.PARAMFLAG_FIN),
                (pythoncom.VT_I2, pythoncom.PARAMFLAG_FIN),
                (pythoncom.VT_I2, pythoncom.PARAMFLAG_FIN),
                (pythoncom.VT_R8, pythoncom.PARAMFLAG_FIN),
                (pythoncom.VT_BOOL, pythoncom.PARAMFLAG_FIN),
            ),
            self.model,
            *args,
        )
        return win32com.client.Dispatch(raw_body) if raw_body is not None else None

    def _press_pull_profile(self, params, node_id):
        children = self.child_nodes.get(node_id, ())
        if len(children) != 1 or children[0]['op'] not in ('make_union_rsolid', 'make_cut_rsolid'):
            raise SimpleCADUnsupportedOpError('Missing source for a free extrusion')
        refs = children[0]['params']['input_refs']
        base = self._body_from_value(self._referenced_output(refs[0]))
        hint = next(ref['selector_hint'] for ref in refs if ref['node_id'] == node_id)
        direction = _unit(params['direction'])
        delta = _mul(direction, float(params['distance']))
        candidates = []
        for face in self._body_faces(base):
            sig = self._face_signature(face)
            normal = sig.get('normal')
            if not normal or _norm(_cross(direction, normal)) > TOL:
                continue
            bounds = {key: _add(sig['bbox'][key], tuple(reduce(0., v) for v in delta))
                      for key, reduce in [('min', min), ('max', max)]}
            candidates.append((face, {'kind': 'solid', 'bbox': bounds, 'volume': sig['area'] * _norm(delta)}))
        face = _gsm_select(candidates, hint, node_id)
        edges = [self._edge_signature(e) for e in _maybe_call(face.GetEdges)]
        if not all(e['geom_type'] == 'LINE' for e in edges) or len(_maybe_call(face.GetLoops)) != 1:
            raise SimpleCADUnsupportedOpError('Free extrusion requires one polygonal planar loop')
        lines = [dict(kind='edge', type='line', start=e['start'], end=e['end']) for e in edges]
        return {'kind': 'face', 'outer': {'kind': 'wire', 'edges': lines}, 'inners': [], 'normal': direction}

    def _orientable_profile(self, profile, normal, node_id):
        if profile.get('workplane') is not None or profile.get('source_sketch') is not None:
            return profile
        points = next((pts for edge in self._profile_edges(profile)
                       if (pts := self._edge_points_payload(edge))), None)
        if not points:
            return profile
        point = points[0]
        origin = _mul(normal, _dot(point, normal))
        plane = self._point_datum_plane(origin, normal, f'SimpleCAD_{node_id}_section')
        return dict(profile, workplane=plane)

    def _position_offset(self, node, field, *, origin=None, refs=None):
        """Move dynamic coordinates into a native XYZ placement of the new solid."""
        if refs is None:
            refs = (node.get('param_exprs') or {}).get(field)
        vector = [0., 0., 0.]
        if not isinstance(refs, list):
            return vector
        if origin is None:
            origin = node['params'][field]
        key = (node['node_id'], field)
        for index, ref in enumerate(refs):
            value = float(origin[index])
            if not ref or abs(value) < 1.e-9:
                continue
            vector[index] = value
            target = (f'SimpleCAD_{key[0]}_position', f'D{index+1}', value, 1 if value > 0 else -1)
            self.position_dimensions.setdefault(key, []).append((ref, target))
        return vector

    def _local_profile(self, node, profile):
        refs = profile.get('origin_exprs')
        if not refs or not profile.get('source_sketch'):
            return profile, (0., 0., 0.)
        field = 'plane'
        if node['op'] == 'make_revolve_rsolid':
            field = 'origin'
            axis_refs = (node.get('param_exprs') or {}).get(field) or ()
            refs = [ref if ref == axis_ref else None for ref, axis_ref in zip(refs, axis_refs)]
        vector = self._position_offset(node, field, origin=profile['source_sketch']['origin'], refs=refs)
        if any(vector):
            profile = _transform_geometry_value(profile, lambda p: _sub(p, vector), lambda d: d)
        return profile, vector

    def _position_body(self, body, node_id, offset):
        if not any(offset):
            return body
        return self._transform_body_feature(body, _translation_matrix(offset), f'SimpleCAD_{node_id}_position',
                                            require_native=True, copy=False)

    def _extrude_profile(self, profile, params, node_id):
        profile_normal = self._profile_normal(profile)
        direction = _unit(params.get('direction') or profile_normal)
        distance = float(params.get('distance', 0.0))
        if abs(distance) <= 1.0e-12:
            raise RuntimeError('Extrude distance is zero')
        alignment = _dot(direction, profile_normal)
        if abs(alignment) <= 1.0e-10:
            raise RuntimeError('Extrusion direction is parallel to its profile plane')
        oblique = _norm(_cross(direction, profile_normal)) > 1.0e-7
        before = self._body_names()
        terminal_part_feature = self._is_terminal_part_feature(node_id)
        if terminal_part_feature and profile.get('wire_profile') and not oblique:
            profile = self._orientable_profile(profile, profile_normal, node_id)
        # Prefer a native sketch plane at the profile's actual offset even for
        # intermediate Extrudes. The old non-terminal path created the feature
        # at a reference plane and then inserted a static transform body,
        # severing downstream parameter propagation after reopen.
        use_native_profile_offset = True
        try:
            sketch_obj, offset, dominant, sketch_normal, _axis_entity = self._create_profile_sketch(
                profile,
                profile_normal if oblique else direction,
                f'SimpleCADSketch_{node_id}',
                use_profile_offset=use_native_profile_offset,
            )
        except RuntimeError as exc:
            if 'profile offset plane' not in str(exc):
                raise
            self._clear_selection()
            self._mark_degraded(
                f'SimpleCAD_{node_id}_offset',
                'static_terminal_extrude_offset',
            )
            use_native_profile_offset = False
            sketch_obj, offset, dominant, sketch_normal, _axis_entity = self._create_profile_sketch(
                profile,
                profile_normal if oblique else direction,
                f'SimpleCADSketch_{node_id}',
                use_profile_offset=False,
            )
        self._clear_selection()
        if oblique:
            direction_line = self._extrusion_direction_line(direction, node_id)
            if not self._select_entity(sketch_obj):
                raise RuntimeError('Could not select the oblique extrusion profile')
            manager = self.model.SelectionManager
            selection = _maybe_call(manager.CreateSelectData)
            selection.Mark = 16
            if not direction_line.Select4(True, selection):
                raise RuntimeError('Could not select the oblique extrusion direction')
        elif sketch_obj is not None:
            if not self._select_entity(sketch_obj):
                raise RuntimeError('Could not select the native extrusion profile')
        reverse_direction = (_dot(direction, sketch_normal) < 0.0) != (distance < 0.0)
        taper = float(params.get('taper', 0.0))
        stop = params.get('_end_face')
        if stop is not None and not self._select_at_mark(stop, 1, append=True):
            raise RuntimeError('Could not select the native end face for the extrusion')
        build = (self.model.FeatureManager.FeatureExtrusion3 if oblique or stop is not None
                 else self.model.FeatureManager.FeatureExtrusion2)
        feature = build(
            bool(params.get('_merge', True)), False, bool(reverse_direction),
            4 if stop is not None else 0, 0,
            _as_m(abs(distance)), 0.0,
            taper != 0.0, False, taper < 0.0, False,
            math.radians(abs(taper)), 0.0,
            False, False, False, False,
            False, False, False,
            0.0, 0.0,
            False,
        )
        if feature is None:
            sketch_status = None
            try:
                sketch = _maybe_call(sketch_obj.GetSpecificFeature2)
                sketch_status = int(_maybe_call(sketch.GetConstrainedStatus))
            except Exception:
                pass
            segment_count = len(self._sketch_segments(sketch_obj))
            contours = self._sketch_contours(sketch_obj)
            contour_details = []
            for contour in contours:
                try:
                    typed_contour = _solidworks_interface(
                        contour, 'ISketchContour', self.actual_type_library,
                    )
                    contour_details.append({
                        'closed': bool(_maybe_call(typed_contour.IsClosed)),
                        'segments': int(_maybe_call(typed_contour.GetSketchSegmentsCount)),
                    })
                except Exception as exc:
                    contour_details.append({'inspection_error': str(exc)})
            regions = self._sketch_regions(sketch_obj)
            region_details = []
            for region in regions:
                try:
                    typed_region = _solidworks_interface(
                        region, 'ISketchRegion', self.actual_type_library,
                    )
                    region_points = []
                    raw_edges = _maybe_call(typed_region.GetEdges)
                    for raw_edge in (raw_edges if isinstance(raw_edges, (list, tuple)) else [raw_edges]):
                        edge = _solidworks_interface(raw_edge, 'IEdge', self.actual_type_library)
                        for getter in ('GetStartVertex', 'GetEndVertex'):
                            vertex = _solidworks_interface(
                                _maybe_call(getattr(edge, getter)),
                                'IVertex',
                                self.actual_type_library,
                            )
                            point = _maybe_call(vertex.GetPoint)
                            if isinstance(point, (list, tuple)) and len(point) >= 3:
                                region_points.append(tuple(float(value) for value in point[:3]))
                    region_bounds = None
                    if region_points:
                        region_bounds = tuple(
                            (min(point[index] for point in region_points),
                             max(point[index] for point in region_points))
                            for index in range(3)
                        )
                    region_details.append({
                        'edges': int(_maybe_call(typed_region.GetEdgesCount)),
                        'bounds_m': region_bounds,
                    })
                except Exception as exc:
                    region_details.append({'inspection_error': str(exc)})
            raise RuntimeError(
                'SolidWorks did not create the extrude feature '
                f'(segments={segment_count}, contours={contour_details}, '
                f'regions={region_details}, sketch_status={sketch_status}, '
                f'selection={self._selection_state()})'
            )
        try:
            feature.Name = f'SimpleCAD_{node_id}_extrude'
        except Exception:
            pass
        body = self._capture_new_body(before, feature)
        if abs(offset) > 1.0e-9 and not use_native_profile_offset:
            vector = (0.0, 0.0, 0.0)
            if dominant == 0:
                vector = (offset, 0.0, 0.0)
            elif dominant == 1:
                vector = (0.0, offset, 0.0)
            else:
                vector = (0.0, 0.0, offset)
            body = self._transform_body_feature(body, _translation_matrix(vector), f'SimpleCAD_{node_id}_offset')
        return body

    def _extrude_face_with_inner_loops(self, profile, params, node_id):
        """Build a face with holes as a boss followed by native cut features."""
        taper = float(params.get('taper', 0.0))
        if abs(taper) > 1.0e-12:
            raise SimpleCADUnsupportedOpError(
                'SolidWorks tapered extrusion with inner loops has no verified native cut draft mapping'
            )

        body = self._extrude_profile(dict(profile, inners=[]), params, node_id)
        bodies = body if isinstance(body, list) else [body]
        profile_normal = self._profile_normal(profile)
        direction = _unit(params.get('direction') or profile_normal)
        distance = float(params.get('distance', 0.0))
        if abs(distance) <= 1.0e-12:
            raise RuntimeError('Extrude distance is zero')
        alignment = _dot(direction, profile_normal)
        if abs(alignment) <= 1.0e-10:
            raise RuntimeError('Extrusion direction is parallel to its profile plane')
        oblique = _norm(_cross(direction, profile_normal)) > 1.0e-7

        for index, inner in enumerate(profile.get('inners') or [], start=1):
            inner_profile = dict(profile, outer=inner, inners=[])
            name = f'SimpleCAD_{node_id}_hole_{index}'
            sketch, _offset, _dominant, sketch_normal, _axis_entity = self._create_profile_sketch(
                inner_profile,
                profile_normal if oblique else direction,
                f'SimpleCADSketch_{node_id}_hole_{index}',
                use_profile_offset=True,
            )
            direction_line = self._extrusion_direction_line(
                direction, f'{node_id}_hole_{index}',
            ) if oblique else None
            reverse_direction = (_dot(direction, sketch_normal) < 0.0) != (distance < 0.0)
            before = self._body_names()
            feature = None
            for cut_direction in (bool(reverse_direction), not bool(reverse_direction)):
                self._clear_selection()
                if not self._select_entity(sketch):
                    raise RuntimeError(f'Could not select the native hole profile {index}')
                if direction_line is not None:
                    selection = _maybe_call(self.model.SelectionManager.CreateSelectData)
                    selection.Mark = 16
                    if not direction_line.Select4(True, selection):
                        raise RuntimeError(f'Could not select the native hole direction {index}')
                feature = self.model.FeatureManager.FeatureCut2(
                    True, False, cut_direction,
                    1, 0,
                    0.0, 0.0,
                    False, False, False, False,
                    0.0, 0.0,
                    False, False,
                    False, False,
                    False,
                    True, True, False,
                    False, False,
                )
                if feature is not None:
                    if cut_direction != bool(reverse_direction):
                        self.logs.append(
                            f'{name} used the reverse through-all cut direction'
                        )
                    break
            if feature is None:
                raise RuntimeError(
                    f'SolidWorks did not create the scoped through-all cut for inner loop {index}'
                )
            try:
                feature.Name = f'{name}_cut'
            except Exception:
                pass
            bodies = self._capture_new_body(
                before, feature, all_results=True,
            )
        return bodies[0] if len(bodies) == 1 else bodies

    def _extrusion_direction_line(self, direction, node_id):
        sketches = {'3DProfileFeature'}
        previous = {self._feature_identity(feature) for feature in self._features(sketches)}
        manager = self.model.SketchManager
        manager.Insert3DSketch(True)
        try:
            manager.AddToDB = True
            segment = manager.CreateLine(0.0, 0.0, 0.0, *(_mul(direction, 0.01)))
            if segment is None:
                raise RuntimeError('SolidWorks did not create the extrusion direction sketch line')
        finally:
            manager.AddToDB = False
            manager.Insert3DSketch(True)
        new_sketches = [feature for feature in self._features(sketches)
                        if self._feature_identity(feature) not in previous]
        if len(new_sketches) != 1:
            raise RuntimeError('Could not identify the extrusion direction sketch')
        new_sketches[0].Name = f'SimpleCADDirection_{node_id}'
        self._clear_selection()
        return segment

    def _revolve_profile(self, profile, params, node_id):
        axis = _unit(params.get('axis') or (0.0, 0.0, 1.0))
        origin = _v3(params.get('origin') or (0.0, 0.0, 0.0))
        profile_normal = self._profile_normal(profile)
        sketch_obj, _offset, _dominant, _normal, axis_entity = self._create_profile_sketch(
            profile,
            profile_normal,
            f'SimpleCADSketch_{node_id}',
            use_profile_offset=True,
            revolve_axis=(origin, axis),
        )
        self.logs.append(f'revolve native feature requested for {node_id}; using SolidWorks FeatureRevolve2 fallback signatures')
        before = self._body_names()
        angle = math.radians(float(params.get('angle', 360.0)))
        feature = None
        attempt_states = []

        try:
            self.model.ForceRebuild3(False)
        except Exception:
            pass
        sketch_regions = self._sketch_regions(sketch_obj)
        sketch_contours = self._sketch_contours(sketch_obj)
        segment_gaps = self._sketch_segment_endpoint_gaps(sketch_obj)
        profile_state = {
            'segments': len(self._sketch_segments(sketch_obj)),
            'regions': len(sketch_regions),
            'contours': len(sketch_contours),
            'gaps': segment_gaps,
        }
        self.logs.append(
            f'revolve profile state for {node_id}: {profile_state!r}'
        )

        def select_revolve_inputs(include_axis, use_region=False):
            self._clear_selection()
            profile_entity = sketch_regions[0] if use_region and sketch_regions else sketch_obj
            if profile_entity is None or not self._select_entity(profile_entity):
                raise RuntimeError(f'Could not select the revolve profile for {node_id}')
            if include_axis:
                if axis_entity is None or not self._select_entity(axis_entity, append=True, mark=4):
                    raise RuntimeError(f'Could not select the revolve axis for {node_id}')
            return self._selection_state()

        attempts = (
            (
                'FeatureRevolve2',
                True,
                False,
                False,
                lambda: self.model.FeatureManager.FeatureRevolve2(
                    True, True, False, False, False, False,
                    0, 0, abs(angle), 0.0,
                    False, False, 0.0, 0.0,
                    0, 0.0, 0.0,
                    False, False, True,
                ),
            ),
            (
                'FeatureRevolve2WithoutAxis',
                False,
                False,
                False,
                lambda: self.model.FeatureManager.FeatureRevolve2(
                    True, True, False, False, False, False,
                    0, 0, abs(angle), 0.0,
                    False, False, 0.0, 0.0,
                    0, 0.0, 0.0,
                    False, False, True,
                ),
            ),
            (
                'FeatureRevolve2Region',
                True,
                False,
                True,
                lambda: self.model.FeatureManager.FeatureRevolve2(
                    True, True, False, False, False, False,
                    0, 0, abs(angle), 0.0,
                    False, False, 0.0, 0.0,
                    0, 0.0, 0.0,
                    False, False, True,
                ),
            ),
            (
                'FeatureRevolve',
                True,
                False,
                False,
                lambda: self.model.FeatureManager.FeatureRevolve(
                    abs(angle), False, 0.0, 0, 0,
                    False, False, True,
                ),
            ),
            (
                'FeatureRevolveScoped',
                True,
                True,
                False,
                lambda: self.model.FeatureManager.FeatureRevolve(
                    abs(angle), False, 0.0, 0, 0,
                    False, True, True,
                ),
            ),
        )
        for api_name, include_axis, use_scope, use_region, create_feature in attempts:
            try:
                if use_region and not sketch_regions:
                    continue
                selection_state = select_revolve_inputs(include_axis, use_region)
                attempt_states.append({
                    'api': api_name,
                    'include_axis': include_axis,
                    'use_scope': use_scope,
                    'use_region': use_region,
                    'selections': selection_state,
                })
                feature = create_feature()
                if feature is not None:
                    break
                self.logs.append(
                    f'revolve {api_name} attempt returned no feature for {node_id}; '
                    f'include_axis={include_axis} use_scope={use_scope} '
                    f'selections={selection_state!r}'
                )
            except Exception as exc:
                self.logs.append(
                    f'revolve {api_name} attempt failed for {node_id}: {exc}'
                )
        if feature is None:
            raise SimpleCADUnsupportedOpError(
                f'SolidWorks revolve feature creation failed; profile={profile_state!r}; '
                f'attempts={attempt_states!r}; '
                f'logs={self.logs[-4:]!r}'
            )
        feature.Name = f'SimpleCAD_{node_id}_revolve'
        return self._capture_new_body(before, feature)

    def _loft_surface_profiles(self, profiles, params, node_id):
        if len(profiles) < 2 or any(profile.get('kind') != 'wire' for profile in profiles):
            raise SimpleCADUnsupportedOpError('SolidWorks surface loft currently requires wire sections')
        sketches = []
        for index, profile in enumerate(profiles):
            native_boundary = profile.get('native_boundary')
            if native_boundary is not None:
                sketches.append(native_boundary)
                continue
            edges = profile.get('edges') or []
            if len(edges) == 1 and edges[0].get('type') == 'circle' and not profile.get('constraints'):
                circle = dict(edges[0], sketch_entity_id='section_circle')
                profile = dict(profile, edges=[circle], constraints=[{
                    'id': 'section_radius', 'kind': 'radius',
                    'value': circle['radius'], 'targets': [{'entity_id': 'section_circle'}],
                }])
            sketch, *_ = self._create_profile_sketch(
                profile, self._profile_normal(profile),
                f'SimpleCADSketch_{node_id}_{index}', use_profile_offset=True,
            )
            sketches.append(sketch)
        if params.get('ruled') and len(sketches) > 2:
            sheets = [
                self._create_surface_loft((first, second), f'SimpleCAD_{node_id}_surface_loft_{index}')
                for index, (first, second) in enumerate(zip(sketches, sketches[1:]), 1)
            ]
            return self._knit_sheets(sheets, 1e-4, node_id)
        return self._create_surface_loft(sketches, f'SimpleCAD_{node_id}_surface_loft')

    def _ruled_surface(self, edges, node_id):
        if len(edges) != 2:
            raise ValueError('SolidWorks ruled surface requires two curves')
        sketches = []
        for index, edge in enumerate(edges):
            name = f'SimpleCADSketch_{node_id}_{index}'
            if edge.get('type') in {'circle', 'ellipse'}:
                sketch, *_ = self._create_profile_sketch(
                    edge, self._profile_normal(edge), name, use_profile_offset=True,
                )
            else:
                sketch = self._create_3d_path_sketch(edge, name)
            sketches.append(sketch)
        return self._create_surface_loft(sketches, f'SimpleCAD_{node_id}_ruled_surface')

    def _create_surface_loft(self, sketches, name):
        before_features = {self._feature_identity(feature) for feature in self._features()}
        before_bodies = {self._body_name(body) for body in self._surface_bodies()}
        self._clear_selection()
        try:
            for index, sketch in enumerate(sketches):
                if not self._select_entity(sketch, append=index > 0, mark=1):
                    raise RuntimeError(f'Could not select SolidWorks surface-loft section {index + 1}')
            self.model.InsertLoftRefSurface2(False, False, False, 1.0, 0, 0)
        finally:
            self._clear_selection()
        new = [feature for feature in self._features()
               if self._feature_identity(feature) not in before_features]
        bodies = [body for body in self._surface_bodies() if self._body_name(body) not in before_bodies]
        if len(new) != 1 or len(bodies) != 1:
            raise RuntimeError(f'SolidWorks native surface loft produced {len(new)} features and {len(bodies)} sheets')
        error, warning = _feature_error_status(new[0])
        if error and not warning:
            raise RuntimeError(f'SolidWorks surface loft failed with feature error {error}')
        new[0].Name = name
        return bodies[0]

    def _knit_surface_faces(self, input_ids, params, node_id, *, form_solid=False):
        sheets = []
        for input_id in input_ids:
            profile = self._first_output(input_id)
            if profile.get('kind') == 'surface_body':
                sheets.append(profile['body'])
            elif profile.get('kind') == 'face' and 'outer' in profile:
                sheets.append(self._planar_sheet(profile, input_id))
            else:
                raise SimpleCADUnsupportedOpError(f'SolidWorks Knit input {input_id} is not a sheet or planar profile')
        return self._knit_sheets(sheets, params['tolerance'], node_id, form_solid=form_solid)

    def _planar_sheet(self, profile, node_id):
        loops = [profile['outer'], *profile.get('inners', ())]
        sketches = []
        native_edge_loops = all(
            loop.get('kind') == 'wire'
            and loop.get('edges')
            and all(edge.get('kind') == 'edge' and edge.get('input') is not None
                    for edge in loop['edges'])
            for loop in loops
        )
        if native_edge_loops:
            for index, loop in enumerate(loops):
                edges = [
                    self._native_reference_curve(
                        edge, f'SimpleCAD_{node_id}_boundary_{index}_{edge_index}',
                    )
                    for edge_index, edge in enumerate(loop['edges'])
                ]
                sketches.append(self._create_boundary_sketch(
                    edges, f'SimpleCADSketch_{node_id}_boundary_{index}',
                ))
        elif any(loop.get('native_boundary') is not None or loop.get('source_sketch') for loop in loops):
            for index, loop in enumerate(loops):
                sketch = loop.get('native_boundary')
                if sketch is None:
                    if profile.get('workplane') is not None and loop.get('workplane') is None:
                        loop = dict(loop, workplane=profile['workplane'])
                    sketch, *_ = self._create_profile_sketch(
                        loop, self._profile_normal(loop), f'SimpleCADSketch_{node_id}_surface_{index}',
                        use_profile_offset=True,
                    )
                elif loop.get('closed') is False:
                    raise SimpleCADUnsupportedOpError('A native planar surface requires closed boundary profiles')
                sketches.append(sketch)
            if len(sketches) > 1:
                segments = [segment for sketch in sketches for segment in self._sketch_segments(sketch)]
                sketches = [self._create_boundary_sketch(segments, f'SimpleCADSketch_{node_id}_surface_loops')]
        else:
            sketch, *_ = self._create_profile_sketch(
                profile, self._profile_normal(profile), f'SimpleCADSketch_{node_id}_surface', use_profile_offset=True,
            )
            sketches.append(sketch)
        before = {self._body_name(body) for body in self._surface_bodies()}
        self._clear_selection()
        try:
            for index, sketch in enumerate(sketches):
                if not self._select_entity(sketch, append=index > 0):
                    raise RuntimeError(f'Could not select SolidWorks planar-surface sketch {node_id}:{index}')
            if not _maybe_call(self.model.InsertPlanarRefSurface):
                raise RuntimeError(f'SolidWorks rejected planar surface {node_id}')
        finally:
            self._clear_selection()
        sheets = [body for body in self._surface_bodies() if self._body_name(body) not in before]
        if len(sheets) != 1 or len(_maybe_call(sheets[0].GetFaces) or ()) != 1:
            raise RuntimeError(f'SolidWorks planar surface {node_id} did not produce one sheet face')
        face, = _maybe_call(sheets[0].GetFaces)
        native_face = _solidworks_interface(face, 'IFace2', self.actual_type_library)
        if int(_maybe_call(native_face.GetLoopCount)) != len(loops):
            actual_loops = int(_maybe_call(native_face.GetLoopCount))
            raise RuntimeError(f'SolidWorks planar surface {node_id} has {actual_loops} loops, expected {len(loops)}')
        feature = _maybe_call(face.GetFeature)
        if feature is not None:
            feature.Name = f'SimpleCAD_{node_id}_surface_planar'
        return sheets[0]

    def _knit_sheets(self, sheets, tolerance, node_id, *, form_solid=False):
        working_tolerance = float(tolerance) * MODEL_SCALE
        if not 0.0001 <= working_tolerance <= 0.1:
            self._mark_degraded(node_id, 'source sew tolerance lies outside SolidWorks native knit range')
            working_tolerance = min(0.1, max(0.0001, working_tolerance))
        if not sheets:
            raise ValueError('SolidWorks Knit requires at least one sheet')
        live_sheets = {self._body_name(body): body for body in self._surface_bodies()}
        previous_sheets = set(live_sheets)
        self._clear_selection()
        try:
            selected = 0
            for sheet in sheets:
                name = self._body_name(sheet)
                live = live_sheets.get(name)
                if live is None:
                    raise RuntimeError(f'SolidWorks Knit input sheet {name!r} is no longer in the part')
                live.HideBody(False)
                if self.model.Extension.SelectByID2(
                    name, 'SURFACEBODY', 0., 0., 0., selected > 0, 1, _empty_dispatch(), 0,
                ):
                    selected += 1
                    continue
                faces = self._body_faces(live)
                if not faces:
                    raise RuntimeError(f'SolidWorks Knit input sheet {name!r} has no faces')
                for face in faces:
                    if not self._select_entity(face, append=selected > 0, mark=1):
                        raise RuntimeError(f'Could not select SolidWorks Knit input sheet {name!r}')
                    selected += 1
            distance = working_tolerance * MM_TO_M
            before_solids = self._body_names() if form_solid else None
            knit = self.model.FeatureManager.InsertSewRefSurface(True, form_solid, False, distance, 0.0001)
        finally:
            self._clear_selection()
        if knit is None:
            raise RuntimeError('SolidWorks rejected native Knit')
        code, warning = _feature_error_status(knit)
        if code and not warning:
            raise RuntimeError(f'SolidWorks Knit feature failed with error {code}')
        knit.Name = f'SimpleCAD_{node_id}_knit'
        if form_solid:
            body = self._capture_new_body(before_solids, knit)
            if int(_maybe_call(body.GetType)) != SW_SOLID_BODY:
                raise RuntimeError('SolidWorks Knit could not form a closed solid')
            return body
        output_faces = _maybe_call(knit.GetFaces) or ()
        if output_faces:
            first = _maybe_call(output_faces[0].GetBody)
            if first is not None:
                return first
        sheets = [body for body in self._surface_bodies() if self._body_name(body) not in previous_sheets]
        if len(sheets) != 1:
            raise RuntimeError(f'SolidWorks Knit did not produce one connected sheet; sheets={len(sheets)}')
        return sheets[0]

    def _ruled_circle_rectangle(self, profiles):
        """Match equal fractions of each side and its subtended circular arc."""
        if len(profiles) != 2 or any(p.get('kind') != 'wire' or p.get('native_boundary') is not None for p in profiles):
            return profiles
        a, b = profiles
        reversed_order = len(a['edges']) == 4
        ring, rect = (b, a) if reversed_order else (a, b)
        lines = rect['edges']
        if len(ring['edges']) != 1 or len(lines) != 4:
            return profiles
        circle = ring['edges'][0]
        if circle['type'] != 'circle' or any(e['type'] != 'line' for e in lines):
            return profiles
        center, normal = circle['center'], _unit(circle['normal'])
        vectors = [_sub(e['end'], e['start']) for e in lines]
        if any(_norm(v) <= TOL for v in vectors):
            return profiles
        for i, line in enumerate(lines):
            if (_distance(lines[i-1]['end'], line['start']) > TOL
                    or abs(_dot(_unit(vectors[i-1]), _unit(vectors[i]))) > 1.e-8
                    or abs(_dot(normal, vectors[i])) > TOL):
                return profiles
        middle = _mul(_add(lines[0]['start'], lines[2]['start']), .5)
        if _norm(_cross(_sub(middle, center), normal)) > TOL:
            return profiles
        segments, arcs = [], []
        for edge, vector in zip(lines, vectors):
            x = _unit(_sub(edge['start'], middle))
            last = _unit(_sub(edge['end'], middle))
            y = _cross(normal, x)
            angle = math.atan2(_dot(last, y), _dot(last, x))
            def on_arc(t):
                radial = _add(_mul(x, math.cos(t * angle)), _mul(y, math.sin(t * angle)))
                return _add(center, _mul(radial, circle['radius']))
            for i in range(4):
                arcs.append(dict(kind='edge', type='three_point_arc', start=on_arc(i/4),
                                 middle=on_arc((i+.5)/4), end=on_arc((i+1)/4)))
                segments.append(dict(kind='edge', type='line',
                                     start=_add(edge['start'], _mul(vector, i/4)),
                                     end=_add(edge['start'], _mul(vector, (i+1)/4))))
        pair = [dict(ring, edges=arcs), dict(rect, edges=segments)]
        return pair[::-1] if reversed_order else pair

    def _loft_profiles(self, profiles, params, node_id):
        if params.get('ruled'):
            profiles = self._ruled_circle_rectangle(profiles)
        if len(profiles) == 2 and any(p.get('kind') == 'vertex' for p in profiles):
            rim, tip = sorted(profiles, key=lambda p: p.get('kind') == 'vertex')
            rim = self._orientable_profile(rim, self._profile_normal(rim), node_id)
            before = self._body_names()
            sketch, *_ = self._create_profile_sketch(rim, self._profile_normal(rim),
                                                     f'SimpleCADSketch_{node_id}_rim', use_profile_offset=True)
            self._clear_selection()
            if self._select_entity(sketch, append=False, mark=1) and self._select_entity(tip['datum_feature'], append=True, mark=1):
                loft = self.model.FeatureManager.InsertProtrusionBlend2(
                    False, False, False, 1., 0, 0, 0., 0., False, False,
                    False, 0., 0., 0, False, False, True, 2)
                if loft is not None:
                    return self._capture_new_body(before, loft)
            edges = self._profile_edges(rim)
            if len(edges) == 1 and edges[0].get('type') == 'circle':
                circle = edges[0]
                center = circle['center']
                offset = _sub(tip['coordinates'], center)
                height = _norm(offset)
                if height > TOL and _norm(_cross(offset, circle['normal'])) < TOL:
                    axis = _unit(offset)
                    profile = _dimensioned_cone_profile(node_id, center, axis, _plane_axes(axis)[0],
                                                        height, circle['radius'], 0.)
                    return self._revolve_profile(profile, {'origin': center, 'axis': axis, 'angle': 360.}, node_id)
            raise SimpleCADUnsupportedOpError('A point loft requires a circular profile and a coaxial tip')
        if bool(params.get('ruled')) and len(profiles) > 2:
            segment_bodies = []
            for index in range(len(profiles) - 1):
                segment_params = dict(params)
                segment_params['ruled'] = False
                segment_params['_ruled_segment'] = True
                segment_params['profile_count'] = 2
                segment_bodies.append(self._loft_profiles(
                    profiles[index:index + 2],
                    segment_params,
                    f'{node_id}_ruled_{index + 1}',
                ))
                segment_body = segment_bodies[-1]
                segment_bodies[-1] = {
                    'kind': 'body', 'body': segment_body,
                    '_body_name': self._body_name(segment_body),
                    '_body_bbox': self._box_from_entity(segment_body),
                }
            self.logs.append(
                f'loft {node_id} preserved ruled topology as '
                f'{len(segment_bodies)} adjacent two-section lofts'
            )
            segment_bodies = [self._body_from_value(value) for value in segment_bodies]
            result = self._boolean_body(
                segment_bodies[0],
                segment_bodies[1:],
                SWBODYADD,
                f'SimpleCAD_{node_id}_ruled',
                clean=False,
                prefer_native=True,
            )
            return result
        self.logs.append(f'loft native feature requested for {node_id}; using SolidWorks blend fallback signatures')
        # Native Loft exposes its result through Feature.GetFaces ->
        # Face2.GetBody. Avoid a document-wide body scan before every ruled
        # segment; large models can contain hundreds of prior feature bodies.
        before = self._body_names()
        self._clear_selection()
        sketches = []
        centerline = params.get('_centerline')
        linked_sections = centerline is not None or any(profile.get('native_boundary') is not None for profile in profiles)
        for index, profile in enumerate(profiles):
            sketch_obj = profile.get('native_boundary')
            if sketch_obj is None:
                if centerline is not None and index == 0:
                    profile = self._orientable_profile(profile, self._profile_normal(profile), node_id)
                sketch_obj, *_ = self._create_profile_sketch(
                    profile,
                    self._profile_normal(profile),
                    f'SimpleCADSketch_{node_id}_{index}',
                    use_profile_offset=True,
                )
            if sketch_obj is not None:
                sketches.append(sketch_obj)
        profile_states = []
        for sketch_obj in sketches:
            contours = []
            sketch = None
            try:
                sketch = _maybe_call(sketch_obj.GetSpecificFeature2)
            except Exception:
                pass
            if sketch is not None:
                try:
                    raw_contours = _maybe_call(sketch.GetSketchContours)
                except Exception:
                    raw_contours = None
                if raw_contours:
                    raw_contours = (
                        list(raw_contours)
                        if isinstance(raw_contours, (list, tuple))
                        else [raw_contours]
                    )
                    for contour in raw_contours:
                        try:
                            contours.append(bool(_maybe_call(contour.IsClosed)))
                        except Exception:
                            contours.append(None)
            profile_states.append({
                'segments': len(self._sketch_segments(sketch_obj)),
                'contours_closed': contours,
            })
        try:
            profile_edge_groups = [
                list(self._profile_edges(profile)) for profile in profiles
            ]
            dense_polyline_profiles = bool(profile_edge_groups) and all(
                len(edges) >= 32
                and all(edge.get('type') == 'line' for edge in edges)
                for edges in profile_edge_groups
            )
        except Exception:
            dense_polyline_profiles = False
        modeler_loft_args = (
            (
                False, 0, 0.0, 0.0,
                True, False, True, False, True, 1.0,
                1.0, 1.0, True, True, 1, 1, False,
            ),
            (
                False, 0, 0.0, 0.0,
                False, False, False, False, True, 1.0,
                0.0, 0.0, True, True, 0, 0, False,
            ),
        )
        def select_sections(
            section_sketches,
            selection_mode='sketch',
            segment_offsets=None,
        ):
            self._clear_selection()
            for index, sketch_obj in enumerate(section_sketches):
                entity = sketch_obj
                if selection_mode == 'sketch_name':
                    # Whole-sketch selection by name: SW accepts "SKETCH"
                    # selections for loft profiles even when contour/segment
                    # introspection returns nothing (dense polyline loops).
                    try:
                        sketch_name = str(_maybe_call(sketch_obj.Name))
                    except Exception:
                        sketch_name = ''
                    if not sketch_name or not bool(
                        self.model.Extension.SelectByID2(
                            sketch_name,
                            'SKETCH',
                            0.0, 0.0, 0.0,
                            index > 0,
                            1,
                            _empty_dispatch(),
                            0,
                        )
                    ):
                        raise RuntimeError(
                            f'Could not select SolidWorks loft profile sketch '
                            f'{sketch_name!r} by name for {node_id}'
                        )
                    continue
                if selection_mode == 'sketch_pick':
                    vertices = self._linear_profile_vertices(profiles[index])
                    if not vertices:
                        raise RuntimeError(
                            f'No linear profile vertices for SolidWorks loft '
                            f'pick point {index} in {node_id}'
                        )
                    offset = 0
                    if segment_offsets and index < len(segment_offsets):
                        offset = int(segment_offsets[index])
                    point = vertices[offset % len(vertices)]
                    try:
                        sketch_name = str(_maybe_call(sketch_obj.Name))
                    except Exception:
                        sketch_name = ''
                    if not sketch_name or not bool(
                        self.model.Extension.SelectByID2(
                            sketch_name,
                            'SKETCH',
                            *_pt_m(point),
                            index > 0,
                            1,
                            _empty_dispatch(),
                            0,
                        )
                    ):
                        raise RuntimeError(
                            f'Could not select SolidWorks loft profile {index} '
                            f'at canonical pick point {point!r} for {node_id}'
                        )
                    continue
                if selection_mode == 'contour':
                    contours = self._sketch_contours(sketch_obj)
                    if contours:
                        entity = contours[0]
                elif selection_mode == 'segment':
                    segments = self._sketch_segments(sketch_obj)
                    if segments:
                        offset = 0
                        if segment_offsets and index < len(segment_offsets):
                            offset = int(segment_offsets[index])
                        entity = segments[offset % len(segments)]
                if not self._select_entity(entity, append=index > 0, mark=1):
                    raise RuntimeError(
                        f'Could not select SolidWorks loft profile {index} '
                        f'using {selection_mode} for {node_id}'
                    )
            if centerline is not None and not self._select_entity(centerline, append=True, mark=4):
                raise RuntimeError(f'Could not select the native centerline for {node_id}')
            return self._selection_state()

        def create_native_loft(
            section_sketches,
            section_label,
            selection_mode='sketch',
            segment_offsets=None,
        ):
            selection = select_sections(
                section_sketches, selection_mode, segment_offsets
            )
            tangent_attempt = (
                ('Blend2TangentCompatibility', lambda: self.model.FeatureManager.InsertProtrusionBlend2(
                    False, True, False, 1.0,
                    0, 0,
                    1.0, 1.0,
                    True, True,
                    False, 0.0, 0.0, 0,
                    False, True, True,
                    2,
                )),
            )
            unconstrained_attempts = (
                ('Blend2Unconstrained', lambda: self.model.FeatureManager.InsertProtrusionBlend2(
                    False, False, False, 1.0,
                    0, 0,
                    0.0, 0.0,
                    False, False,
                    False, 0.0, 0.0, 0,
                    False, False, True,
                    2,
                )),
                ('BlendLegacy', lambda: self.model.FeatureManager.InsertProtrusionBlend(
                    False, False, False, 1.0,
                    0, 0,
                    0.0, 0.0,
                    False, False,
                    False, 0.0, 0.0, 0,
                    False, False, True,
                )),
            )
            attempts = (
                unconstrained_attempts + tangent_attempt
                if params.get('_ruled_segment') or (linked_sections and params.get('ruled'))
                else tangent_attempt + unconstrained_attempts
            )
            for attempt_name, attempt in attempts:
                try:
                    candidate = attempt()
                    if candidate is not None:
                        self.logs.append(
                            f'loft {node_id} {section_label} used {attempt_name}'
                        )
                        return candidate, selection
                except Exception as exc:
                    self.logs.append(
                        f'loft {attempt_name} attempt failed for '
                        f'{node_id} {section_label}: {exc}'
                    )
            self.logs.append(
                f'loft attempts returned no feature for {node_id} {section_label}; '
                f'sections={len(section_sketches)} selections={selection!r}'
            )
            return None, selection

        # Prefer editable loft features for every profile, including polylines.
        # Temporary modeler bodies have no sketch-to-feature dependency.

        initial_selection_mode = (
            'segment' if params.get('_ruled_segment') else 'sketch'
        )
        initial_segment_offsets = None
        if params.get('ruled') and not linked_sections and len(profiles)==2:
            start, end = map(self._linear_profile_vertices, profiles)
            if start and len(start)==len(end):
                initial_selection_mode = 'segment'
                initial_segment_offsets = [0, min(range(len(end)), key=lambda i: _distance(start[0], end[i]))]
        feature, selection_state = create_native_loft(
            sketches,
            'all sections',
            initial_selection_mode,
            initial_segment_offsets,
        )
        if feature is None:
            for selection_mode in ('sketch_name', 'sketch', 'contour', 'segment'):
                if selection_mode == initial_selection_mode:
                    continue
                try:
                    feature, selection_state = create_native_loft(
                        sketches, selection_mode, selection_mode
                    )
                except Exception as exc:
                    self.logs.append(
                        f'loft {selection_mode} selection failed for {node_id}: {exc}'
                    )
                    feature = None
                if feature is not None:
                    break
        if (
            feature is None
            and centerline is None
            and not params.get('_ruled_segment')
            and len(profiles) > 10
        ):
            # SW's blend feature rejects lofts over a section-count ceiling
            # that depends on profile complexity (10 for dense polyline
            # sections). Rebuild as chained native lofts of <=10 sections,
            # adjacent chunks sharing their boundary section, then union
            # the chunks with a live native Combine feature.
            chunk_bodies = []
            last_start = len(profiles) - 10
            starts = []
            start = 0
            while start < last_start:
                starts.append(start)
                start += 8
            starts.append(last_start)
            for chunk_start in starts:
                chunk_profiles = profiles[chunk_start:chunk_start + 10]
                chunk_params = dict(params)
                chunk_params['profile_count'] = len(chunk_profiles)
                chunk_params['ruled'] = False
                chunk_bodies.append(self._loft_profiles(
                    chunk_profiles,
                    chunk_params,
                    f'{node_id}_chunk{chunk_start}',
                ))
                chunk_body = chunk_bodies[-1]
                chunk_bodies[-1] = {
                    'kind': 'body', 'body': chunk_body,
                    '_body_name': self._body_name(chunk_body),
                    '_body_bbox': self._box_from_entity(chunk_body),
                }
            if chunk_bodies:
                chunk_bodies = [self._body_from_value(value) for value in chunk_bodies]
                self.logs.append(
                    f'loft {node_id} rebuilt as {len(chunk_bodies)} chained '
                    f'native chunk lofts (sections={len(profiles)})'
                )
                return self._boolean_body(
                    chunk_bodies[0],
                    chunk_bodies[1:],
                    SWBODYADD,
                    f'SimpleCAD_{node_id}_chunked',
                    clean=False,
                    prefer_native=True,
                )
            raise SimpleCADUnsupportedOpError(
                f'SolidWorks loft feature creation failed; profiles={len(sketches)}; '
                f'profile_states={profile_states!r}; selections={selection_state!r}; '
                f'logs={self.logs[-6:]!r}'
            )
        if feature is None and not linked_sections:
            for modeler_args in modeler_loft_args:
                try:
                    temp_body = self._create_loft_temp_body(sketches, modeler_args)
                    if temp_body is not None:
                        return self._create_feature_from_body(
                            temp_body, f'SimpleCAD_{node_id}_loft'
                        )
                except Exception as exc:
                    self.logs.append(
                        f'temporary loft body attempt failed for {node_id}: {exc}'
                    )
        if feature is None:
            raise SimpleCADUnsupportedOpError(
                f'SolidWorks loft feature creation failed for {node_id}; '
                f'profiles={len(sketches)}; profile_states={profile_states!r}; '
                f'selections={selection_state!r}; logs={self.logs[-6:]!r}'
            )
        return self._capture_new_body(before, feature)

    def _single_helix_edge(self, path):
        try:
            edges = list(self._profile_edges(path))
        except Exception:
            return None
        if len(edges) == 1 and edges[0].get('type') == 'helix':
            return edges[0]
        return None

    def _create_helix_path(self, helix, node_id):
        params = dict(helix.get('params') or {})
        center = _v3(params.get('center') or (0.0, 0.0, 0.0))
        axis = _unit(params.get('dir') or params.get('axis') or (0.0, 0.0, 1.0))
        radius = abs(float(params.get('radius', 0.0)))
        pitch = abs(float(params.get('pitch', 0.0)))
        height = abs(float(params.get('height', 0.0)))
        if radius <= TOL or pitch <= TOL or height <= TOL:
            raise RuntimeError(
                f'SolidWorks helix requires positive radius, pitch, and height; '
                f'params={params!r}'
            )

        circle_profile = {
            'kind': 'wire',
            'edges': [{
                'kind': 'edge',
                'type': 'circle',
                'center': center,
                'radius': radius,
                'normal': axis,
            }],
        }
        circle_sketch, _offset, _dominant, _normal, _axis_entity = self._create_profile_sketch(
            circle_profile,
            axis,
            f'SimpleCADSketch_{node_id}_helix_base',
            use_profile_offset=True,
        )

        before = {
            self._feature_identity(feature)
            for feature in self._features()
        }
        self._clear_selection()
        if not self._select_entity(circle_sketch, append=False):
            raise RuntimeError(f'Could not select the helix base sketch for {node_id}')

        # swHelixDefinedByHeightAndPitch = 2. InsertHelix creates the native
        # feature but returns no dispatch object, so identify it geometrically
        # through the newly added feature rather than by a tree position.
        dominant = max(range(3), key=lambda index: abs(axis[index]))
        reverse_direction = axis[dominant] < 0.0
        revolutions = height / pitch
        self.model.InsertHelix(
            reverse_direction,
            str(params.get('handedness', 'Right')).lower() == 'left',
            False,
            False,
            2,
            _as_m(height),
            _as_m(pitch),
            revolutions,
            0.0,
            0.0,
        )
        helix_features = [
            feature
            for feature in self._features({'Helix'})
            if self._feature_identity(feature) not in before
        ]
        if not helix_features:
            raise RuntimeError(f'SolidWorks did not create the native helix for {node_id}')
        feature = helix_features[-1]
        try:
            feature.Name = f'SimpleCADHelix_{node_id}'
        except Exception:
            pass
        if helix.get('helix_node'):
            self.helix_features.setdefault(helix['helix_node'], []).append(str(feature.Name))
        return feature

    def _helix_edge_selector(self, helix):
        params = dict(helix.get('params') or {})
        center = _v3(params.get('center') or (0.0, 0.0, 0.0))
        axis = _unit(params.get('dir') or params.get('axis') or (0.0, 0.0, 1.0))
        radius = abs(float(params.get('radius', 0.0)))
        pitch = abs(float(params.get('pitch', 0.0)))
        height = abs(float(params.get('height', 0.0)))
        if radius <= TOL or pitch <= TOL or height <= TOL:
            return None

        # SolidWorks may expose a native helix as a feature, a body, or a
        # single edge depending on the installed version. Build a geometric
        # signature for the expected helix and match among all exposed edges;
        # never rely on the order returned by GetEdges().
        axis_index = max(range(3), key=lambda index: abs(axis[index]))
        expected_min = list(center)
        expected_max = list(center)
        for index in range(3):
            radial = radius * math.sqrt(max(0.0, 1.0 - axis[index] * axis[index]))
            expected_min[index] -= radial
            expected_max[index] += radial
        if axis[axis_index] >= 0.0:
            expected_max[axis_index] += height
        else:
            expected_min[axis_index] -= height
        expected_center = tuple(
            (expected_min[index] + expected_max[index]) * 0.5
            for index in range(3)
        )
        expected_length = math.hypot(
            2.0 * math.pi * radius * (height / pitch), height
        )
        return {
            'bbox': {'min': tuple(expected_min), 'max': tuple(expected_max)},
            'center': expected_center,
            'length': expected_length,
        }

    def _helix_feature_edges(self, feature, helix):
        candidates = []
        objects = [feature]
        for getter_name in ('GetSpecificFeature2', 'GetBody', 'IGetBody2'):
            try:
                value = _maybe_call(getattr(feature, getter_name))
                if value is not None:
                    objects.append(value)
            except Exception:
                pass
        seen = set()
        for owner in objects:
            try:
                raw_edges = _maybe_call(owner.GetEdges)
            except Exception:
                raw_edges = None
            if not raw_edges:
                continue
            edges = list(raw_edges) if isinstance(raw_edges, (list, tuple)) else [raw_edges]
            for edge in edges:
                identity = self._feature_identity(edge)
                if identity in seen:
                    continue
                seen.add(identity)
                try:
                    candidates.append((edge, self._edge_signature(edge)))
                except Exception as exc:
                    self.logs.append(f'helix edge signature failed: {exc}')
        if not candidates:
            return None

        selector = self._helix_edge_selector(helix)
        if selector is None:
            return None
        try:
            edge = _best_by_geometry(candidates, selector, 'helix path edge')
            return edge
        except Exception as exc:
            self.logs.append(f'helix geometric edge match failed: {exc}')
            return None

    def _sampled_helix_path(self, helix):
        params = dict(helix.get('params') or {})
        center = _v3(params.get('center') or (0.0, 0.0, 0.0))
        axis = _unit(params.get('dir') or params.get('axis') or (0.0, 0.0, 1.0))
        radius = abs(float(params.get('radius', 0.0)))
        pitch = abs(float(params.get('pitch', 0.0)))
        height = abs(float(params.get('height', 0.0)))
        if radius <= TOL or pitch <= TOL or height <= TOL:
            raise RuntimeError(f'Invalid helix path parameters: {params!r}')
        x_axis, y_axis = _plane_axes(axis)
        turns = height / pitch
        # Keep enough points for a stable sweep while bounding the size of
        # generated scripts for long, fine-pitch helices.
        samples = max(32, min(512, int(math.ceil(turns * 8.0)) + 1))
        points = []
        signed_height = height if _dot(axis, _unit(params.get('dir') or axis)) >= 0.0 else -height
        for index in range(samples):
            fraction = index / float(samples - 1)
            angle = 2.0 * math.pi * turns * fraction
            radial = _add(
                _mul(x_axis, radius * math.cos(angle)),
                _mul(y_axis, radius * math.sin(angle)),
            )
            points.append(_add(_add(center, radial), _mul(axis, signed_height * fraction)))
        degree = min(3, len(points) - 1)
        last_knot = len(points) - degree
        knots = [float(index) for index in range(last_knot + 1)]
        multiplicities = [degree + 1]
        multiplicities.extend([1] * max(0, len(knots) - 2))
        multiplicities.append(degree + 1)
        return {
            'kind': 'wire',
            'edges': [{
                'kind': 'edge',
                'type': 'spline',
                'controls': points,
                'degree': degree,
                'knots': knots,
                'multiplicities': multiplicities,
                'weights': [],
                'periodic': False,
            }],
        }

    def _helix_clearance_profile(self, profile, helix):
        params = dict(helix.get('params') or {})
        axis = _unit(params.get('dir') or params.get('axis') or (0.0, 0.0, 1.0))
        center = _v3(params.get('center') or (0.0, 0.0, 0.0))
        pitch = abs(float(params.get('pitch', 0.0)))
        points = self._profile_points(profile)
        if pitch <= TOL or len(points) < 2:
            return profile
        projections = [_dot(point, axis) for point in points]
        span = max(projections) - min(projections)
        if span < pitch * (1.0 - 1.0e-8):
            return profile
        factor = min(1.0, pitch * (1.0 - 1.0e-5) / span)
        if factor >= 1.0:
            return profile

        adjusted = json.loads(json.dumps(profile))
        anchor = _dot(center, axis)

        def adjust_point(point):
            point = _v3(point)
            axial = _dot(point, axis) - anchor
            return _add(point, _mul(axis, axial * (factor - 1.0)))

        for edge in self._profile_edges(adjusted):
            for key in ('start', 'middle', 'end', 'center'):
                if isinstance(edge.get(key), (list, tuple)):
                    edge[key] = adjust_point(edge[key])
            for key in ('controls', 'control_points', 'points'):
                if isinstance(edge.get(key), list):
                    edge[key] = [adjust_point(point) for point in edge[key]]
        self.logs.append(
            f'helix profile axial clearance applied: span={span:.9g} '
            f'pitch={pitch:.9g} factor={factor:.9g}'
        )
        return adjusted

    def _sweep_round_arc_fallback(self, profile, path, node_id):
        profile_edges = list(self._profile_edges(profile))
        path_edges = list(self._profile_edges(path))
        if len(profile_edges) != 1 or len(path_edges) != 1:
            return None
        profile_edge = profile_edges[0]
        arc = path_edges[0]
        if (
            profile_edge.get('type') != 'circle'
            or arc.get('type') != 'angle_arc'
        ):
            return None
        radius = abs(float(profile_edge.get('radius', 0.0)))
        major_radius = abs(float(arc.get('radius', 0.0)))
        if radius <= TOL or major_radius <= radius + TOL:
            return None
        start_angle = float(arc.get('start_angle', 0.0))
        end_angle = float(arc.get('end_angle', 0.0))
        span = (end_angle - start_angle) % (2.0 * math.pi)
        if span <= TOL:
            return None
        normal = _unit(arc.get('normal') or (0.0, 0.0, 1.0))
        center = _v3(arc.get('center'))
        start_point = _angle_arc_world_point(
            center,
            major_radius,
            start_angle,
            normal,
            arc.get('_kernel_x_axis'),
            arc.get('_kernel_y_axis'),
        )
        tangent = _unit(_cross(normal, _sub(start_point, center)))
        arc_profile = {
            'kind': 'face',
            'outer': {
                'kind': 'wire',
                'edges': [{
                    'kind': 'edge',
                    'type': 'circle',
                    'center': start_point,
                    'radius': radius,
                    'normal': tangent,
                }],
            },
            'inners': [],
            'normal': tangent,
        }
        arc_profile['workplane'] = self._point_datum_plane(
            center, tangent, f'SimpleCAD_{node_id}_section', axes=(_unit(_sub(start_point, center)), normal))
        body = self._revolve_profile(
            arc_profile,
            {
                'origin': center,
                'axis': normal,
                'angle': math.degrees(span),
            },
            f'{node_id}_arc_path',
        )
        self.logs.append(
            f'round single-arc sweep fallback used for {node_id}; '
            f'span={span:.9g}'
        )
        return body

    def _sweep_round_line_arc_fallback(self, profile, path, node_id):
        """Build a circular line-arc-line sweep from native cylinders and a revolve."""
        profile_edges = list(self._profile_edges(profile))
        path_edges = list(self._profile_edges(path))
        if len(profile_edges) != 1 or len(path_edges) != 3:
            return None
        profile_edge = profile_edges[0]
        if profile_edge.get('type') != 'circle':
            return None
        if [edge.get('type') for edge in path_edges] != [
            'line', 'angle_arc', 'line'
        ]:
            return None

        radius = abs(float(profile_edge.get('radius', 0.0)))
        arc = path_edges[1]
        major_radius = abs(float(arc.get('radius', 0.0)))
        if radius <= TOL or major_radius <= radius + TOL:
            return None
        normal = _unit(arc.get('normal') or (0.0, 0.0, 1.0))
        start_angle = float(arc.get('start_angle', 0.0))
        end_angle = float(arc.get('end_angle', 0.0))
        span = end_angle - start_angle
        if abs(span) <= TOL or abs(span) >= 2.0 * math.pi - TOL:
            return None
        start_point = _angle_arc_world_point(
            arc.get('center'), major_radius, start_angle, normal,
            arc.get('_kernel_x_axis'), arc.get('_kernel_y_axis')
        )
        end_point = _angle_arc_world_point(
            arc.get('center'), major_radius, end_angle, normal,
            arc.get('_kernel_x_axis'), arc.get('_kernel_y_axis')
        )
        first_line, last_line = path_edges[0], path_edges[2]
        join_tolerance = max(TOL, major_radius * 1.0e-7)
        if (
            _distance(first_line.get('end'), start_point) > join_tolerance
            or _distance(last_line.get('start'), end_point) > join_tolerance
        ):
            return None

        def line_body(index, line):
            start = _v3(line.get('start'))
            end = _v3(line.get('end'))
            vector = _sub(end, start)
            distance = _norm(vector)
            if distance <= TOL:
                return None
            line_profile = {
                'kind': 'face',
                'outer': {
                    'kind': 'wire',
                    'edges': [{
                        'kind': 'edge',
                        'type': 'circle',
                        'center': start,
                        'radius': radius,
                        'normal': _unit(vector),
                    }],
                },
                'inners': [],
                'normal': _unit(vector),
            }
            return self._extrude_profile(
                line_profile,
                {'direction': _unit(vector), 'distance': distance},
                f'{node_id}_segment_{index}',
            )

        radial = _sub(start_point, _v3(arc.get('center')))
        tangent = _unit(_cross(normal, radial))
        revolve_axis = normal
        if span < 0.0:
            tangent = _mul(tangent, -1.0)
            revolve_axis = _mul(normal, -1.0)
        first_vector = _sub(
            _v3(first_line.get('end')), _v3(first_line.get('start'))
        )
        last_vector = _sub(
            _v3(last_line.get('end')), _v3(last_line.get('start'))
        )
        if _norm(first_vector) <= TOL or _norm(last_vector) <= TOL:
            return None
        end_radial = _sub(end_point, _v3(arc.get('center')))
        end_tangent = _unit(_cross(normal, end_radial))
        if span < 0.0:
            end_tangent = _mul(end_tangent, -1.0)
        tangent_tolerance = 1.0e-7
        first_join_dot = _dot(_unit(first_vector), tangent)
        last_join_dot = _dot(end_tangent, _unit(last_vector))
        first_join_tangent = first_join_dot >= 1.0 - tangent_tolerance
        last_join_tangent = last_join_dot >= 1.0 - tangent_tolerance

        first_body = line_body(0, first_line)
        if first_body is None:
            return None
        bodies = [first_body]
        if first_join_tangent:
            arc_profile = {
                'kind': 'face',
                'outer': {
                    'kind': 'wire',
                    'edges': [{
                        'kind': 'edge',
                        'type': 'circle',
                        'center': start_point,
                        'radius': radius,
                        'normal': tangent,
                    }],
                },
                'inners': [],
                'normal': tangent,
            }
            arc_body = self._revolve_profile(
                arc_profile,
                {
                    'origin': _v3(arc.get('center')),
                    'axis': revolve_axis,
                    'angle': math.degrees(abs(span)),
                },
                f'{node_id}_arc',
            )
            bodies.append(arc_body)
            if last_join_tangent:
                last_body = line_body(2, last_line)
                if last_body is None:
                    return None
                bodies.append(last_body)
            else:
                self.logs.append(
                    f'round sweep {node_id} stopped solid propagation after '
                    f'non-tangent arc-line join; dot='
                    f'{last_join_dot:.9g}'
                )
        else:
            self.logs.append(
                f'round sweep {node_id} stopped solid propagation after '
                f'non-tangent line-arc join; dot='
                f'{first_join_dot:.9g}'
            )
        result = self._boolean_body(
            bodies[0], bodies[1:], SWBODYADD,
            f'SimpleCAD_{node_id}_round_path', clean=True,
        )
        self.logs.append(f'round line-arc-line sweep fallback used for {node_id}')
        return result

    def _sweep_profile(self, profile, path, params, node_id):
        self.logs.append(f'sweep native feature requested for {node_id}; using SolidWorks sweep fallback signatures')
        try:
            arc_fallback = self._sweep_round_arc_fallback(
                profile, path, node_id
            )
            if arc_fallback is not None:
                return arc_fallback
        except Exception as exc:
            self.logs.append(f'round arc sweep fallback failed for {node_id}: {exc}')
        try:
            round_fallback = self._sweep_round_line_arc_fallback(
                profile, path, node_id
            )
            if round_fallback is not None:
                return round_fallback
        except Exception as exc:
            self.logs.append(f'round sweep fallback failed for {node_id}: {exc}')
        helix_edge = self._single_helix_edge(path)
        if params.get('is_frenet') and any(e.get('type')=='spline' for e in self._profile_edges(path)):
            self._mark_degraded(node_id, 'SolidWorks follows the spline path without a Frenet frame override. '
                                         'Check section orientation at inflection points.')
        frenet_helix_twist = None
        if helix_edge is not None:
            profile = self._helix_clearance_profile(profile, helix_edge)
            if bool(params.get('is_frenet')):
                helix_params = dict(helix_edge.get('params') or {})
                helix_pitch = abs(float(helix_params.get('pitch', 0.0)))
                helix_height = abs(float(helix_params.get('height', 0.0)))
                if helix_pitch > TOL and helix_height > TOL:
                    sign = -1. if str(helix_params.get('handedness', 'Right')).lower() == 'left' else 1.
                    frenet_helix_twist = sign * 2.0 * math.pi * helix_height / helix_pitch
        before = self._body_names()
        self._clear_selection()
        profile_sketch, _offset, _dominant, _normal, _profile_axis = self._create_profile_sketch(
            profile,
            self._profile_normal(profile),
            f'SimpleCADSketch_{node_id}_profile',
            use_profile_offset=True,
        )
        if helix_edge is not None:
            # Keep the native helix path as the first attempt. Some SolidWorks
            # versions accept the helix feature itself even when it does not
            # expose a selectable edge. The sampled path is a local fallback.
            path_sketch = self._create_helix_path(helix_edge, node_id)
            path_edge = self._helix_feature_edges(path_sketch, helix_edge)
            path_selection_kind = 'helix'
        else:
            path_edge = None
            try:
                path_sketch, _path_offset, _path_dominant, _path_normal, _path_axis = self._create_profile_sketch(
                    path,
                    self._profile_normal(path),
                    f'SimpleCADSketch_{node_id}_path',
                    use_profile_offset=True,
                )
                path_selection_kind = 'sketch'
            except RuntimeError as exc:
                if 'profile is not planar' not in str(exc):
                    raise
                path_sketch = self._create_3d_path_sketch(
                    path, f'SimpleCADSketch_{node_id}_3d_path'
                )
                path_selection_kind = '3d_sketch'
        feature = None
        successful_sweep_body = None
        successful_sweep_attempt = None
        attempt_states = []
        path_segments = (
            self._sketch_segments(path_sketch)
            if path_sketch is not None and helix_edge is None
            else []
        )
        if helix_edge is not None and path_edge is None:
            # The native helix is a construction feature in some SolidWorks
            # versions. Once it has been replaced by the sampled 3D sketch,
            # select that sketch's actual geometric segment, not the sketch
            # container, so the sweep API receives a path entity.
            path_segments = self._sketch_segments(path_sketch)
        for use_path_segments in (False, True):
            if use_path_segments and not path_segments:
                continue
            self._clear_selection()
            if profile_sketch is None or not self._select_entity(profile_sketch, append=False, mark=1):
                raise RuntimeError(f'Could not select the sweep profile for {node_id}')
            if use_path_segments:
                for segment in path_segments:
                    if not self._select_entity(segment, append=True, mark=4):
                        raise RuntimeError(f'Could not select a sweep path segment for {node_id}')
                if len(path_segments) > 1:
                    self._group_sweep_path_selection()
            elif (path_edge or path_sketch) is None or not self._select_entity(
                path_edge or path_sketch, append=True, mark=4
            ):
                raise RuntimeError(f'Could not select the sweep path for {node_id}')
            selection_state = self._selection_state()
            attempt_states.append({
                'path_selection': 'segments' if use_path_segments else path_selection_kind,
                'segment_count': len(path_segments),
                'selections': selection_state,
            })

            def create_sweep_from_definition(
                twist_control, twist_angle=None
            ):
                definition = self.model.FeatureManager.CreateDefinition(
                    SW_FM_SWEEP
                )
                if definition is None:
                    return None
                definition.Profile = profile_sketch
                definition.Path = path_edge or path_sketch
                definition.TwistControlType = int(twist_control)
                definition.PathAlignmentType = 0
                definition.AlignWithEndFaces = False
                definition.Merge = False
                if twist_angle is not None:
                    # SetTwistAngle is a COM Sub (void), not a Boolean method.
                    definition.SetTwistAngle(float(twist_angle))
                return self.model.FeatureManager.CreateFeature(definition)

            attempts = (
                *(
                    (
                        # Native follow-path already rotates the section with the helix.
                        ('feature_data_follow_path', lambda: create_sweep_from_definition(0)),
                        (
                            'feature_data_normal_constant_twist',
                            lambda: create_sweep_from_definition(
                                SW_TWIST_CONTROL_NORMAL_CONSTANT_TWIST,
                                frenet_helix_twist,
                            ),
                        ),
                        (
                            'feature_data_normal_constant_reverse_twist',
                            lambda: create_sweep_from_definition(
                                SW_TWIST_CONTROL_NORMAL_CONSTANT_TWIST,
                                -frenet_helix_twist,
                            ),
                        ),
                        (
                            'feature_data_constant_twist',
                            lambda: create_sweep_from_definition(
                                8, frenet_helix_twist
                            ),
                        ),
                        (
                            'feature_data_constant_reverse_twist',
                            lambda: create_sweep_from_definition(
                                8, -frenet_helix_twist
                            ),
                        ),
                        (
                            'feature_data_keep_normal_constant',
                            lambda: create_sweep_from_definition(1),
                        ),
                        (
                            'legacy_normal_constant_twist',
                            lambda: self.model.FeatureManager.InsertProtrusionSwept4(
                                False, False,
                                SW_TWIST_CONTROL_NORMAL_CONSTANT_TWIST,
                                False, False, 0, 0, False,
                                0.0, 0.0, 0, 0,
                                False, False, True,
                                frenet_helix_twist,
                                True, False, 0.0, 0,
                            ),
                        ),
                    )
                    if frenet_helix_twist is not None
                    else ()
                ),
                # Graph operations are functional and create an independent body.
                # Asking SolidWorks to merge here makes the result depend on unrelated
                # intermediate bodies already present in the document.
                (
                    'legacy_follow_path_independent',
                    lambda: self.model.FeatureManager.InsertProtrusionSwept4(False, False, 0, False, False, 0, 0, False, 0.0, 0.0, 0.0, 0, False, False, True, 0, True, False, 0.0, 0),
                ),
                # Documented SolidWorks multi-path sweep settings retained as
                # compatibility fallbacks after the independent-body attempt.
                (
                    'legacy_follow_path_merge_scope',
                    lambda: self.model.FeatureManager.InsertProtrusionSwept4(False, False, 0, False, False, 0, 0, False, 0.0, 0.0, 0.0, 0, True, True, True, 0.0, True, False, 0.0, 0),
                ),
                (
                    'legacy_swept2_independent',
                    lambda: self.model.FeatureManager.InsertProtrusionSwept2(False, False, 0, False, False, 0, 0, False, 0.0, 0.0, 0.0, 0, False, False, True),
                ),
                (
                    'legacy_swept2_merge_scope',
                    lambda: self.model.FeatureManager.InsertProtrusionSwept2(False, False, 0, False, False, 0, 0, False, 0.0, 0.0, 0.0, 0, True, True, True),
                ),
            )
            for attempt_name, attempt in attempts:
                try:
                    candidate_feature = attempt()
                    if candidate_feature is not None:
                        candidate_body = self._capture_new_body(
                            before, candidate_feature
                        )
                        feature = candidate_feature
                        successful_sweep_body = candidate_body
                        successful_sweep_attempt = attempt_name
                        break
                except Exception as exc:
                    self.logs.append(f'sweep attempt failed for {node_id}: {exc}')
            if feature is None:
                try:
                    temp_body = self._create_swept_temp_body((
                        False, False, 0,
                        False, False, 0, 0,
                        False, 0.0, 0.0, 0,
                        0, 0.0, True,
                    ))
                    if temp_body is not None:
                        return self._create_feature_from_body(
                            temp_body, f'SimpleCAD_{node_id}_sweep'
                        )
                except Exception as exc:
                    self.logs.append(
                        f'temporary sweep body attempt failed for {node_id}: {exc}'
                    )
            if feature is not None:
                break
        if feature is None and helix_edge is not None:
            self.logs.append(
                f'native helix sweep failed for {node_id}; using a '
                'geometry-generated 3D B-spline path'
            )
            path_sketch = self._create_3d_path_sketch(
                self._sampled_helix_path(helix_edge),
                f'SimpleCADSketch_{node_id}_sampled_helix',
            )
            path_edge = None
            path_selection_kind = 'sampled_helix'
            path_segments = self._sketch_segments(path_sketch)
            for use_path_segments in (False, True):
                if use_path_segments and not path_segments:
                    continue
                self._clear_selection()
                if profile_sketch is None or not self._select_entity(profile_sketch, append=False, mark=1):
                    raise RuntimeError(f'Could not select the sweep profile for {node_id}')
                if use_path_segments:
                    for segment in path_segments:
                        if not self._select_entity(segment, append=True, mark=4):
                            raise RuntimeError(f'Could not select a sweep path segment for {node_id}')
                    if len(path_segments) > 1:
                        self._group_sweep_path_selection()
                elif not self._select_entity(path_sketch, append=True, mark=4):
                    raise RuntimeError(f'Could not select the sampled sweep path for {node_id}')
                selection_state = self._selection_state()
                attempt_states.append({
                    'path_selection': 'segments' if use_path_segments else path_selection_kind,
                    'segment_count': len(path_segments),
                    'selections': selection_state,
                })
                feature = None
                for attempt_name, attempt in (
                    *(
                        (
                            (
                                'sampled_normal_constant_twist',
                                lambda: self.model.FeatureManager.InsertProtrusionSwept4(
                                    False, False,
                                    SW_TWIST_CONTROL_NORMAL_CONSTANT_TWIST,
                                    False, False, 0, 0, False,
                                    0.0, 0.0, 0, 0,
                                    False, False, True,
                                    frenet_helix_twist,
                                    True, False, 0.0, 0,
                                ),
                            ),
                        )
                        if frenet_helix_twist is not None
                        else ()
                    ),
                    (
                        'sampled_follow_path_independent',
                        lambda: self.model.FeatureManager.InsertProtrusionSwept4(
                            False, False, 0, False, False, 0, 0, False,
                            0.0, 0.0, 0, 0, False, False, True, 0.0, True,
                            False, 0.0, 0,
                        ),
                    ),
                    (
                        'sampled_follow_path_merge_scope',
                        lambda: self.model.FeatureManager.InsertProtrusionSwept4(
                            False, False, 0, False, False, 0, 0, False,
                            0.0, 0.0, 0, 0, True, True, True, 0.0, True,
                            False, 0.0, 0,
                        ),
                    ),
                ):
                    try:
                        feature = attempt()
                        if feature is not None:
                            successful_sweep_attempt = attempt_name
                            break
                    except Exception as exc:
                        self.logs.append(
                            f'sampled sweep attempt failed for {node_id}: {exc}'
                        )
                if feature is None:
                    try:
                        temp_body = self._create_swept_temp_body((
                            False, False, 0,
                            False, False, 0, 0,
                            False, 0.0, 0.0, 0,
                            0, 0.0, True,
                        ))
                        if temp_body is not None:
                            return self._create_feature_from_body(
                                temp_body, f'SimpleCAD_{node_id}_sweep'
                            )
                    except Exception as exc:
                        self.logs.append(
                            f'temporary sampled sweep body attempt failed for {node_id}: {exc}'
                        )
                if feature is not None:
                    break
        if feature is None:
            raise SimpleCADUnsupportedOpError(
                f'SolidWorks sweep feature creation failed; attempts={attempt_states!r}; '
                f'logs={self.logs[-3:]!r}'
            )
        body = successful_sweep_body or self._capture_new_body(before, feature)
        self.logs.append(f'sweep {node_id} created by {successful_sweep_attempt or "unknown"}')
        return body

    def _copy_temp_body(self, body):
        # Prefer the caller's resolved proxy. A same-name body enumerated from
        # the document can refer to a different feature after chained fillets;
        # use fresh-name/bbox candidates only as fallbacks.
        bodies = [body]
        expected_name = self._body_name(body)
        expected_bbox = self._box_from_entity(body)
        expected_size = _distance(expected_bbox['min'], expected_bbox['max'])
        fresh_bodies = self._solid_bodies()
        same_name = [
            candidate for candidate in fresh_bodies
            if self._body_name(candidate) == expected_name
        ]
        bodies.extend(
            candidate for candidate in same_name
            if candidate is not body
        )
        if not same_name and expected_size > 1.0e-12 and fresh_bodies:
            best_body = min(
                fresh_bodies,
                key=lambda candidate: _bbox_score(
                    self._box_from_entity(candidate), expected_bbox
                ),
            )
            best_score = _bbox_score(
                self._box_from_entity(best_body), expected_bbox
            )
            if best_score <= max(1.0e-7, expected_size * 1.0e-7):
                bodies.append(best_body)
        try:
            typed_body = win32com.client.CastTo(body, 'IBody2')
            if typed_body is not None:
                bodies.append(typed_body)
        except Exception:
            pass

        errors = []
        for candidate in bodies:
            calls = (
                ('Copy', lambda candidate=candidate: candidate.Copy()),
                ('ICopy', lambda candidate=candidate: candidate.ICopy()),
                ('Copy2', lambda candidate=candidate: candidate.Copy2(False)),
                (
                    'DISPID 19',
                    lambda candidate=candidate: candidate._oleobj_.InvokeTypes(
                        19,
                        0,
                        pythoncom.DISPATCH_METHOD,
                        (pythoncom.VT_DISPATCH, 0),
                        (),
                    ),
                ),
                (
                    'DISPID 31',
                    lambda candidate=candidate: candidate._oleobj_.InvokeTypes(
                        31,
                        0,
                        pythoncom.DISPATCH_METHOD,
                        (pythoncom.VT_DISPATCH, 0),
                        (),
                    ),
                ),
            )
            for call_name, call in calls:
                try:
                    copied = call()
                    if copied is not None:
                        try:
                            return win32com.client.Dispatch(copied)
                        except Exception:
                            return copied
                    errors.append(f'{call_name}: returned None')
                except Exception as exc:
                    errors.append(f'{call_name}: {exc}')
        fresh_state = [
            (self._body_name(candidate), self._box_from_entity(candidate))
            for candidate in fresh_bodies
        ]
        self.logs.append(
            f'body copy attempts failed: expected_name={expected_name!r} '
            f'expected_bbox={expected_bbox!r} fresh={fresh_state!r} '
            f'attempts={errors!r}'
        )
        raise RuntimeError(
            f'Could not copy SolidWorks body; expected_name={expected_name!r}; '
            f'expected_bbox={expected_bbox!r}; fresh={fresh_state!r}; '
            f'attempts={errors!r}'
        )

    def _create_feature_from_body(self, temp_body, name):
        before = self._body_names()
        expected_bbox = self._box_from_entity(temp_body)
        feature = None
        for call in (
            lambda: self.model.CreateFeatureFromBody3(temp_body, False, 0),
            lambda: self.model.CreateFeatureFromBody3(temp_body, True, 0),
            lambda: self.model.CreateFeatureFromBody2(temp_body, False, 0),
            lambda: self.model.CreateFeatureFromBody(temp_body),
        ):
            try:
                feature = call()
                if feature is not None:
                    break
            except Exception:
                pass
        if feature is None:
            raise RuntimeError('SolidWorks CreateFeatureFromBody failed')
        try:
            feature.Name = str(name)
        except Exception:
            pass
        if not any(item['feature'] == str(name) for item in self.degraded_features):
            self._mark_degraded(name, 'Temporary solid body saved without an upstream feature dependency')
        return self._capture_new_body(
            before, feature, expected_bbox=expected_bbox
        )

    def _apply_transform_to_temp_body(self, temp_body, matrix_data):
        transform = None
        try:
            # The getter is a property under late binding and a method under
            # version-bound wrappers. CreateTransform uses the shared DISPID.
            math_utility = _maybe_call(self.sw.GetMathUtility)
            array_data = win32com.client.VARIANT(
                pythoncom.VT_ARRAY | pythoncom.VT_R8,
                [float(value) for value in matrix_data],
            )
            raw_transform = math_utility._oleobj_.InvokeTypes(
                1,
                0,
                pythoncom.DISPATCH_METHOD,
                (pythoncom.VT_DISPATCH, 0),
                ((pythoncom.VT_VARIANT, pythoncom.PARAMFLAG_FIN),),
                array_data,
            )
            if raw_transform is not None:
                transform = win32com.client.Dispatch(raw_transform)
        except Exception:
            transform = None
        if transform is None:
            raise RuntimeError('Could not create SolidWorks MathTransform')
        for call in (
            lambda: temp_body.ApplyTransform(transform),
            lambda: temp_body.Transform2(transform),
        ):
            try:
                result = call()
                if result is None or bool(result):
                    return temp_body
            except Exception:
                pass
        raise RuntimeError('Could not transform SolidWorks body')

    def _scale_body_feature(self, body, params, node_id):
        factors = _v3(params['factors'])
        uniform = factors[0] == factors[1] == factors[2]
        if min(factors) <= 0:
            raise SimpleCADUnsupportedOpError('SolidWorks native Scale currently requires positive factors')
        context = params.get('_scale_context') or {}
        axes = tuple(_v3(context.get(key, default)) for key, default in zip(
            ('x_axis', 'y_axis', 'z_axis'), ((1, 0, 0), (0, 1, 0), (0, 0, 1))
        ))
        center = _v3(context.get('origin'))
        for coordinate, axis in zip(params['center'], axes):
            center = _add(center, _mul(axis, coordinate))
        if not uniform and axes != ((1, 0, 0), (0, 1, 0), (0, 0, 1)):
            raise SimpleCADUnsupportedOpError('SolidWorks Scale currently requires world axes for unequal factors')
        name = f'SimpleCAD_{node_id}_scale'
        copied = self._transform_body_feature(body, _identity_matrix(), f'{name}_input')
        if any(item['feature'] == f'{name}_input' for item in self.degraded_features):
            raise RuntimeError('SolidWorks Scale could not copy its input as a native feature')
        before = self._body_names() - {self._body_name(copied)}
        input_box = self._box_from_entity(copied)
        expected_box = {key: tuple(origin + (value - origin) * factor
                                   for value, factor, origin in zip(point, factors, center))
                        for key, point in input_box.items()}
        self._clear_selection()
        try:
            frame = None
            scale_about = 1  # swScaleAboutOrigin
            if _norm(center) > 1e-9:
                frame = self.model.FeatureManager.CreateCoordinateSystemUsingNumericalValues(
                    True, *_pt_m(center), False, 0., 0., 0.,
                )
                if frame is None:
                    raise RuntimeError('SolidWorks could not create the Scale coordinate system')
                frame.Name = f'{name}_center'
                self._clear_selection()
                scale_about = 2  # swScaleAboutCoordinateSystem
            if not self._select_solid_body(copied, mark=1):
                raise RuntimeError('Could not select the copied SolidWorks body for Scale')
            if frame is not None and not self._select_entity(frame, append=True, mark=2):
                raise RuntimeError('Could not select the SolidWorks Scale coordinate system')
            feature = self.model.FeatureManager.InsertScale(scale_about, uniform, *factors)
        finally:
            self._clear_selection()
        if feature is None:
            raise RuntimeError('SolidWorks rejected native Scale')
        feature.Name = name
        result = self._capture_new_body(before, feature, expected_bbox=expected_box)
        limit = 1e-6 * max(1.0, _distance(expected_box['min'], expected_box['max']))
        if _bbox_score(self._box_from_entity(result), expected_box) > limit:
            raise RuntimeError('SolidWorks Scale result could not be rebound to its selected body')
        return result

    def _transform_body_feature(self, body, matrix_data, name, *, require_native=False, copy=True):
        if _is_identity_matrix(matrix_data):
            before = self._body_names()
            expected_bbox = self._box_from_entity(body)
            self._clear_selection()
            if self._select_solid_body(body, append=False, mark=1):
                feature = None
                for call in (
                    lambda: self.model.FeatureManager.InsertMoveCopyBody2(
                        0.0, 0.0, 0.0, 0.0,
                        0.0, 0.0, 0.0,
                        0.0, 0.0, 0.0,
                        True, 1,
                    ),
                    lambda: self.model.FeatureManager.InsertMoveCopyBody(
                        0.0, 0.0, 0.0, 0.0,
                        0.0, 0.0, 0.0,
                        0.0, 0.0, 0.0,
                        True, 1,
                    ),
                ):
                    try:
                        feature = call()
                        if feature is not None:
                            break
                    except Exception as exc:
                        self.logs.append(
                            f'native body-copy attempt failed for {name}: {exc}'
                        )
                self._clear_selection()
                if feature is not None:
                    try:
                        feature.Name = str(name)
                    except Exception:
                        pass
                    return self._capture_new_body(
                        before, feature, expected_bbox=expected_bbox
                    )
        # A pure translation can be represented by SolidWorks' native
        # Move/Copy Body feature. Prefer this live feature over the temporary
        # BRep/CreateFeatureFromBody fallback so upstream edits propagate
        # through translated leaves after the document is reopened.
        if _is_translation_matrix(matrix_data):
            before = self._body_names()
            if not copy:
                before = set(before) - {self._body_name(body)}
            expected_bbox = self._box_from_entity(body)
            self._clear_selection()
            if self._select_solid_body(body, append=False, mark=1):
                tx, ty, tz = (float(matrix_data[index]) for index in (9, 10, 11))
                canonical_delta = tuple(
                    value * M_TO_MM / MODEL_SCALE
                    for value in (tx, ty, tz)
                )
                if isinstance(expected_bbox, dict):
                    expected_bbox = {
                        key: tuple(
                            float(point[index]) + canonical_delta[index]
                            for index in range(3)
                        )
                        for key, point in expected_bbox.items()
                    }
                distance = math.sqrt(tx * tx + ty * ty + tz * tz)
                if distance <= 1.0e-15:
                    direction = (1.0, 0.0, 0.0)
                else:
                    direction = (
                        tx / distance, ty / distance, tz / distance
                    )
                native_feature = None
                for call in (
                    # SolidWorks' own Move Bodies example passes the XYZ
                    # displacement directly and leaves TransDist at zero.
                    # Graph transforms copy the input. A local placement can move
                    # its newly created solid before any branch sees that solid.
                    lambda: self.model.FeatureManager.InsertMoveCopyBody2(
                        tx, ty, tz, 0.0,
                        0.0, 0.0, 0.0,
                        0.0, 0.0, 0.0, copy, 1,
                    ),
                    lambda: self.model.FeatureManager.InsertMoveCopyBody(
                        tx, ty, tz, 0.0,
                        0.0, 0.0, 0.0,
                        0.0, 0.0, 0.0, copy, 1,
                    ),
                    lambda: self.model.FeatureManager.InsertMoveCopyBody2(
                        direction[0], direction[1], direction[2], distance,
                        0.0, 0.0, 0.0,
                        0.0, 0.0, 0.0, copy, 1,
                    ),
                    lambda: self.model.FeatureManager.InsertMoveCopyBody(
                        direction[0], direction[1], direction[2], distance,
                        0.0, 0.0, 0.0,
                        0.0, 0.0, 0.0, copy, 1,
                    ),
                ):
                    try:
                        native_feature = call()
                        if native_feature is not None:
                            break
                    except Exception as exc:
                        self.logs.append(
                            f'native translated body attempt failed for {name}: {exc}'
                        )
                self._clear_selection()
                if native_feature is not None:
                    try:
                        native_feature.Name = str(name)
                    except Exception:
                        pass
                    self.logs.append(f'{name} uses native Move/Copy Body translation')
                    return self._capture_new_body(
                        before, native_feature, expected_bbox=expected_bbox,
                        fallback_body=None if copy else body,
                    )
                self.logs.append(
                    f'native Move/Copy Body returned no feature for {name}; '
                    f'selection={self._selection_state()!r}; '
                    'falling back to static transform'
                )
            else:
                self.logs.append(
                    f'native translated body selection failed for {name}; '
                    'falling back to static transform'
                )
        else:
            self.logs.append(
                f'{name} transform is not a pure translation; using static fallback'
            )
        if require_native:
            raise SimpleCADUnsupportedOpError(f'SolidWorks could not create native Move/Copy Body {name}')
        temp_body = self._copy_temp_body(body)
        self._apply_transform_to_temp_body(temp_body, matrix_data)
        self._mark_degraded(name, 'static_transform')
        return self._create_feature_from_body(temp_body, name)

    def _rotate_body_feature(self, body, axis, angle_degrees, origin, name, *, require_native=False):
        axis = _unit(axis)
        matrix_data = _rotation_matrix(axis, angle_degrees, origin)
        principal_index = None
        principal_sign = 1.0
        for index in range(3):
            if (
                abs(abs(axis[index]) - 1.0) <= 1.0e-10
                and all(abs(axis[other]) <= 1.0e-10 for other in range(3) if other != index)
            ):
                principal_index = index
                principal_sign = 1.0 if axis[index] >= 0.0 else -1.0
                break
        if principal_index is None:
            return self._rotate_about_direction(body, axis, angle_degrees, origin, name)
        if abs(float(angle_degrees)) <= 1e-12:
            return self._transform_body_feature(body, _identity_matrix(), name, require_native=require_native)

        expected_probe = self._copy_temp_body(body)
        self._apply_transform_to_temp_body(expected_probe, matrix_data)
        expected_bbox = self._box_from_entity(expected_probe)
        before = self._body_names()
        self._clear_selection()
        if self._select_solid_body(body, append=False, mark=1):
            rotation_point = _pt_m(origin)
            rotation_angles = [0.0, 0.0, 0.0]
            # The late-bound SolidWorks COM call exposes the three rotation
            # values in Z/Y/X axis order on this API version. A direct probe
            # with a non-symmetric body verifies that argument 0 rotates about
            # world Z and argument 2 about world X.
            rotation_angles[
                _solidworks_rotation_angle_index(principal_index)
            ] = (
                math.radians(float(angle_degrees)) * principal_sign
            )
            feature = None
            for call in (
                lambda: self.model.FeatureManager.InsertMoveCopyBody2(
                    0.0, 0.0, 0.0, 0.0,
                    rotation_point[0], rotation_point[1], rotation_point[2],
                    rotation_angles[0], rotation_angles[1], rotation_angles[2],
                    True, 1,
                ),
                lambda: self.model.FeatureManager.InsertMoveCopyBody(
                    0.0, 0.0, 0.0, 0.0,
                    rotation_point[0], rotation_point[1], rotation_point[2],
                    rotation_angles[0], rotation_angles[1], rotation_angles[2],
                    True, 1,
                ),
            ):
                try:
                    feature = call()
                    if feature is not None:
                        break
                except Exception as exc:
                    self.logs.append(
                        f'native rotated body attempt failed for {name}: {exc}'
                    )
            self._clear_selection()
            if feature is not None:
                try:
                    feature.Name = str(name)
                except Exception:
                    pass
                self.logs.append(f'{name} uses native Move/Copy Body rotation')
                return self._capture_new_body(
                    before, feature, expected_bbox=expected_bbox
                )
        self.logs.append(
            f'native Move/Copy Body rotation failed for {name}; '
            'using static fallback'
        )
        if require_native:
            raise SimpleCADUnsupportedOpError(f'SolidWorks could not create native rotation {name}')
        temp_body = self._copy_temp_body(body)
        self._apply_transform_to_temp_body(temp_body, matrix_data)
        self._mark_degraded(name, 'static_transform')
        return self._create_feature_from_body(temp_body, name)

    def _feature_shell(self, params, inputs, node_id):
        upstream = self._body_from_value(self._first_output(inputs[0]))
        # Keep shell attached to the live upstream body for the same reason as
        # fillet/chamfer: an identity Move/Copy snapshot breaks downstream
        # propagation when an earlier native feature is edited after reopen.
        source = upstream
        source_bbox = self._box_from_entity(source)
        selectors = []
        for selector_id in params.get('selected_face_node_ids') or []:
            payload = self.selection_payloads.get(str(selector_id))
            if payload:
                selectors.append(payload.get('params') or {})
        if not selectors:
            for item in params.get('selected_faces') or []:
                if isinstance(item, dict):
                    selectors.append(item.get('selector_hint') or item)
        face_signatures = [
            (face, self._face_signature(face))
            for face in self._body_faces(source)
        ]
        if os.environ.get('SIMPLECAD_SW_TRACE_SELECTIONS') == '1':
            print('SIMPLECAD_SW_SHELL_GSM=' + json.dumps({
                'selectors': selectors,
                'candidates': [signature for _face, signature in face_signatures],
            }), flush=True)
        faces = [
            _best_by_geometry(face_signatures, selector, 'face')
            for selector in selectors
        ]
        self._clear_selection()
        for index, face in enumerate(faces):
            selection = _maybe_call(self.model.SelectionManager.CreateSelectData)
            selection.Mark = 1
            if not face.Select4(index > 0, selection):
                raise RuntimeError('Could not select SolidWorks face for shell')
        before = self._body_names()
        existing = {self._feature_identity(item) for item in self._features({'Shell'})}
        thickness = _as_m(params.get('thickness', 0.0))
        self.model.InsertFeatureShell(thickness, False)
        created = [item for item in self._features({'Shell'})
                   if self._feature_identity(item) not in existing]
        if len(created) != 1:
            raise RuntimeError('SolidWorks shell feature creation failed')
        feature = created[0]
        feature.Name = f'SimpleCAD_{node_id}_shell'
        return self._capture_new_body(
            before, feature, expected_bbox=source_bbox
        )

    def _features(self, type_names=None):
        wanted = set(type_names or [])
        features = []
        try:
            feature = _maybe_call(self.model.FirstFeature)
        except Exception:
            feature = None
        guard = 0
        while feature is not None and guard < 10000:
            guard += 1
            try:
                type_name = str(_maybe_call(feature.GetTypeName2))
            except Exception:
                type_name = ''
            if not wanted or type_name in wanted:
                features.append(feature)
            try:
                feature = _maybe_call(feature.GetNextFeature)
            except Exception:
                break
        return features

    def _feature_identity(self, feature):
        try:
            return str(feature.GetID())
        except Exception:
            pass
        try:
            return str(feature.Name)
        except Exception:
            return str(id(feature))


__all__ = ["FeatureRuntimeMixin"]
