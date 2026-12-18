"""SolidWorks runtime fragment: SketchRuntimeMixin."""


class SketchRuntimeMixin:
    def _sketch_segments(self, sketch_feature):
        feature_id = self._feature_identity(sketch_feature)
        registered = self.sketch_segments.get(feature_id)
        if registered:
            return list(registered)
        sketch = None
        for getter_name in ('GetSpecificFeature2', 'GetSpecificFeature'):
            try:
                sketch = _maybe_call(getattr(sketch_feature, getter_name))
                if sketch is not None:
                    break
            except Exception:
                sketch = None
        if sketch is None:
            return []
        try:
            segments = _maybe_call(sketch.GetSketchSegments)
        except Exception:
            segments = None
        if not segments:
            return []
        return list(segments) if isinstance(segments, (list, tuple)) else [segments]

    def _sketch_contours(self, sketch_feature):
        """Return sketch contours without depending on their returned order."""
        sketch = None
        for getter_name in ('GetSpecificFeature2', 'GetSpecificFeature'):
            try:
                sketch = _maybe_call(getattr(sketch_feature, getter_name))
                if sketch is not None:
                    break
            except Exception:
                sketch = None
        if sketch is None:
            return []
        try:
            contours = _maybe_call(sketch.GetSketchContours)
        except Exception:
            contours = None
        if not contours:
            return []
        return list(contours) if isinstance(contours, (list, tuple)) else [contours]

    def _sketch_regions(self, sketch_feature):
        sketch = None
        for getter_name in ('GetSpecificFeature2', 'GetSpecificFeature'):
            try:
                sketch = _maybe_call(getattr(sketch_feature, getter_name))
                if sketch is not None:
                    break
            except Exception:
                sketch = None
        if sketch is None:
            return []
        try:
            regions = _maybe_call(sketch.GetSketchRegions)
        except Exception:
            regions = None
        if not regions:
            return []
        return list(regions) if isinstance(regions, (list, tuple)) else [regions]

    def _sketch_segment_endpoint_gaps(self, sketch_feature):
        def point_coords(segment, getter_names):
            for getter_name in getter_names:
                try:
                    point = _maybe_call(getattr(segment, getter_name))
                except Exception:
                    continue
                if point is None:
                    continue
                if isinstance(point, (list, tuple)) and len(point) >= 3:
                    return tuple(float(value) for value in point[:3])
                try:
                    return (float(point.X), float(point.Y), float(point.Z))
                except Exception:
                    pass
            return None

        endpoints = []
        for segment in self._sketch_segments(sketch_feature):
            endpoints.append((
                point_coords(segment, ('GetStartPoint2', 'GetStartPoint')),
                point_coords(segment, ('GetEndPoint2', 'GetEndPoint')),
            ))
        gaps = []
        if endpoints:
            for index, (_start, end) in enumerate(endpoints):
                next_start = endpoints[(index + 1) % len(endpoints)][0]
                gap = None
                if end is not None and next_start is not None:
                    gap = _distance(end, next_start)
                gaps.append({
                    'after': index,
                    'end': end,
                    'next_start': next_start,
                    'gap_m': gap,
                })
        return gaps

    def _reference_plane_normal(self, feature):
        try:
            ref_plane = _maybe_call(feature.GetSpecificFeature2)
            transform = ref_plane.Transform
            data = tuple(float(value) for value in transform.ArrayData)
            if len(data) >= 9:
                return _unit((data[6], data[7], data[8]))
        except Exception:
            pass
        return None

    def _select_plane(self, axis):
        axis = _unit(axis)
        abs_axis = [abs(axis[0]), abs(axis[1]), abs(axis[2])]
        dominant = abs_axis.index(max(abs_axis))
        self._clear_selection()
        planes = []
        for index, feature in enumerate(self._features({'RefPlane'})):
            normal = self._reference_plane_normal(feature)
            score = 1.0e9
            if normal is not None:
                score = 1.0 - abs(_dot(normal, axis))
            elif index == {2: 0, 1: 1, 0: 2}.get(dominant, 0):
                score = 0.0
            planes.append((score, index, feature))
        for _score, _index, feature in sorted(planes, key=lambda item: (item[0], item[1])):
            try:
                if feature.Select2(False, 0):
                    if os.environ.get('SIMPLECAD_SW_TRACE_SKETCHES') == '1':
                        try:
                            _n = _maybe_call(getattr(feature, 'Name'))
                        except Exception:
                            _n = '?'
                        self.logs.append(
                            f'PLANE_TRACE _select_plane picked {_n!r} '
                            f'(score={_score:.3f}, idx={_index})'
                        )
                    selected_normal = self._reference_plane_normal(feature)
                    if selected_normal is None:
                        selected_normal = tuple(
                            1.0 if index == dominant else 0.0
                            for index in range(3)
                        )
                    return dominant, selected_normal
            except Exception:
                pass
        # Standard part planes can remain selectable by name even when the
        # feature-tree COM enumerator is temporarily stale.
        named_planes = (
            ('Front Plane', (0.0, 0.0, 1.0)),
            ('Top Plane', (0.0, 1.0, 0.0)),
            ('Right Plane', (1.0, 0.0, 0.0)),
        )
        for _name, normal in sorted(
            named_planes,
            key=lambda item: 1.0 - abs(_dot(item[1], axis)),
        ):
            try:
                if self.model.Extension.SelectByID2(
                    _name, 'PLANE', 0.0, 0.0, 0.0,
                    False, 0, _empty_dispatch(), 0,
                ):
                    return dominant, normal
            except Exception:
                pass
        raise RuntimeError('Could not select a SolidWorks base plane')

    def _select_profile_plane(self, axis, offset, name=None):
        dominant, base_normal = self._select_plane(axis)
        if abs(float(offset)) <= 1.0e-9:
            return dominant, base_normal
        before = {
            self._feature_identity(feature)
            for feature in self._features({'RefPlane'})
        }
        constraint = 8 | (256 if float(offset) < 0.0 else 0)
        ref_plane = self.model.FeatureManager.InsertRefPlane(
            constraint,
            _as_m(abs(float(offset))),
            0,
            0.0,
            0,
            0.0,
        )
        if ref_plane is None:
            raise RuntimeError('SolidWorks did not create the profile offset plane')
        self._clear_selection()
        new_planes = [
            feature
            for feature in self._features({'RefPlane'})
            if self._feature_identity(feature) not in before
        ]
        selected = False
        selected_normal = None
        for plane in reversed(new_planes):
            if name and len(new_planes) == 1:
                plane.Name = name
            if self._select_entity(plane, append=False):
                selected = True
                selected_normal = self._reference_plane_normal(plane)
                break
        if not selected:
            selected = self._select_entity(ref_plane, append=False)
            selected_normal = self._reference_plane_normal(ref_plane)
        if not selected:
            raise RuntimeError('Could not select the generated profile offset plane')
        return dominant, selected_normal or base_normal

    def _profile_edges(self, profile):
        if isinstance(profile, dict) and profile.get('kind') == 'face':
            edges = []
            outer = profile.get('outer') or {}
            edges.extend(outer.get('edges') or [])
            for inner in profile.get('inners') or []:
                edges.extend(inner.get('edges') or [])
            return edges
        if isinstance(profile, dict) and profile.get('kind') == 'wire':
            return profile.get('edges') or []
        if isinstance(profile, dict) and profile.get('kind') == 'edge':
            return [profile]
        raise RuntimeError('Expected a SimpleCAD profile edge/wire/face payload')

    def _profile_normal(self, profile, fallback=(0.0, 0.0, 1.0)):
        hint = fallback
        if isinstance(profile, dict) and isinstance(profile.get('normal'), (list, tuple)):
            hint = profile.get('normal')
        points = self._profile_points(profile)
        if len(points) >= 3:
            origin = points[0]
            axis_point = max(points[1:], key=lambda point: _distance(point, origin))
            axis = _sub(axis_point, origin)
            normal_point = max(
                points[1:],
                key=lambda point: _norm(_cross(axis, _sub(point, origin))),
            )
            normal = _cross(axis, _sub(normal_point, origin))
            if _norm(normal) > 1.0e-9:
                normal = _unit(normal, hint)
                if _dot(normal, _unit(hint)) < 0.0:
                    normal = _mul(normal, -1.0)
                return normal
        for edge in self._profile_edges(profile):
            if edge.get('type') in {'circle', 'angle_arc'}:
                return _unit(edge.get('normal') or hint, hint)
        return _unit(hint)

    def _profile_points(self, profile):
        points = []
        for edge in self._profile_edges(profile):
            for value in self._edge_points_payload(edge):
                if not isinstance(value, (list, tuple)) or len(value) != 3:
                    continue
                point = _v3(value)
                if not any(_distance(point, existing) <= 1.0e-9 for existing in points):
                    points.append(point)
        return points

    def _profile_frame(self, profile, normal_hint):
        points = self._profile_points(profile)
        if len(points) < 3:
            raise RuntimeError('A planar SolidWorks profile requires at least three geometric points')
        origin = points[0]
        axis_point = max(points[1:], key=lambda point: _distance(point, origin))
        axis_vector = _sub(axis_point, origin)
        span = _norm(axis_vector)
        if span <= 1.0e-9:
            raise RuntimeError('SolidWorks profile plane has no stable geometric span')
        normal = self._profile_normal(profile, normal_hint)
        x_axis = _sub(axis_vector, _mul(normal, _dot(axis_vector, normal)))
        if _norm(x_axis) <= 1.0e-9:
            x_axis, _unused = _plane_axes(normal)
        else:
            x_axis = _unit(x_axis)
        y_axis = _unit(_cross(normal, x_axis))
        max_plane_error = max(abs(_dot(_sub(point, origin), normal)) for point in points)
        tolerance = max(1.0e-7, span * 1.0e-7)
        if max_plane_error > tolerance:
            raise RuntimeError(
                f'SolidWorks profile is not planar; geometric deviation={max_plane_error}'
            )
        return origin, x_axis, y_axis, normal, span

    def _edge_points_payload(self, edge):
        edge_type = edge.get('type')
        if edge_type == 'line':
            return [edge.get('start'), edge.get('end')]
        if edge_type == 'circle':
            center = _v3(edge.get('center'))
            radius = float(edge.get('radius', 1.0))
            x_axis = edge.get('_kernel_x_axis')
            y_axis = edge.get('_kernel_y_axis')
            if x_axis is None or y_axis is None:
                x_axis, y_axis = _plane_axes(
                    edge.get('normal') or (0.0, 0.0, 1.0)
                )
            else:
                x_axis = _unit(x_axis)
                y_axis = _unit(y_axis)
            return [
                center,
                _add(center, _mul(x_axis, radius)),
                _add(center, _mul(y_axis, radius)),
            ]
        if edge_type == 'angle_arc':
            center = _v3(edge.get('center'))
            radius = float(edge.get('radius', 1.0))
            start_angle = float(edge.get('start_angle', 0.0))
            end_angle = float(edge.get('end_angle', 0.0))
            normal = edge.get('normal') or (0.0, 0.0, 1.0)
            return [
                center,
                _angle_arc_world_point(
                    center,
                    radius,
                    start_angle,
                    normal,
                    edge.get('_kernel_x_axis'),
                    edge.get('_kernel_y_axis'),
                ),
                _angle_arc_world_point(
                    center,
                    radius,
                    end_angle,
                    normal,
                    edge.get('_kernel_x_axis'),
                    edge.get('_kernel_y_axis'),
                ),
            ]
        if edge_type == 'three_point_arc':
            return [edge.get('start'), edge.get('middle'), edge.get('end')]
        if edge_type == 'ellipse':
            return [edge['center'], edge['major'], edge['minor']]
        if edge_type == 'spline':
            return list(edge.get('controls') or [])
        return []

    def _plane_mapping(self, axis, profile=None):
        normal = _unit(axis)
        abs_axis = [abs(normal[0]), abs(normal[1]), abs(normal[2])]
        dominant = abs_axis.index(max(abs_axis))
        points = []
        if profile is not None:
            for edge in self._profile_edges(profile):
                points.extend(self._edge_points_payload(edge))
        if dominant == 2:
            offset = points[0][2] if points else 0.0
            return dominant, normal, offset, lambda p: (float(p[0]), float(p[1]))
        if dominant == 1:
            offset = points[0][1] if points else 0.0
            return dominant, normal, offset, lambda p: (float(p[0]), -float(p[2]))
        offset = points[0][0] if points else 0.0
        return dominant, normal, offset, lambda p: (-float(p[2]), float(p[1]))

    def _select_fixed_profile_plane(self, profile, normal_hint):
        origin, x_axis, y_axis, normal, span = profile.get('profile_frame') or self._profile_frame(profile, normal_hint)
        source = profile.get('source_sketch')
        if source is not None:
            origin = source['origin']
            x_axis, y_axis = source['axes']
        point_x = _add(origin, _mul(x_axis, span))
        point_y = _add(origin, _mul(y_axis, span))

        def point_variant(point):
            return win32com.client.VARIANT(
                pythoncom.VT_ARRAY | pythoncom.VT_R8,
                list(_pt_m(point)),
            )

        self._clear_selection()
        ref_plane = self.model.CreatePlaneFixed2(
            point_variant(origin),
            point_variant(point_x),
            point_variant(point_y),
            False,
        )
        if ref_plane is None:
            raise RuntimeError('SolidWorks did not create the geometry-defined profile plane')
        if not self._select_entity(ref_plane, append=False):
            raise RuntimeError('Could not select the geometry-defined SolidWorks profile plane')

        def mapper(point):
            relative = _sub(_v3(point), origin)
            return _dot(relative, x_axis), _dot(relative, y_axis)

        return normal, mapper

    def _ellipse_geometry_from_spline(self, edge, mapper):
        controls = list(edge.get('controls') or [])
        weights = list(edge.get('weights') or [])
        knots = [float(value) for value in (edge.get('knots') or [])]
        multiplicities = [int(value) for value in (edge.get('multiplicities') or [])]
        if (
            int(edge.get('degree', 3)) != 2
            or bool(edge.get('periodic'))
            or len(controls) != 9
            or len(weights) != 9
            or len(knots) != 5
            or knots[-1] <= knots[0]
            or any(abs((value - knots[0]) / (knots[-1] - knots[0]) - index / 4.0) > 1e-10 for index, value in enumerate(knots))
            or multiplicities != [3, 2, 2, 2, 3]
        ):
            return None
        corner_weight = math.sqrt(0.5)
        for index, weight in enumerate(weights):
            expected = 1.0 if index % 2 == 0 else corner_weight
            if abs(float(weight) - expected) > 1.0e-9:
                return None

        points = [tuple(float(value) for value in mapper(_v3(point))) for point in controls]

        def add2(first, second):
            return (first[0] + second[0], first[1] + second[1])

        def sub2(first, second):
            return (first[0] - second[0], first[1] - second[1])

        def mul2(point, scalar):
            return (point[0] * scalar, point[1] * scalar)

        def distance2(first, second):
            delta = sub2(first, second)
            return math.hypot(delta[0], delta[1])

        center_a = mul2(add2(points[0], points[4]), 0.5)
        center_b = mul2(add2(points[2], points[6]), 0.5)
        scale = max(
            1.0,
            max(distance2(point, center_a) for point in points),
        )
        tolerance = max(1.0e-8, scale * 1.0e-8)
        if distance2(points[0], points[8]) > tolerance:
            return None
        if distance2(center_a, center_b) > tolerance:
            return None
        center = mul2(add2(center_a, center_b), 0.5)
        first_axis = sub2(points[0], center)
        second_axis = sub2(points[2], center)
        first_radius = math.hypot(first_axis[0], first_axis[1])
        second_radius = math.hypot(second_axis[0], second_axis[1])
        if first_radius <= tolerance or second_radius <= tolerance:
            return None
        if abs(first_axis[0] * second_axis[0] + first_axis[1] * second_axis[1]) > tolerance * scale:
            return None
        expected_corners = (
            add2(center, add2(first_axis, second_axis)),
            add2(center, add2(mul2(first_axis, -1.0), second_axis)),
            add2(center, add2(mul2(first_axis, -1.0), mul2(second_axis, -1.0))),
            add2(center, add2(first_axis, mul2(second_axis, -1.0))),
        )
        if any(
            distance2(points[index], expected) > tolerance
            for index, expected in zip((1, 3, 5, 7), expected_corners)
        ):
            return None
        if first_radius >= second_radius:
            major = add2(center, first_axis)
            minor = add2(center, second_axis)
        else:
            major = add2(center, second_axis)
            minor = add2(center, first_axis)
        return center, major, minor

    def _create_exact_spline_segment(self, sketch, edge, mapper=None):
        controls = list(edge.get('controls') or [])
        knots = [float(value) for value in (edge.get('knots') or [])]
        multiplicities = [int(value) for value in (edge.get('multiplicities') or [])]
        weights = [float(value) for value in (edge.get('weights') or [])]
        if len(controls) < 2 or not knots or len(knots) != len(multiplicities):
            return None

        full_knots = []
        for knot, multiplicity in zip(knots, multiplicities):
            full_knots.extend([float(knot)] * max(0, int(multiplicity)))
        if not full_knots:
            return None
        knot_min = min(full_knots)
        knot_span = max(full_knots) - knot_min
        if knot_span <= 1.0e-15:
            return None
        # ISplineParamData requires knot values in [0, 1]. SimpleCAD stores
        # the canonical B-spline parameterization, which can use any finite
        # affine knot range.
        full_knots = [(value - knot_min) / knot_span for value in full_knots]

        # Unit weights keep the SolidWorks vertex weight editor available after reopen.
        if not weights and edge.get('editable_weights') and not edge.get('periodic'):
            weights = [1.0] * len(controls)
        rational = len(weights) == len(controls) and (
            edge.get('editable_weights') or any(abs(w-1.) > 1.e-12 for w in weights)
        )
        closed = bool(edge.get('periodic')) or (
            multiplicities[0] >= int(edge.get('degree', 3)) + 1
            and multiplicities[-1] >= int(edge.get('degree', 3)) + 1
            and _distance(_v3(controls[0]), _v3(controls[-1])) <= 1e-9
        )
        control_values = []
        for index, point in enumerate(controls):
            if mapper is None:
                px, py, pz = _pt_m(point)
            else:
                x, y = mapper(_v3(point))
                px, py, pz = _as_m(x), _as_m(y), 0.0
            if rational:
                # ISplineParamData takes Cartesian coordinates and a separate weight.
                control_values.extend([px, py, pz, float(weights[index])])
            else:
                control_values.extend([px, py, pz])

        param_data = None
        try:
            raw = sketch._oleobj_.InvokeTypes(
                83,
                0,
                pythoncom.DISPATCH_METHOD,
                (pythoncom.VT_DISPATCH, 0),
                (),
            )
            if raw is not None:
                param_data = win32com.client.Dispatch(raw)
        except Exception:
            try:
                param_data = sketch.CreateSplineParamData()
            except Exception:
                param_data = None
        if param_data is None:
            return None

        def put_i4(dispid, value):
            try:
                param_data._oleobj_.InvokeTypes(
                    dispid,
                    0,
                    pythoncom.DISPATCH_PROPERTYPUT,
                    (pythoncom.VT_EMPTY, 0),
                    ((pythoncom.VT_I4, pythoncom.PARAMFLAG_FIN),),
                    int(value),
                )
            except Exception:
                names = {1: 'Dimension', 2: 'Order', 3: 'Periodic', 4: 'ControlPointsCount'}
                setattr(param_data, names[dispid], int(value))

        put_i4(1, 4 if rational else 3)
        put_i4(2, int(edge.get('degree', 3)) + 1)
        put_i4(3, 1 if edge.get('periodic') else 0)
        put_i4(4, len(controls))

        control_data = win32com.client.VARIANT(
            pythoncom.VT_ARRAY | pythoncom.VT_R8,
            control_values,
        )
        knot_data = win32com.client.VARIANT(
            pythoncom.VT_ARRAY | pythoncom.VT_R8,
            full_knots,
        )

        def set_array(dispid, method_name, values):
            try:
                return bool(param_data._oleobj_.InvokeTypes(
                    dispid,
                    0,
                    pythoncom.DISPATCH_METHOD,
                    (pythoncom.VT_BOOL, 0),
                    ((pythoncom.VT_VARIANT, pythoncom.PARAMFLAG_FIN),),
                    values,
                ))
            except Exception:
                return bool(getattr(param_data, method_name)(values))

        if not set_array(19, 'SetControlPoints', control_data):
            raise RuntimeError('SolidWorks rejected B-spline control points')
        if not set_array(20, 'SetKnotPoints', knot_data):
            raise RuntimeError('SolidWorks rejected B-spline knots')

        segments = None
        try:
            segments = sketch._oleobj_.InvokeTypes(
                84,
                0,
                pythoncom.DISPATCH_METHOD,
                (pythoncom.VT_VARIANT, 0),
                ((pythoncom.VT_DISPATCH, pythoncom.PARAMFLAG_FIN),),
                param_data,
            )
        except Exception:
            segments = sketch.CreateSplinesByEqnParams2(param_data)
        if not segments:
            return None
        if isinstance(segments, (list, tuple)):
            segment = list(segments)[0]
        else:
            segment = segments
        try:
            return win32com.client.Dispatch(segment)
        except Exception:
            return segment

    def _draw_edge(self, sketch, edge, mapper):
        if (edge.get('kind') == 'edge' and edge.get('input') is not None
                and edge.get('source_ref')):
            source = self._referenced_output(edge['source_ref'])
            if source.get('kind') == 'wire':
                edge = self._selected_wire_edge_payload(edge, 'SolidWorks profile boundary')
        edge_type = edge.get('type')
        if edge_type == 'line':
            sx, sy = mapper(_v3(edge.get('start')))
            ex, ey = mapper(_v3(edge.get('end')))
            return sketch.CreateLine(_as_m(sx), _as_m(sy), 0.0, _as_m(ex), _as_m(ey), 0.0)
        if edge_type == 'circle':
            center = _v3(edge.get('center'))
            radius = float(edge.get('radius', 1.0))
            x_axis = edge.get('_kernel_x_axis')
            if x_axis is None:
                x_axis, _unused_y_axis = _plane_axes(
                    edge.get('normal') or (0.0, 0.0, 1.0)
                )
            radius_point = _add(center, _mul(_unit(x_axis), radius))
            cx, cy = mapper(center)
            px, py = mapper(radius_point)
            try:
                return sketch.CreateCircle(
                    _as_m(cx), _as_m(cy), 0.0,
                    _as_m(px), _as_m(py), 0.0,
                )
            except Exception:
                return sketch.CreateCircleByRadius(
                    _as_m(cx), _as_m(cy), 0.0, _as_m(radius)
                )
        if edge_type == 'angle_arc':
            center = _v3(edge.get('center'))
            radius = float(edge.get('radius', 1.0))
            start_angle = float(edge.get('start_angle', 0.0))
            end_angle = float(edge.get('end_angle', 0.0))
            span = (end_angle - start_angle) % (2.0 * math.pi)
            if span <= 1.0e-12 and abs(end_angle - start_angle) > 1.0e-12:
                span = 2.0 * math.pi
            middle_angle = start_angle + 0.5 * span
            normal = edge.get('normal') or (0.0, 0.0, 1.0)
            arc_axes = (
                edge.get('_kernel_x_axis'),
                edge.get('_kernel_y_axis'),
            )
            start = _angle_arc_world_point(
                center, radius, start_angle, normal, *arc_axes
            )
            middle = _angle_arc_world_point(
                center, radius, middle_angle, normal, *arc_axes
            )
            end = _angle_arc_world_point(
                center, radius, end_angle, normal, *arc_axes
            )
            sx, sy = mapper(start)
            mx, my = mapper(middle)
            ex, ey = mapper(end)
            return sketch.Create3PointArc(
                _as_m(sx), _as_m(sy), 0.0,
                _as_m(ex), _as_m(ey), 0.0,
                _as_m(mx), _as_m(my), 0.0,
            )
        if edge_type == 'three_point_arc':
            sx, sy = mapper(_v3(edge.get('start')))
            mx, my = mapper(_v3(edge.get('middle')))
            ex, ey = mapper(_v3(edge.get('end')))
            # SolidWorks expects start, end, point-on-arc; SimpleCAD and FreeCAD
            # represent the same arc as start, point-on-arc, end.
            return sketch.Create3PointArc(
                _as_m(sx), _as_m(sy), 0.0,
                _as_m(ex), _as_m(ey), 0.0,
                _as_m(mx), _as_m(my), 0.0,
            )
        if edge_type == 'ellipse':
            coordinates = []
            for point in (edge['center'], edge['major'], edge['minor']):
                x, y = mapper(point)
                coordinates.extend((_as_m(x), _as_m(y), 0.0))
            return sketch.CreateEllipse(*coordinates)
        if edge_type == 'spline':
            ellipse = self._ellipse_geometry_from_spline(edge, mapper)
            if ellipse is not None:
                center, major, minor = ellipse
                return sketch.CreateEllipse(
                    _as_m(center[0]), _as_m(center[1]), 0.0,
                    _as_m(major[0]), _as_m(major[1]), 0.0,
                    _as_m(minor[0]), _as_m(minor[1]), 0.0,
                )
            coords = []
            for point in edge.get('controls') or []:
                x, y = mapper(_v3(point))
                coords.extend([_as_m(x), _as_m(y), 0.0])
            if len(coords) >= 6:
                try:
                    segment = self._create_exact_spline_segment(sketch, edge, mapper)
                    if segment is not None:
                        return segment
                except Exception as exc:
                    if edge.get('require_exact_spline'):
                        raise
                    self.logs.append(f'exact B-spline creation failed: {exc}')
                if edge.get('require_exact_spline'):
                    raise SimpleCADUnsupportedOpError('SolidWorks rejected the degree, knots, poles or weights of the exact spline')
                point_data = win32com.client.VARIANT(
                    pythoncom.VT_ARRAY | pythoncom.VT_R8,
                    coords,
                )
                try:
                    previous_add_to_db = bool(sketch.AddToDB)
                except Exception:
                    previous_add_to_db = True
                try:
                    sketch.AddToDB = False
                except Exception:
                    pass
                try:
                    for dispid, arg_types, args in (
                        (
                            69,
                            (
                                (pythoncom.VT_VARIANT, pythoncom.PARAMFLAG_FIN),
                                (pythoncom.VT_BOOL, pythoncom.PARAMFLAG_FIN),
                            ),
                            (point_data, True),
                        ),
                        (
                            37,
                            ((pythoncom.VT_VARIANT, pythoncom.PARAMFLAG_FIN),),
                            (point_data,),
                        ),
                    ):
                        try:
                            raw_segment = sketch._oleobj_.InvokeTypes(
                                dispid,
                                0,
                                pythoncom.DISPATCH_METHOD,
                                (pythoncom.VT_DISPATCH, 0),
                                arg_types,
                                *args,
                            )
                            if raw_segment is not None:
                                return win32com.client.Dispatch(raw_segment)
                        except Exception:
                            pass
                    return None
                finally:
                    try:
                        sketch.AddToDB = previous_add_to_db
                    except Exception:
                        pass
        if edge_type == 'helix':
            raise SimpleCADUnsupportedOpError('SolidWorks helix edge construction is not yet supported')
        raise SimpleCADUnsupportedOpError(f'Unsupported profile edge type for SolidWorks sketch: {edge_type}')

    def _draw_3d_edge(self, sketch, edge):
        edge_type = edge.get('type')
        if edge_type == 'point':
            return sketch.CreatePoint(*_pt_m(edge['point']))
        if edge_type == 'line':
            start = _pt_m(edge.get('start'))
            end = _pt_m(edge.get('end'))
            return sketch.CreateLine(*start, *end)
        if edge_type in {'angle_arc', 'three_point_arc'}:
            if edge_type == 'angle_arc':
                center = _v3(edge.get('center'))
                radius = float(edge.get('radius', 1.0))
                start_angle = float(edge.get('start_angle', 0.0))
                end_angle = float(edge.get('end_angle', 0.0))
                span = (end_angle - start_angle) % (2.0 * math.pi)
                if span <= 1.0e-12 and abs(end_angle - start_angle) > 1.0e-12:
                    span = 2.0 * math.pi
                normal = edge.get('normal') or (0.0, 0.0, 1.0)
                arc_axes = (
                    edge.get('_kernel_x_axis'),
                    edge.get('_kernel_y_axis'),
                )
                start = _angle_arc_world_point(
                    center, radius, start_angle, normal, *arc_axes
                )
                middle = _angle_arc_world_point(
                    center,
                    radius,
                    start_angle + 0.5 * span,
                    normal,
                    *arc_axes,
                )
                end = _angle_arc_world_point(
                    center, radius, end_angle, normal, *arc_axes
                )
            else:
                start = _v3(edge.get('start'))
                middle = _v3(edge.get('middle'))
                end = _v3(edge.get('end'))
            return sketch.Create3PointArc(*_pt_m(start), *_pt_m(end), *_pt_m(middle))
        if edge_type == 'spline':
            controls = [_v3(point) for point in (edge.get('controls') or [])]
            if len(controls) < 2:
                raise RuntimeError('A SolidWorks 3D B-spline requires at least two control points')
            try:
                segment = self._create_exact_spline_segment(sketch, edge)
                if segment is not None:
                    return segment
            except Exception as exc:
                if edge.get('require_exact_spline'):
                    raise
                self.logs.append(f'exact 3D B-spline creation failed: {exc}')
            if edge.get('require_exact_spline'):
                raise SimpleCADUnsupportedOpError('SolidWorks rejected the degree, knots, poles or weights of the exact spline')
            point_data = win32com.client.VARIANT(
                pythoncom.VT_ARRAY | pythoncom.VT_R8,
                [coordinate for point in controls for coordinate in _pt_m(point)],
            )
            try:
                return sketch.CreateSpline2(point_data, True)
            except Exception:
                return sketch.CreateSpline(point_data)
        if edge_type == 'helix':
            raise SimpleCADUnsupportedOpError('SolidWorks helix path construction is handled separately')
        raise SimpleCADUnsupportedOpError(
            f'Unsupported 3D sweep path edge type for SolidWorks: {edge_type}'
        )

    def _create_3d_path_sketch(self, path, name):
        before_sketches = {
            self._feature_identity(feature)
            for feature in self._features({'3DProfileFeature'})
        }
        self._clear_selection()
        sketch_mgr = self.model.SketchManager
        sketch_mgr.Insert3DSketch(True)
        active_sketch = sketch_mgr.ActiveSketch
        if active_sketch is None:
            raise RuntimeError('SolidWorks did not enter 3D path sketch edit mode')
        created_segments = []
        try:
            sketch_mgr.AddToDB = True
            try:
                sketch_mgr.DisplayWhenAdded = False
            except Exception:
                pass
            for edge in self._profile_edges(path):
                entity = self._draw_3d_edge(sketch_mgr, edge)
                if entity is None:
                    raise RuntimeError(
                        f'SolidWorks rejected a 3D path {edge.get("type", "edge")} entity'
                    )
                created_segments.append(entity)
        finally:
            try:
                sketch_mgr.AddToDB = False
                sketch_mgr.DisplayWhenAdded = True
            except Exception:
                pass
            sketch_mgr.Insert3DSketch(True)

        sketch_feature = None
        try:
            sketch_feature = _maybe_call(active_sketch.GetFeature)
        except Exception:
            pass
        new_sketches = [
            feature
            for feature in self._features({'3DProfileFeature'})
            if self._feature_identity(feature) not in before_sketches
        ]
        if new_sketches:
            sketch_feature = new_sketches[-1]
        if sketch_feature is None:
            raise RuntimeError('SolidWorks did not persist the generated 3D path sketch')
        try:
            sketch_feature.Name = str(name)
        except Exception:
            pass
        self.sketch_segments[self._feature_identity(sketch_feature)] = created_segments
        return sketch_feature

    def _create_profile_sketch(
        self,
        profile,
        axis,
        name,
        *,
        use_profile_offset=False,
        revolve_axis=None,
    ):
        profile_normal = self._profile_normal(profile, axis)
        if profile.get('kind') == 'face' and profile.get('outer', {}).get('kind') == 'wire':
            def source_edges(loop, loop_index):
                edges = []
                for edge_index, edge in enumerate(loop.get('edges') or ()):
                    source_ref = edge.get('source_ref')
                    if edge.get('kind') == 'edge' and edge.get('input') is not None and source_ref:
                        source = self._referenced_output(source_ref)
                        if source.get('kind') == 'wire':
                            edge = self._selected_wire_edge_payload(
                                edge, f'{name}_loop_{loop_index}_edge_{edge_index}',
                            )
                    edges.append(edge)
                return dict(loop, edges=edges)

            profile = dict(
                profile,
                outer=source_edges(profile['outer'], 0),
                inners=[source_edges(loop, index + 1)
                        for index, loop in enumerate(profile.get('inners') or ())],
            )
        axes = (profile.get('source_sketch') or {}).get('axes', ())
        fixed_frame = bool(profile.get('profile_frame')) or any(
            max(map(abs, vector)) < 1.0 - 1e-10 for vector in (profile_normal, *axes)
        )
        workplane = profile.get('workplane')
        primitive_center = profile.get('primitive_center')
        plane_name = f'{name}_offset_plane' if primitive_center is not None else None
        if workplane is not None:
            self._clear_selection()
            if not self._select_entity(workplane):
                raise RuntimeError(f'Could not select the source workplane for {name}')
            _dominant = max(range(3), key=lambda index: abs(float(axis[index])))
            _normal = self._reference_plane_normal(workplane) or profile_normal
            offset = 0.
        elif fixed_frame:
            _dominant = max(range(3), key=lambda index: abs(float(axis[index])))
            _normal, mapper = self._select_fixed_profile_plane(profile, axis)
            offset = 0.0
        else:
            _dominant, _requested_normal, offset, mapper = self._plane_mapping(
                axis, profile
            )
            if use_profile_offset:
                _dominant, _normal = self._select_profile_plane(axis, offset, plane_name)
            else:
                _dominant, _normal = self._select_plane(axis)
        before_sketches = {
            self._feature_identity(feature)
            for feature in self._features({'ProfileFeature', '3DProfileFeature'})
        }
        if os.environ.get('SIMPLECAD_SW_TRACE_SKETCHES') == '1':
            _trace_pts = []
            for _edge in self._profile_edges(profile)[:1]:
                _trace_pts.extend(self._edge_points_payload(_edge)[:2])
            self.logs.append(
                f'SKETCH_TRACE create name={name} first_pts={_trace_pts!r} '
                f'fixed_frame={fixed_frame}'
            )
        sketch_mgr = self.model.SketchManager
        sketch_mgr.InsertSketch(True)
        active_sketch = sketch_mgr.ActiveSketch
        if active_sketch is None:
            raise RuntimeError('SolidWorks did not enter profile sketch edit mode')
        try:
            # A reference plane's in-plane axes/origin are owned by SolidWorks.
            # Project through its actual transform, not assumed Top/Right-plane axes.
            if use_profile_offset or fixed_frame or workplane is not None:
                transform = _maybe_call(active_sketch.ModelToSketchTransform)
                matrix = tuple(float(v) for v in _maybe_call(transform.ArrayData))
                if len(matrix) < 13:
                    raise RuntimeError('SolidWorks returned an incomplete model-to-sketch transform')
                def mapper(point):
                    point_m = _pt_m(point)
                    local = [
                        matrix[12] * sum(point_m[j] * matrix[j * 3 + i] for j in range(3)) + matrix[9 + i]
                        for i in range(3)
                    ]
                    if abs(local[2]) > max(1e-9, max(abs(v) for v in point_m) * 1e-7):
                        raise RuntimeError(f'Profile point lies outside its SolidWorks sketch plane: distance_m={local[2]!r}')
                    return local[0] * M_TO_MM / MODEL_SCALE, local[1] * M_TO_MM / MODEL_SCALE
            if primitive_center is not None and not (fixed_frame or workplane is not None):
                node_id, center = primitive_center
                local = mapper(center)
                bindings = self.primitive_center_dimensions.setdefault(node_id, {})
                for index, coordinate in enumerate(center):
                    if abs(coordinate) <= 1e-9:
                        continue
                    if index == _dominant:
                        if use_profile_offset and math.isclose(offset, coordinate, abs_tol=1e-9):
                            bindings[index] = (plane_name, 'D1')
                        continue
                    unit = tuple(1. if axis_index == index else 0. for axis_index in range(3))
                    shifted = mapper(_add(center, unit))
                    for i, dimension in enumerate(('CenterX', 'CenterY')):
                        if (abs(abs(shifted[i] - local[i]) - 1.) <= 1e-8
                                and math.isclose(abs(local[i]), abs(coordinate), abs_tol=1e-8)):
                            bindings[index] = (name, dimension)
            try:
                sketch_mgr.AddToDB = True
                try:
                    sketch_mgr.DisplayWhenAdded = False
                except Exception:
                    pass
                created_segments = []
                edges = self._profile_edges(profile)
                if 'box_dimensions' in profile:
                    created_segments = self._draw_box_rectangle(sketch_mgr, mapper, profile['box_dimensions'])
                else:
                    for edge in edges:
                        entity = self._draw_edge(sketch_mgr, edge, mapper)
                        if entity is None:
                            raise RuntimeError(
                                f'SolidWorks rejected a profile {edge.get("type", "edge")} entity'
                            )
                        created_segments.append(entity)
                    if 'source_sketch' in profile:
                        construction = profile['source_sketch']['construction']
                        reference_segments = []
                        for edge in construction:
                            entity = self._draw_edge(sketch_mgr, edge, mapper)
                            if entity is None:
                                raise RuntimeError(f'SolidWorks rejected construction entity {edge["sketch_entity_id"]}')
                            segment = _solidworks_interface(entity, 'ISketchSegment', self.actual_type_library)
                            segment.ConstructionGeometry = True
                            reference_segments.append(segment)
                        if (profile.get('constraints') or profile.get('source_sketch_param_exprs')
                                or profile.get('origin_reference') is not None):
                            self._apply_source_sketch_constraints(
                                profile, [*edges, *construction], [*created_segments, *reference_segments],
                                sketch_mgr, mapper, name,
                            )
                        if profile.get('boundary_width') and workplane is None and not fixed_frame:
                            sketch_mgr.AddToDB = False
                            lines = [_solidworks_interface(s, 'ISketchSegment', self.actual_type_library)
                                     for s in created_segments]
                            for i,line in enumerate(lines):
                                self._select_sketch_entities(line)
                                self.model.SketchAddConstraints('sgVERTICAL2D' if i%2 else 'sgHORIZONTAL2D')
                            self._select_sketch_entities(lines[3])
                            self.model.SketchAddConstraints('sgFIXED')
                            x,y = mapper(edges[0]['start'])
                            width = profile['boundary_width']
                            self._add_sketch_dimension(self.model.AddHorizontalDimension2,(lines[0],),
                                (_as_m(x+width/2),_as_m(y-6.),0.),_as_m(width),'BoundaryWidth')
                    else:
                        if profile.get('join_line_loops'):
                            sketch_mgr.AddToDB = False
                            segment_index = 0
                            for loop in [profile['outer'], *profile['inners']]:
                                end = segment_index + len(loop['edges'])
                                self._join_sketch_lines(sketch_mgr, created_segments[segment_index:end])
                                segment_index = end
                        self._apply_radial_constraints(profile, edges, created_segments, name)
                    self._record_profile_bindings(profile, edges, created_segments, mapper, name)
                axis_entity = None
                if revolve_axis is not None:
                    axis_origin, axis_direction = revolve_axis
                    points = []
                    for edge in self._profile_edges(profile):
                        points.extend(self._edge_points_payload(edge))
                    span = max(
                        [
                            _distance(point, axis_origin)
                            for point in points
                            if isinstance(point, (list, tuple))
                        ]
                        or [1.0]
                    )
                    span = max(1.0, span * 1.25)
                    first = _sub(axis_origin, _mul(_unit(axis_direction), span))
                    second = _add(axis_origin, _mul(_unit(axis_direction), span))
                    x1, y1 = mapper(first)
                    x2, y2 = mapper(second)
                    axis_entity = sketch_mgr.CreateCenterLine(
                        _as_m(x1), _as_m(y1), 0.0,
                        _as_m(x2), _as_m(y2), 0.0,
                    )
                    if axis_entity is None:
                        raise RuntimeError('SolidWorks rejected the revolve construction axis')
                    if 'cylinder_generator' in profile:
                        self._constrain_cylinder_generator(sketch_mgr, mapper, created_segments[0],
                                                           axis_entity, profile)
            finally:
                try:
                    sketch_mgr.AddToDB = False
                    sketch_mgr.DisplayWhenAdded = True
                except Exception:
                    pass
        finally:
            if sketch_mgr.ActiveSketch is not None:
                sketch_mgr.InsertSketch(True)
        sketch_feature = None
        try:
            sketch_feature = _maybe_call(active_sketch.GetFeature)
        except Exception:
            sketch_feature = None
        sketches = self._features({'ProfileFeature', '3DProfileFeature'})
        new_sketches = [
            feature for feature in sketches
            if self._feature_identity(feature) not in before_sketches
        ]
        if new_sketches:
            sketch_feature = new_sketches[-1]
        elif sketches:
            sketch_feature = sketches[-1]
        if sketch_feature is None:
            raise RuntimeError('SolidWorks did not persist the generated profile sketch')
        try:
            sketch_feature.Name = str(name)
        except Exception:
            pass
        self.sketch_segments[self._feature_identity(sketch_feature)] = created_segments
        return sketch_feature, offset, _dominant, _normal, axis_entity

    def _join_sketch_lines(self, sketch, segments):
        def endpoints(segment):
            line = _solidworks_interface(segment, 'ISketchLine', self.actual_type_library)
            return [_solidworks_interface(_maybe_call(getter), 'ISketchPoint', self.actual_type_library)
                    for getter in (line.GetStartPoint2, line.GetEndPoint2)]

        points = [endpoints(segment) for segment in segments]
        for index, (_, end) in enumerate(points):
            start = points[(index + 1) % len(points)][0]
            if end.GetID() != start.GetID():
                self._add_sketch_relation(sketch, 9, end, start, check_allowed=True)

    def _select_sketch_entities(self, *entities):
        self._clear_selection()
        for index, entity in enumerate(entities):
            if not self._select_entity(entity, append=bool(index)):
                raise RuntimeError('SolidWorks could not select a sketch entity for its constraint')

    def _add_sketch_relation(self, sketch, kind, *entities, check_allowed=False):
        active = _solidworks_interface(sketch.ActiveSketch, 'ISketch', self.actual_type_library)
        manager = _solidworks_interface(active.RelationManager, 'ISketchRelationManager',
                                        self.actual_type_library)
        refs = win32com.client.VARIANT(pythoncom.VT_ARRAY | pythoncom.VT_DISPATCH,
                                      [entity._oleobj_ for entity in entities])
        if check_allowed and kind not in (manager.GetAllowedRelations(refs) or ()):
            raise RuntimeError(f'SolidWorks cannot apply sketch relation {kind} to these entities')
        relation = manager.AddRelation(refs, kind)
        if relation is None:
            raise RuntimeError(f'SolidWorks rejected sketch relation {kind}')
        if int(_maybe_call(active.GetConstrainedStatus)) > 3:
            manager.DeleteRelation(relation)
            raise RuntimeError(f'SolidWorks sketch relation {kind} conflicts with the other constraints')
        return manager, relation

    def _add_sketch_dimension(self, add, entities, anchor, value, name=None, *, driving=True,
                              allow_reference=False):
        self._select_sketch_entities(*entities)
        input_on_create = 10  # swInputDimValOnCreate
        preference = self.sw.GetUserPreferenceToggle(input_on_create)
        try:
            self.sw.SetUserPreferenceToggle(input_on_create, False)
            display = add(*anchor)
        finally:
            self.sw.SetUserPreferenceToggle(input_on_create, preference)
            self._clear_selection()
        if display is None:
            raise RuntimeError(f'SolidWorks could not add native sketch dimension {name!r}')
        dimension = display.GetDimension2(0)
        if not driving:
            if int(dimension.DrivenState) != 1:
                dimension.DrivenState = 1  # swDimensionDriven
            if int(dimension.DrivenState) != 1:
                raise RuntimeError(f'SolidWorks did not retain reference dimension {name!r}')
            if name:
                dimension.Name = name
            return dimension
        if name:
            dimension.Name = name
        if int(dimension.DrivenState) != 2:  # swDimensionDriving
            if allow_reference and int(dimension.DrivenState) == 1:
                return None
            raise RuntimeError(f'SolidWorks created a reference dimension for {name!r}')
        if not math.isclose(float(dimension.SystemValue), value, rel_tol=1e-8, abs_tol=1e-12):
            dimension.SystemValue = value
        if not math.isclose(float(dimension.SystemValue), value, rel_tol=1e-7, abs_tol=1e-10):
            raise RuntimeError(f'SolidWorks rejected native sketch dimension {name!r}')
        return dimension

    def _constrain_sketch_center(self, sketch, point, local, anchor):
        if max(abs(value) for value in local) <= 1e-10:
            self._add_sketch_relation(sketch, 17, point)  # FIXED
        else:
            origin = self._fixed_sketch_point(sketch, 0., 0.)
            for coordinate, add, name, align in zip(
                local[:2], (self.model.AddHorizontalDimension2, self.model.AddVerticalDimension2),
                ('CenterX', 'CenterY'), (26, 25),  # VERTPOINTS, HORIZPOINTS
            ):
                if abs(coordinate) <= 1e-10:
                    self._add_sketch_relation(sketch, align, origin, point)
                else:
                    self._add_sketch_dimension(add, (origin, point), anchor, abs(coordinate), name)
        self._clear_selection()

    def _fixed_sketch_point(self, sketch, x, y):
        # With inference enabled, CreatePoint can snap to the sketch origin or
        # another entity and add a relation before the explicit FIXED relation.
        previous = bool(sketch.AddToDB)
        sketch.AddToDB = True
        try:
            raw = sketch.CreatePoint(x, y, 0.)
        finally:
            sketch.AddToDB = previous
        if raw is None:
            raise RuntimeError('SolidWorks could not create an independent sketch datum point')
        point = _solidworks_interface(raw, 'ISketchPoint', self.actual_type_library)
        self._add_sketch_relation(sketch, 17, point)
        return point

    def _draw_box_rectangle(self, sketch, mapper, dimensions):
        center, width, height = dimensions
        cx, cy = map(_as_m, mapper(center))
        local = (cx, cy, 0.)
        self._clear_selection()
        def cast(value, name):
            return _solidworks_interface(value, name, self.actual_type_library)

        half_x, half_y = _as_m(width / 2.), _as_m(height / 2.)
        corners = [(cx + x, cy + y, 0.) for x, y in
                   ((-half_x, -half_y), (half_x, -half_y), (half_x, half_y), (-half_x, half_y))]
        # Explicit segments avoid the solver-selected relations of CreateCenterRectangle.
        contour = [sketch.CreateLine(*start, *end) for start, end in zip(corners, corners[1:] + corners[:1])]
        diagonal = sketch.CreateCenterLine(*corners[0], *corners[2])
        midpoint = sketch.CreatePoint(*local)
        if any(entity is None for entity in (*contour, diagonal, midpoint)):
            raise RuntimeError('SolidWorks could not create a native centered rectangle')
        sketch.AddToDB = False
        self._join_sketch_lines(sketch, contour)
        for index, segment in enumerate(contour):
            self._add_sketch_relation(sketch, 4 if index % 2 == 0 else 5, cast(segment, 'ISketchSegment'))
        centerline = cast(diagonal, 'ISketchLine')
        for index, endpoint in ((0, centerline.GetStartPoint2), (2, centerline.GetEndPoint2)):
            corner = cast(_maybe_call(cast(contour[index], 'ISketchLine').GetStartPoint2), 'ISketchPoint')
            point = cast(_maybe_call(endpoint), 'ISketchPoint')
            self._add_sketch_relation(sketch, 9, point, corner)
        anchor = _pt_m(_add(center, (width * 0.6, height * 0.6, 0.)))
        center_point = cast(midpoint, 'ISketchPoint')
        self._constrain_sketch_center(sketch, center_point, local, anchor)
        self._add_sketch_relation(sketch, 12, center_point, cast(diagonal, 'ISketchSegment'))  # ATMIDDLE
        for segment, size, add, label in (
            (contour[0], width, self.model.AddHorizontalDimension2, 'BoxWidth'),
            (contour[1], height, self.model.AddVerticalDimension2, 'BoxHeight'),
        ):
            self._add_sketch_dimension(add, (cast(segment, 'ISketchSegment'),), anchor, _as_m(size), label)
        active = cast(sketch.ActiveSketch, 'ISketch')
        if int(_maybe_call(active.GetConstrainedStatus)) != 3:  # swSketchFullyConstrained
            raise RuntimeError('SolidWorks did not fully constrain the box sketch')
        sketch.AddToDB = True
        return contour

    def _source_sketch_entities(self, source, edges, segments, sketch, mapper):
        # Driving sketch dimensions can move a spline pole by a fraction of
        # a micron relative to its source point.  Match within SolidWorks'
        # sketch tolerance so the endpoint can receive a live coincidence
        # relation instead of leaving an open contour.
        spline_endpoint_tolerance_m = 1.0e-6

        def cast(value, name):
            return _solidworks_interface(value, name, self.actual_type_library)

        refs = {}
        points = {}
        for edge, segment in zip(edges, segments):
            identifier = edge['sketch_entity_id']
            entity = source['entities'][identifier]
            refs[identifier, 'geometry'] = segment
            kind = entity['kind']
            getters = ()
            if kind == 'line':
                curve = cast(segment, 'ISketchLine')
                getters = (('start', 'GetStartPoint2'), ('end', 'GetEndPoint2'))
            elif kind in ('circle', 'arc'):
                curve = cast(segment, 'ISketchArc')
                getters = (('center', 'GetCenterPoint2'),)
                if kind == 'arc':
                    getters += (('start', 'GetStartPoint2'), ('end', 'GetEndPoint2'))
            elif kind == 'ellipse':
                curve = cast(segment, 'ISketchEllipse')
                getters = (('center', 'GetCenterPoint2'), ('major', 'GetMajorPoint2'),
                           ('minor', 'GetMinorPoint2'))
            elif kind == 'bspline':
                curve = cast(segment, 'ISketchSpline')
                spline_points = [cast(point, 'ISketchPoint') for point in _maybe_call(curve.GetPoints2) or ()]
                for part in ('start', 'end'):
                    point_id = entity.get(part)
                    if point_id is None:
                        continue
                    local = tuple(map(_as_m, mapper(source['points'][point_id])))
                    matches = [
                        point for point in spline_points
                        if math.dist(local, (point.X, point.Y)) <= spline_endpoint_tolerance_m
                    ]
                    if os.environ.get('SIMPLECAD_SW_TRACE_SKETCHES') == '1':
                        nearest = min(
                            (math.dist(local, (point.X, point.Y)), point)
                            for point in spline_points
                        ) if spline_points else (None, None)
                        print(
                            'SIMPLECAD_SW_SPLINE_ENDPOINT=' + json.dumps({
                                'entity': identifier,
                                'part': part,
                                'expected_m': local,
                                'match_count': len(matches),
                                'nearest_distance_m': nearest[0],
                                'nearest_m': ((float(nearest[1].X), float(nearest[1].Y))
                                              if nearest[1] is not None else None),
                            }, sort_keys=True),
                            flush=True,
                        )
                    if len(matches) == 1:
                        refs[identifier, part] = matches[0]
                        points.setdefault(point_id, []).append(matches[0])
            for part, getter in getters:
                point = cast(_maybe_call(getattr(curve, getter)), 'ISketchPoint')
                # Create3PointArc can reverse its endpoints to maintain its sweep.
                if kind == 'arc' and part in ('start', 'end'):
                    other = 'end' if part == 'start' else 'start'
                    local = (point.X, point.Y)
                    candidate = lambda key: tuple(map(_as_m, mapper(source['points'][entity[key]])))
                    if math.dist(local, candidate(other)) < math.dist(local, candidate(part)):
                        part = other
                refs[identifier, part] = point
                points.setdefault(entity[part], []).append(point)
        for identifier, candidates in points.items():
            first = candidates[0]
            for point in candidates[1:]:
                if point.GetID() != first.GetID():
                    self._add_sketch_relation(sketch, 9, first, point)  # COINCIDENT
            refs[identifier, 'geometry'] = first
        return refs

    def _apply_source_sketch_constraints(self, profile, edges, segments, sketch, mapper, name):
        source = profile['source_sketch']
        refs = self._source_sketch_entities(source, edges, segments, sketch, mapper)
        # A datum point can be isolated. A point belonging to an unsupported
        # curve must remain unbound until that curve has a native point mapping.
        curve_points = {entity.get(part) for entity in source['entities'].values()
                        for part in ('start', 'end', 'center', 'major', 'minor')}
        curve_points.update(p.get('point_id', p.get('point'))
                            for entity in source['entities'].values()
                            for p in (entity.get('control_points') or ()) if isinstance(p, dict))
        origin = mapper(source['origin'])
        axes = []
        for axis in source['axes']:
            vector = tuple(a - b for a, b in zip(mapper(_add(source['origin'], axis)), origin))
            direction = max(range(2), key=lambda index: abs(vector[index]))
            axes.append(direction if abs(vector[1 - direction]) <= 1e-8 else None)
        active = _solidworks_interface(sketch.ActiveSketch, 'ISketch', self.actual_type_library)
        sketch.AddToDB = False
        bindings = self.sketch_constraint_dimensions.setdefault(profile['source_sketch_node'], {})
        constraints = list(enumerate(profile['constraints']))
        for _, constraint in constraints:
            for target in constraint.get('targets') or ():
                entity_id = target['entity_id']
                key = (entity_id, target.get('subentity', 'geometry'))
                if (key in refs or entity_id not in source['points']
                        or entity_id in curve_points):
                    continue
                x, y = map(_as_m, mapper(source['points'][entity_id]))
                sketch.AddToDB = True
                try:
                    raw = sketch.CreatePoint(x, y, 0.)
                    if raw is not None:
                        refs[key] = _solidworks_interface(
                            raw, 'ISketchPoint', self.actual_type_library,
                        )
                finally:
                    sketch.AddToDB = False
        geometry_plan = self._source_sketch_geometry_plan(profile, source, refs)
        linked_origins = set()
        fixed_origin_points = {
            item['entity_id']
            for _, constraint in constraints if constraint['kind'] == 'fix'
            for item in constraint['targets']
        }
        origin_reference = profile.get('origin_reference')
        if origin_reference is not None:
            for key, coords in source['points'].items():
                point = refs.get((key, 'geometry'))
                if (point is None or key in fixed_origin_points
                        or _distance(coords, source['origin']) > 1e-8):
                    continue
                try:
                    self._add_sketch_relation(sketch, 9, point, origin_reference, check_allowed=True)
                    linked_origins.add(key)
                except (RuntimeError, ValueError, pythoncom.com_error) as error:
                    self._mark_degraded(name, f'No live coincidence with the workplane origin: {error}')
        mapped_entity_ids = {entity_id for entity_id, _subentity in refs}
        for index, constraint in sorted(constraints, key=lambda item: (
            'value' in item[1], not item[1].get('driving', True),
        )):
            kind = constraint['kind']
            identifier = constraint['id']
            target_ids = [ref['entity_id'] for ref in constraint.get('targets') or ()]
            represented_targets = [target_id for target_id in target_ids
                                   if target_id in mapped_entity_ids]
            if target_ids and not represented_targets:
                continue
            if len(represented_targets) != len(target_ids):
                self._mark_degraded(
                    name,
                    f'sketch constraint {identifier!r} spans separate native profiles',
                )
                continue
            if kind == 'fix' and all(ref['entity_id'] in linked_origins for ref in constraint['targets']):
                continue
            if kind == 'fix' and all(
                    ref['entity_id'] in geometry_plan['skip_fix_points']
                    for ref in constraint['targets']):
                continue
            try:
                targets = [refs[ref['entity_id'], ref.get('subentity', 'geometry')]
                           for ref in constraint['targets']]
                label = constraint.get('native_name') or f'Constraint{index + 1}'
                sign = self._apply_source_sketch_constraint(sketch, constraint, targets, refs, axes, source, label)
                if sign is not None:
                    bindings.setdefault(index, []).append((f'{label}@{name}', sign))
            except (KeyError, ValueError, RuntimeError, pythoncom.com_error) as error:
                self._mark_degraded(name, f"frozen sketch constraint {identifier!r} ({kind}): {error}")
        self._apply_source_sketch_geometry_dimensions(
            profile, source, refs, sketch, mapper, name, geometry_plan,
        )
        self._apply_source_circle_dimensions(profile, edges, refs, name)
        if int(_maybe_call(active.GetConstrainedStatus)) > 3:
            raise RuntimeError(f'SolidWorks sketch {name} could not solve its native constraints')
        sketch.AddToDB = True

    def _apply_source_circle_dimensions(self, profile, edges, refs, name):
        source = profile['source_sketch']
        expressions = {item['expr_id']: item for item in
                       (self.payload.get('expression_graph') or {}).get('nodes', ())}
        entity_order = profile.get('source_sketch_entity_order') or ()
        entity_bindings = (profile.get('source_sketch_param_exprs') or {}).get('entities') or ()
        cache = {}
        # A circle's input radius seeds the solve when an explicit size or
        # fixed-geometry constraint controls it.
        constrained = {
            target['entity_id']
            for constraint in profile['constraints']
            if constraint['kind'] in ('radius', 'diameter', 'fix')
            and constraint.get('driving', True)
            for target in constraint['targets']
            if target.get('subentity', 'geometry') == 'geometry'
        }
        circles = {edge['sketch_entity_id']: edge for edge in edges if edge['type'] == 'circle'}
        for identifier, item in zip(entity_order, entity_bindings):
            edge = circles.get(identifier)
            if edge is None or identifier in constrained or not item:
                continue
            binding = item.get('radius')
            if not isinstance(binding, dict) or 'expr_id' not in binding:
                continue
            form = self._source_length_form(binding['expr_id'], expressions, cache)
            radius = edge['radius']
            if (form is None or not form[0]
                    or not math.isclose(radius, float(source['entities'][identifier]['radius']),
                                        rel_tol=1e-8, abs_tol=1e-9)):
                continue
            label = f'SourceRadius_{identifier}'
            anchor = _pt_m(_add(edge['center'], _mul(source['axes'][0], radius * 1.5)))
            try:
                dimension = self._add_sketch_dimension(
                    self.model.AddRadialDimension2, (refs[identifier, 'geometry'],),
                    anchor, _as_m(radius), label, allow_reference=True,
                )
            except (RuntimeError, pythoncom.com_error) as error:
                self._mark_degraded(name, str(error))
                continue
            if dimension is None:
                self._mark_degraded(name, f'{label} remains a reference dimension')
                continue
            dimensions = self.sketch_geometry_dimensions.setdefault(profile['source_sketch_node'], {})
            entry = dimensions.setdefault(identifier, {}).setdefault('radius', [])
            entry.append((name, str(_maybe_call(dimension.Name)), radius, 1.))

    def _source_sketch_geometry_plan(self, profile, source, refs):
        expression_nodes = (self.payload.get('expression_graph') or {}).get('nodes') or []
        expressions = {item['expr_id']: item for item in expression_nodes}
        expression_cache = {}
        raw_bindings = (profile.get('source_sketch_param_exprs') or {}).get('entities') or ()
        entity_order = profile.get('source_sketch_entity_order') or list(source['entities'])
        point_forms = {}
        available_points = {
            identifier for identifier, part in refs
            if part == 'geometry' and identifier in source['points']
        }
        point_ids = [identifier for identifier, entity in source['entities'].items()
                     if entity.get('kind') == 'point' and identifier in available_points]

        def coordinate(identifier, axis):
            point = source['points'][identifier]
            relative = _sub(point, source['origin'])
            return _dot(relative, source['axes'][0 if axis == 'x' else 1])

        for index, identifier in enumerate(entity_order):
            entity = source['entities'].get(identifier)
            if (entity is None or entity.get('kind') != 'point'
                    or identifier not in available_points or index >= len(raw_bindings)):
                continue
            raw = raw_bindings[index] or {}
            for axis in ('x', 'y'):
                binding = raw.get(axis)
                if not isinstance(binding, dict) or 'expr_id' not in binding:
                    continue
                form = self._source_length_form(binding['expr_id'], expressions, expression_cache)
                if form is not None and form[0]:
                    point_forms[identifier, axis] = {
                        'binding': binding,
                        'form': form,
                        'coordinate': coordinate(identifier, axis),
                    }

        parents = {axis: {identifier: identifier for identifier in point_ids}
                   for axis in ('x', 'y')}

        def find(axis, identifier):
            parent = parents[axis][identifier]
            if parent != identifier:
                parents[axis][identifier] = find(axis, parent)
            return parents[axis][identifier]

        def join(axis, first, second):
            if first in parents[axis] and second in parents[axis]:
                parents[axis][find(axis, second)] = find(axis, first)

        for constraint in profile.get('constraints') or ():
            kind = constraint.get('kind')
            targets = [item.get('entity_id') for item in constraint.get('targets') or ()]
            if kind in ('horizontal', 'vertical') and len(targets) == 1:
                entity = source['entities'].get(targets[0], {})
                pair = (entity.get('start'), entity.get('end'))
                join('y' if kind == 'horizontal' else 'x', *pair)
            elif kind in ('points_horizontal', 'points_vertical') and len(targets) == 2:
                join('y' if kind == 'points_horizontal' else 'x', *targets)
            elif kind in ('coincident', 'connect') and len(targets) == 2:
                join('x', *targets)
                join('y', *targets)

        components = {axis: {} for axis in ('x', 'y')}
        for axis in ('x', 'y'):
            for identifier in point_ids:
                components[axis].setdefault(find(axis, identifier), []).append(identifier)

        fixed_points = set()
        for constraint in profile.get('constraints') or ():
            if constraint.get('kind') == 'fix':
                fixed_points.update(
                    item.get('entity_id') for item in constraint.get('targets') or ()
                    if item.get('entity_id') in source['points']
                )
        skip_fix_points = {
            identifier for identifier in fixed_points
            if any((identifier, axis) in point_forms for axis in ('x', 'y'))
        }

        constraint_bindings = (profile.get('source_sketch_param_exprs') or {}).get('constraints') or ()
        distance_edges = []

        def form_for(identifier, axis):
            point = point_forms.get((identifier, axis))
            if point is not None:
                return point['form']
            return ({}, coordinate(identifier, axis))

        def scaled_form(form, factor):
            terms, offset = form
            return ({key: value * factor for key, value in terms.items()}, offset * factor)

        def same_form(first, second):
            first_terms, first_offset = first
            second_terms, second_offset = second
            keys = first_terms.keys() | second_terms.keys()
            return (all(math.isclose(first_terms.get(key, 0.), second_terms.get(key, 0.),
                                     rel_tol=1e-8, abs_tol=1e-8) for key in keys)
                    and math.isclose(first_offset, second_offset, rel_tol=1e-8, abs_tol=1e-8))

        for index, constraint in enumerate(profile.get('constraints') or ()):
            kind = constraint.get('kind')
            if kind not in ('distance_x', 'distance_y') or not constraint.get('driving', True):
                continue
            targets = [item.get('entity_id') for item in constraint.get('targets') or ()]
            if len(targets) != 2 or any(identifier not in point_ids for identifier in targets):
                continue
            axis = 'x' if kind == 'distance_x' else 'y'
            start, end = targets
            start_form = form_for(start, axis)
            end_form = form_for(end, axis)
            delta_form = (end_form[0], end_form[1])
            delta_form = (
                {key: end_form[0].get(key, 0.) - start_form[0].get(key, 0.)
                 for key in end_form[0].keys() | start_form[0].keys()},
                end_form[1] - start_form[1],
            )
            delta = coordinate(end, axis) - coordinate(start, axis)
            direction = 1. if delta >= 0. else -1.
            source_binding = (constraint_bindings[index] or {}).get('value') if index < len(constraint_bindings) else None
            if isinstance(source_binding, dict) and 'expr_id' in source_binding:
                value_form = self._source_length_form(
                    source_binding['expr_id'], expressions, expression_cache,
                )
            else:
                value_form = ({}, abs(float(constraint.get('value', abs(delta)))) )
            value_direction = 1. if float(constraint.get('value', delta)) >= 0. else -1.
            if value_form is None or not same_form(
                    scaled_form(delta_form, direction), scaled_form(value_form, value_direction)):
                continue
            distance_edges.append({
                'axis': axis,
                'start': start,
                'end': end,
                'delta_form': delta_form,
                'start_form': start_form,
                'start_root': find(axis, start),
                'end_root': find(axis, end),
            })

        direct = {}
        covered = set()
        anchored_roots = set()
        for axis in ('x', 'y'):
            edges = [edge for edge in distance_edges if edge['axis'] == axis]
            starts = {edge['start_root'] for edge in edges}
            ends = {edge['end_root'] for edge in edges}
            for root, members in components[axis].items():
                expressions = [(identifier, axis) for identifier in members
                               if (identifier, axis) in point_forms]
                fixed_anchor = any(identifier in fixed_points and identifier not in skip_fix_points
                                   for identifier in members)
                if fixed_anchor:
                    anchored_roots.add((axis, root))
                if not expressions:
                    continue
                if root in ends and root not in starts and not fixed_anchor:
                    continue
                preferred = [identifier for identifier in members
                             if (identifier, axis) in point_forms and find(axis, identifier) == root
                             and any(edge['axis'] == axis and edge['start_root'] == root
                                     and edge['start'] == identifier for edge in edges)]
                representative = preferred[0] if preferred else expressions[0][0]
                representative_form = point_forms[representative, axis]['form']
                direct[representative, axis] = representative
                anchored_roots.add((axis, root))
                for node in expressions:
                    if same_form(point_forms[node]['form'], representative_form):
                        covered.add(node)

        for _ in range(len(distance_edges) + 1):
            changed = False
            for edge in distance_edges:
                axis = edge['axis']
                start_root = edge['start_root']
                end_root = edge['end_root']
                if (axis, start_root) not in anchored_roots or (axis, end_root) in anchored_roots:
                    continue
                predicted = (
                    {key: edge['start_form'][0].get(key, 0.) + edge['delta_form'][0].get(key, 0.)
                     for key in edge['start_form'][0].keys() | edge['delta_form'][0].keys()},
                    edge['start_form'][1] + edge['delta_form'][1],
                )
                end_members = components[axis].get(end_root, ())
                expressions = [(identifier, axis) for identifier in end_members
                               if (identifier, axis) in point_forms]
                if all(same_form(point_forms[node]['form'], predicted) for node in expressions):
                    covered.update(expressions)
                    anchored_roots.add((axis, end_root))
                    changed = True
            if not changed:
                break

        for axis in ('x', 'y'):
            for root, members in components[axis].items():
                if (axis, root) in anchored_roots:
                    continue
                expressions = [(identifier, axis) for identifier in members
                               if (identifier, axis) in point_forms]
                if expressions and not any(node in covered for node in expressions):
                    continue
                if any(identifier in fixed_points and identifier not in skip_fix_points for identifier in members):
                    anchored_roots.add((axis, root))

        skip_fix_points = {
            identifier for identifier in skip_fix_points
            if any((identifier, axis) in covered for axis in ('x', 'y'))
        }
        static_anchors = []
        for identifier in sorted(skip_fix_points):
            for axis in ('x', 'y'):
                if (identifier, axis) in point_forms or (identifier, axis) in covered:
                    continue
                root = find(axis, identifier)
                if (axis, root) not in anchored_roots:
                    static_anchors.append((identifier, axis))
                    anchored_roots.add((axis, root))

        return {
            'direct': direct,
            'covered': covered,
            'skip_fix_points': skip_fix_points,
            'static_anchors': static_anchors,
            'point_forms': point_forms,
            'coordinate': coordinate,
        }

    def _apply_source_sketch_geometry_dimensions(self, profile, source, refs, sketch, mapper, name, plan):
        if not plan['direct'] and not plan['static_anchors']:
            return
        local_axes = {}
        # The mapper returns sketch coordinates in unscaled model millimetres.
        origin = mapper(source['origin'])
        for axis_index, axis in enumerate(('x', 'y')):
            unit = source['axes'][axis_index]
            shifted = mapper(_add(source['origin'], unit))
            delta = (shifted[0] - origin[0], shifted[1] - origin[1])
            if abs(abs(delta[0]) - 1.) <= 1e-7 and abs(delta[1]) <= 1e-7:
                local_axes[axis] = 0
            elif abs(abs(delta[1]) - 1.) <= 1e-7 and abs(delta[0]) <= 1e-7:
                local_axes[axis] = 1
            else:
                local_axes[axis] = None

        sketch.AddToDB = False
        origin_point = self._fixed_sketch_point(sketch, *map(_as_m, origin))
        dimensions = self.sketch_geometry_dimensions.setdefault(profile['source_sketch_node'], {})
        for point_id, axis in plan['covered']:
            dimensions.setdefault(point_id, {})[axis] = {'covered': True}

        def anchor_for(point, local_axis):
            anchor = [float(point.X), float(point.Y), 0.]
            offset = max(0.002, abs(anchor[local_axis]) * 0.15)
            anchor[1 - local_axis] += offset
            return tuple(anchor)

        for point_id, axis in plan['direct']:
            local_axis = local_axes.get(axis)
            point = refs.get((point_id, 'geometry'))
            coordinate = plan['coordinate'](point_id, axis)
            if local_axis is None or point is None or abs(coordinate) <= 1e-10:
                self._mark_degraded(
                    name,
                    f'No editable SolidWorks coordinate dimension for sketch point {point_id!r} {axis} '
                    f'(local_axis={local_axis!r}, point_found={point is not None}, coordinate={coordinate!r})',
                )
                dimensions.setdefault(point_id, {})[axis] = {'covered': False}
                continue
            add = (self.model.AddHorizontalDimension2, self.model.AddVerticalDimension2)[local_axis]
            try:
                dimension = self._add_sketch_dimension(
                    add, (origin_point, point), anchor_for(point, local_axis),
                    _as_m(abs(coordinate)), f'SourcePoint_{point_id}_{axis.upper()}',
                    allow_reference=True,
                )
            except (RuntimeError, pythoncom.com_error) as error:
                dimensions.setdefault(point_id, {})[axis] = {'covered': False}
                self._mark_degraded(name, str(error))
                continue
            if dimension is None:
                dimensions.setdefault(point_id, {})[axis] = {'covered': False}
                self._mark_degraded(
                    name,
                    f'SourcePoint_{point_id}_{axis.upper()} is constrained by the native sketch geometry '
                    'and remains a reference dimension',
                )
                continue
            dimension_name = str(_maybe_call(dimension.Name))
            sign = 1. if coordinate > 0. else -1.
            target = (name, dimension_name, coordinate, sign)
            dimensions.setdefault(point_id, {})[axis] = {'covered': True, 'target': target}

        for point_id, axis in plan['static_anchors']:
            local_axis = local_axes.get(axis)
            point = refs.get((point_id, 'geometry'))
            if local_axis is None or point is None:
                self._mark_degraded(
                    name,
                    f'No SolidWorks coordinate anchor for sketch point {point_id!r} {axis}',
                )
                continue
            coordinate = plan['coordinate'](point_id, axis)
            try:
                if abs(coordinate) <= 1e-10:
                    relation = 26 if local_axis == 0 else 25
                    self._add_sketch_relation(
                        sketch, relation, origin_point, point, check_allowed=True,
                    )
                else:
                    add = (self.model.AddHorizontalDimension2, self.model.AddVerticalDimension2)[local_axis]
                    dimension = self._add_sketch_dimension(
                        add, (origin_point, point), anchor_for(point, local_axis),
                        _as_m(abs(coordinate)), f'SourcePoint_{point_id}_{axis.upper()}',
                        allow_reference=True,
                    )
                    if dimension is None:
                        raise RuntimeError('SolidWorks returned a reference dimension')
            except (RuntimeError, pythoncom.com_error) as error:
                expected = _as_m(mapper(source['points'][point_id])[local_axis])
                actual = float((point.X, point.Y)[local_axis])
                if not math.isclose(actual, expected, rel_tol=1e-7, abs_tol=1e-9):
                    raise RuntimeError(
                        f'SolidWorks did not preserve the position of sketch point {point_id!r} {axis}'
                    ) from error
                self._mark_degraded(name, f'No independent coordinate anchor for {point_id!r} {axis}: {error}')

    def _apply_source_sketch_constraint(self, sketch, constraint, targets, refs, axes, source, label):
        kind = constraint['kind']
        axis = {'distance_x': axes[0], 'distance_y': axes[1], 'horizontal': axes[0],
                'vertical': axes[1], 'points_horizontal': axes[0], 'points_vertical': axes[1]}.get(kind)
        if kind == 'fix' and len(targets) == 1:
            self._add_sketch_relation(sketch, 17, *targets)  # FIXED
            return None
        if kind in ('horizontal', 'vertical', 'points_horizontal', 'points_vertical') and axis is not None:
            self._add_sketch_relation(sketch, (4, 5)[axis] if len(targets) == 1 else (25, 26)[axis], *targets)
            return None
        if kind in ('coincident', 'connect') and len(targets) == 2:
            if not all(hasattr(target, 'X') for target in targets) or targets[0].GetID() != targets[1].GetID():
                self._add_sketch_relation(sketch, 9, *targets)  # COINCIDENT
            return None
        relations = {
            'parallel': 7, 'perpendicular': 8, 'collinear': 27, 'concentric': 10,
            'point_on': 9, 'midpoint': 12, 'symmetric': 11, 'tangent': 6,
            'equal_length': 14, 'equal_radius': 14,
        }
        ids = [target['entity_id'] for target in constraint['targets']]
        if kind == 'normal':
            # A line normal to a circular arc must pass through its center.
            line, curve = sorted(ids, key=lambda identifier: source['entities'][identifier]['kind'] != 'line')
            self._add_sketch_relation(sketch, 9, refs[curve, 'center'], refs[line, 'geometry'],
                                      check_allowed=True)
            return None
        if kind in relations:
            self._add_sketch_relation(sketch, relations[kind], *targets, check_allowed=True)
            return None
        if kind == 'mirror':
            self._constrain_mirror(sketch, ids, refs, source)
            return None
        if kind == 'midpoint_points':
            self._constrain_midpoint_of_points(sketch, *targets)
            return None
        add = None
        if kind in ('distance_x', 'distance_y') and axis is not None and len(targets) == 2:
            add = (self.model.AddHorizontalDimension2, self.model.AddVerticalDimension2)[axis]
        elif kind in ('radius', 'diameter') and len(targets) == 1:
            add = self.model.AddRadialDimension2 if kind == 'radius' else self.model.AddDiameterDimension2
        elif kind in ('distance', 'length'):
            add = self.model.AddDimension2
        elif kind == 'line_distance':
            targets = [refs[ids[0], 'start'], targets[1]]
            add = self.model.AddDimension2
        elif kind in ('major_radius', 'minor_radius'):
            endpoint = 'major' if kind == 'major_radius' else 'minor'
            targets = [refs[ids[0], 'center'], refs[ids[0], endpoint]]
            add = self.model.AddDimension2
        elif kind == 'angle':
            add = self.model.AddDimension2
        if add is None:
            raise ValueError('no verified relation for these targets or for this sketch orientation')
        value = float(constraint['value'])
        if kind in ('distance_x', 'distance_y') and abs(value) <= 1e-9:
            self._add_sketch_relation(sketch, (26, 25)[axis], *targets)
            return None
        anchor = _pt_m(_add(source['origin'], _mul(_add(*source['axes']), max(1., abs(value)) * 1.2)))
        if kind == 'angle' and len(ids) == 2:
            # Place the label in the requested sector to avoid a supplementary angle.
            entities = source['entities']
            first, second = (entities[i] for i in ids)
            if first['kind'] == second['kind'] == 'line' and first['end'] == second['start']:
                def position(key):
                    p = entities[key]
                    u, v = source['axes']
                    return _add(source['origin'], _add(_mul(u, p['x']), _mul(v, p['y'])))
                corner = position(first['end'])
                a = _sub(corner, position(first['start']))
                b = _sub(position(second['end']), corner)
                anchor = _pt_m(_add(corner, _mul(_add(_unit(a), _unit(b)), min(_norm(a), _norm(b)) * .6)))
        driving = constraint.get('driving', True)
        native_value = math.radians(abs(value)) if kind == 'angle' else _as_m(abs(value))
        self._add_sketch_dimension(add, targets, anchor, native_value, label, driving=driving)
        return (-1 if value < 0. else 1) if driving else None

    def _constrain_mirror(self, sketch, ids, refs, source):
        first, axis_id, second = ids
        entities = source['entities']
        left, right = entities[first], entities[second]
        if left['kind'] == 'circle':
            pairs = [('center', 'center')]
        else:
            def initial(point_id):
                point = entities[point_id]
                return point['x'], point['y']

            direct = [('start', 'start'), ('end', 'end')]
            reversed_pairs = [('start', 'end'), ('end', 'start')]
            pairs = min((direct, reversed_pairs),
                        key=lambda order: sum(math.dist(initial(left[a]), initial(right[b])) for a, b in order))
            if left['kind'] == 'arc':
                pairs = [*pairs, ('center', 'center')]
        points = [(refs[first, a], refs[second, b]) for a, b in pairs]
        axis = refs[axis_id, 'geometry']
        applied = []
        try:
            for left_point, right_point in points:
                applied.append(self._add_sketch_relation(sketch, 11, left_point, right_point, axis,
                                                         check_allowed=True))
        except (RuntimeError, pythoncom.com_error):
            for manager, relation in reversed(applied):
                manager.DeleteRelation(relation)
            raise

    def _constrain_midpoint_of_points(self, sketch, midpoint, start, end):
        if start.GetID() == end.GetID():
            if midpoint.GetID() != start.GetID():
                self._add_sketch_relation(sketch, 9, midpoint, start, check_allowed=True)
            return
        sketch.AddToDB = True
        try:
            raw_line = sketch.CreateLine(start.X, start.Y, start.Z, end.X, end.Y, end.Z)
            if raw_line is None:
                raise RuntimeError('SolidWorks could not make the construction line for a three-point midpoint')
            line = _solidworks_interface(raw_line, 'ISketchSegment', self.actual_type_library)
            line.ConstructionGeometry = True
        finally:
            sketch.AddToDB = False
        try:
            typed = _solidworks_interface(line, 'ISketchLine', self.actual_type_library)
            for original, getter in ((start, typed.GetStartPoint2), (end, typed.GetEndPoint2)):
                endpoint = _solidworks_interface(_maybe_call(getter), 'ISketchPoint', self.actual_type_library)
                if original.GetID() != endpoint.GetID():
                    self._add_sketch_relation(sketch, 9, original, endpoint, check_allowed=True)
            self._add_sketch_relation(sketch, 12, midpoint, line, check_allowed=True)
        except (RuntimeError, pythoncom.com_error):
            self._select_sketch_entities(line)
            try:
                self.model.Extension.DeleteSelection2(0)
            finally:
                self._clear_selection()
            raise

    def _apply_radial_constraints(self, profile, edges, segments, name):
        by_id = {edge.get('sketch_entity_id'): (edge, segment)
                 for edge, segment in zip(edges, segments)}
        for constraint in profile.get('constraints') or []:
            kind = constraint.get('kind')
            targets = constraint.get('targets') or []
            hit = by_id.get(targets[0].get('entity_id')) if len(targets) == 1 else None
            if (not hit or kind not in {'radius', 'diameter'} or not constraint.get('driving', True)
                    or hit[0].get('type') != 'circle'):
                self._mark_degraded(name, f"frozen sketch constraint {constraint.get('id')!r} ({kind})")
                continue
            edge, segment = hit
            center = _v3(edge['center'])
            x_axis = edge.get('_kernel_x_axis') or _plane_axes(edge['normal'])[0]
            anchor = _pt_m(_add(center, _mul(_v3(x_axis), 1.5 * edge['radius'])))
            target = self.model.AddRadialDimension2 if kind == 'radius' else self.model.AddDiameterDimension2
            self._add_sketch_dimension(target, (segment,), anchor, _as_m(constraint['value']),
                                       constraint.get('native_name'))
            if edge.get('dimension_center'):
                sketch = self.model.SketchManager
                arc = _solidworks_interface(segment, 'ISketchArc', self.actual_type_library)
                point = _solidworks_interface(_maybe_call(arc.GetCenterPoint2), 'ISketchPoint', self.actual_type_library)
                self._constrain_sketch_center(sketch, point, (float(point.X), float(point.Y), 0.),
                                              anchor)

    def _linear_profile_vertices(self, profile):
        try:
            edges = list(self._profile_edges(profile))
        except Exception:
            return []
        if len(edges) < 3 or any(edge.get('type') != 'line' for edge in edges):
            return []
        vertices = [_v3(edge.get('start')) for edge in edges]
        scale = max(
            1.0,
            *(
                _norm(_sub(edge.get('end'), edge.get('start')))
                for edge in edges
            ),
        )
        for index, edge in enumerate(edges):
            if _distance(
                edge.get('end'), vertices[(index + 1) % len(vertices)]
            ) > scale * 1.0e-7:
                return []
        return vertices


__all__ = ["SketchRuntimeMixin"]
