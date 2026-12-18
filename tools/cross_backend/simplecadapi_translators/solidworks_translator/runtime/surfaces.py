"""SolidWorks sheet construction and persistent surface features."""


def _surface_vector(value, context):
    axes = (context.get('x_axis', (1., 0., 0.)), context.get('y_axis', (0., 1., 0.)),
            context.get('z_axis', (0., 0., 1.)))
    return tuple(sum(float(component) * float(axis[index]) for component, axis in zip(value, axes))
                 for index in range(3))


def _surface_point(value, context):
    return _add(_v3(context.get('origin')), _surface_vector(value, context))


def _surface_doubles(values):
    return win32com.client.VARIANT(pythoncom.VT_ARRAY | pythoncom.VT_R8, tuple(values))


def _surface_packed_integers(*values):
    import struct

    return _surface_doubles(struct.unpack(f'<{len(values) // 2}d', struct.pack(f'<{len(values)}i', *values)))


class SurfaceRuntimeMixin:
    def _insert_surface_body(self, sheet, node_id, reason):
        if sheet is None:
            raise RuntimeError(f'SolidWorks did not construct a sheet for {node_id}')
        before = {self._body_name(body) for body in self._surface_bodies()}
        part = _solidworks_interface(self.model, 'IPartDoc', self.actual_type_library)
        feature = part.CreateFeatureFromBody3(sheet, True, 0)
        return self._finish_surface_feature(feature, before, node_id, 'surface_seed', reason)

    def _finish_surface_feature(self, feature, before, node_id, role, limitation=None):
        if feature is None:
            raise RuntimeError(f'SolidWorks rejected {role} for {node_id}')
        code, warning = _feature_error_status(feature)
        if code and not warning:
            raise RuntimeError(f'SolidWorks {role} failed for {node_id} with feature error {code}')
        feature.Name = f'SimpleCAD_{node_id}_{role}'
        sheets = [body for body in self._surface_bodies() if self._body_name(body) not in before]
        if len(sheets) != 1:
            raise RuntimeError(f'SolidWorks {role} for {node_id} produced {len(sheets)} sheets')
        if limitation:
            self._mark_degraded(feature.Name, limitation)
        return sheets[0]

    def _make_nurbs_carrier(self, modeler, data):
        net = data['poles']
        nu, nv = len(net), len(net[0])
        u_order, v_order = data['u_order'], data['v_order']
        if len(data['u_knots']) != nu + u_order or len(data['v_knots']) != nv + v_order:
            raise SimpleCADUnsupportedOpError('SolidWorks requires an expanded, nonperiodic NURBS knot vector')
        weights = data.get('weights')
        values = []
        for v_index in range(nv):
            for u_index in range(nu):
                point = _pt_m(net[u_index][v_index])
                if weights is None:
                    values.extend(point)
                else:
                    weight = float(weights[u_index][v_index])
                    values.extend((*point, weight))
        raw = modeler.CreateBsplineSurface(
            _surface_packed_integers(u_order, v_order, nv, nu, 0, 0, 3 if weights is None else 4, 0),
            _surface_doubles(data['u_knots']), _surface_doubles(data['v_knots']), _surface_doubles(values),
        )
        if raw is None:
            raise RuntimeError('SolidWorks rejected the NURBS surface data')
        return raw

    def _quadratic_section_loft(self, net, node_id):
        sections = []
        for i,row in enumerate(_quadratic_sections(net, 12)):
            edge = dict(kind='edge',type='spline',controls=row,degree=2,knots=[0.,1.],
                        multiplicities=[3,3],periodic=False,require_exact_spline=True)
            sections.append(self._create_3d_path_sketch(edge, f'{node_id}_section_{i}'))
        return self._create_surface_loft(sections, f'{node_id}_surface')

    def _bezier_surface(self, params, node_id):
        context = params.get('_surface_context') or {}
        net = [[_surface_point(point, context) for point in row] for row in params['control_points']]
        nu, nv = len(net), len(net[0])
        weights = params.get('weights')
        if not weights and _regular_quadratic_patch(net):
            self._mark_degraded(node_id, 'Biquadratic interior pole represented by native loft sections')
            return self._quadratic_section_loft(net,node_id)
        if min(nu, nv) == 2:
            rows = net if nu == 2 else list(zip(*net))
            weight_rows = None if weights is None else weights if nu == 2 else list(zip(*weights))
            if len(rows[0]) == 2 and weight_rows is None:
                rails = [{'kind': 'edge', 'type': 'line', 'start': row[0], 'end': row[1]} for row in rows]
            else:
                rails = [
                    {'kind': 'edge', 'type': 'spline', 'controls': row, 'degree': len(row) - 1,
                     'knots': [0., 1.], 'multiplicities': [len(row), len(row)], 'periodic': False,
                     'weights': weight_rows[index] if weight_rows is not None else [],
                     'require_exact_spline': True}
                    for index, row in enumerate(rows)
                ]
                self._mark_degraded(node_id, 'Native surface loft retains Bézier rail controls; SolidWorks determines the correspondence between the rails')
            return self._ruled_surface(rails, node_id)
        modeler = _solidworks_interface(self._modeler(), 'IModeler', self.actual_type_library)
        carrier = self._make_nurbs_carrier(modeler, {
            'poles': net, 'weights': weights, 'u_order': nu, 'v_order': nv,
            'u_knots': [0.] * nu + [1.] * nu, 'v_knots': [0.] * nv + [1.] * nv,
        })
        sheet = modeler.CreateSheetFromSurface(carrier, _surface_doubles((0., 1., 0., 1.)))
        return self._insert_surface_body(sheet, node_id, 'Bézier sheet has no native control-net history')

    def _make_nurbs_trim(self, modeler, curve):
        points = curve['poles']
        order = curve['order']
        if len(curve['knots']) != len(points) + order:
            raise SimpleCADUnsupportedOpError('SolidWorks requires a nonperiodic trim curve')
        weights = curve.get('weights')
        values = []
        for index, point in enumerate(points):
            point = _pt_m(point)
            if weights is None:
                values.extend(point)
            else:
                weight = float(weights[index])
                values.extend((*_mul(point, weight), weight))
        result = modeler.CreateBsplineCurve(
            _surface_packed_integers(3 if weights is None else 4, order, len(points), 0),
            _surface_doubles(curve['knots']), _surface_doubles(values),
        )
        if result is None:
            raise RuntimeError('SolidWorks rejected a surface trim curve')
        return result

    def _fill_surface(self, inputs, params, node_id):
        points = params.get('points') or ()
        edges = inputs[:int(params['boundary_count'])]
        boundary = self._create_3d_path_sketch(
            {'kind': 'wire', 'edges': edges}, f'SimpleCADSketch_{node_id}_boundary',
        )
        constraints = None
        if points:
            constraints = self._create_3d_path_sketch(
                {'kind': 'wire', 'edges': [{'type': 'point', 'point': point} for point in points]},
                f'SimpleCADSketch_{node_id}_points',
            )
        before = {self._body_name(body) for body in self._surface_bodies()}
        self._clear_selection()
        try:
            if not self._select_entity(boundary, mark=1):
                raise RuntimeError(f'SolidWorks could not select the boundary of Fill {node_id}')
            if constraints is not None and not self._select_entity(constraints, append=True, mark=4):
                raise RuntimeError(f'SolidWorks could not select the interior points of Fill {node_id}')
            feature = self.model.FeatureManager.InsertFillSurface2(2, 0, boundary, 0, None, constraints)
        finally:
            self._clear_selection()
        return self._finish_surface_feature(
            feature, before, node_id, 'surface_fill',
            'SolidWorks Fill uses native resolution control in place of the source solver settings',
        )

    def _surface_support_face(self, ref):
        node_id = str(ref['node_id'])
        value = self._referenced_output(ref)
        if value.get('kind') == 'face' and 'outer' in value:
            if node_id not in self.materialized_support_surfaces:
                self.materialized_support_surfaces[node_id] = self._planar_sheet(value, node_id)
            body = self.materialized_support_surfaces[node_id]
        elif value.get('kind') == 'surface_body':
            body = value['body']
        elif value.get('kind') == 'face' and value.get('input') is not None:
            source = self._referenced_output(value['source_ref'])
            if source.get('kind') == 'surface_body':
                candidates = self._body_faces(source['body'])
            elif source.get('kind') in {'body', 'compound'}:
                candidates = [face for body in self._bodies_from_value(source) for face in self._body_faces(body)]
            elif source.get('kind') == 'face' and 'outer' in source:
                face = self._surface_support_face(value['source_ref'])
                candidates = [face] if face is not None else []
            else:
                return None
            selector = value['params'].get('geo_selector') or value['params']
            return _best_by_geometry([(face, self._face_signature(face)) for face in candidates],
                                     selector, f'{node_id} support face')
        else:
            return None
        faces = self._body_faces(body)
        return faces[0] if len(faces) == 1 else None

    def _offset_sheet_from_faces(self, faces, node_id, distance=0.):
        before = {self._body_name(body) for body in self._surface_bodies()}
        features = {self._feature_identity(item) for item in self._features({'OffsetRefSurface'})}
        self._clear_selection()
        try:
            for index, face in enumerate(faces):
                if not self._select_at_mark(face, 0, append=index > 0):
                    raise RuntimeError(f'Could not select source face {index + 1} for offset {node_id}')
            self.model.InsertOffsetSurface(_as_m(abs(distance)), distance < 0)
        finally:
            self._clear_selection()
        created = [feature for feature in self._features({'OffsetRefSurface'})
                   if self._feature_identity(feature) not in features]
        if len(created) != 1:
            raise SimpleCADUnsupportedOpError(f'SolidWorks could not create offset surface {node_id}')
        return self._finish_surface_feature(created[0], before, node_id, 'surface_offset')

    def _thicken_sheet(self, sheet, distance, node_id, *, fill_volume=False):
        before = self._body_names()
        native = _solidworks_interface(sheet, 'IBody2', self.actual_type_library)
        faces = _maybe_call(native.GetFaces) or ()
        if not faces:
            raise RuntimeError(f'Sheet to thicken has no faces for {node_id}')
        self._clear_selection()
        try:
            if not self._select_at_mark(faces[0], 1, append=False):
                raise RuntimeError(f'Could not select the live sheet to thicken for {node_id}')
            feature = self.model.FeatureManager.FeatureBossThicken(
                _as_m(abs(distance)), 1 if distance < 0. else 0, 0, fill_volume, False, False, True,
            )
        finally:
            self._clear_selection()
        if feature is None:
            raise SimpleCADUnsupportedOpError(f'SolidWorks rejected closed-sheet solid creation for {node_id}')
        feature.Name = f'SimpleCAD_{node_id}_thicken'
        return self._capture_new_body(before, feature)

    def _trim_planar_surface(self, refs, params, node_id):
        if len(refs) < 2:
            return None
        data = params['_evaluated_surface']
        wires = [self._referenced_output(ref) for ref in refs[1:]]
        if any(value.get('kind') != 'wire' for value in wires):
            return None
        carrier = self._surface_support_face(refs[0])
        if carrier is None:
            return None
        face = _solidworks_interface(carrier, 'IFace2', self.actual_type_library)
        surface = _solidworks_interface(_maybe_call(face.GetSurface), 'ISurface', self.actual_type_library)
        if not _maybe_call(surface.IsPlane):
            return None
        if len(wires) != len(data['loops']):
            raise RuntimeError('The planar trim does not have the recorded number of loops')
        normal = _unit(_v3(_maybe_call(face.Normal)))
        plane = self._ref_plane([(carrier, 4, 0.)], f'SimpleCAD_{node_id}_trim_plane')
        profile = {'kind': 'face', 'outer': wires[0], 'inners': wires[1:], 'normal': normal, 'workplane': plane}
        return self._planar_sheet(profile, node_id)

    def _trim_bilinear_surface(self, refs, node_id):
        if len(refs) != 2:
            return None
        wire = self._referenced_output(refs[1])
        edges = wire.get('edges') or ()
        if len(edges) != 4 or any(edge.get('type') != 'line' for edge in edges):
            return None
        first, _, opposite, _ = edges
        reversed_opposite = dict(opposite, start=opposite['end'], end=opposite['start'])
        body = self._ruled_surface([first, reversed_opposite], node_id)
        self._mark_degraded(node_id, 'Bilinear trim keeps editable boundary rails and loses the carrier reference')
        return body

    def _cylindrical_trim_sketch(self, data, node_id):
        origin, chord, axis = (_v3(data[key]) for key in ('origin', 'chord', 'axis'))
        normal = _unit(_cross(chord, axis))
        half_span = data['half_span']
        points, entities = {'origin': origin}, {}
        edges, constraints = [], [{'id': 'Origin', 'kind': 'fix', 'targets': [{'entity_id': 'origin'}]}]
        for index, height in enumerate(data['stations'], 1):
            start, end, segment = f'start{index}', f'end{index}', f'station{index}'
            center = _add(origin, _mul(axis, height))
            points[start] = _sub(center, _mul(chord, half_span))
            points[end] = _add(center, _mul(chord, half_span))
            entities[segment] = {'kind': 'line', 'start': start, 'end': end}
            edges.append({'type': 'line', 'start': points[start], 'end': points[end], 'sketch_entity_id': segment})
            constraints.extend([
                {'id': f'Horizontal{index}', 'kind': 'horizontal', 'targets': [{'entity_id': segment}]},
                {'id': f'StationHeight{index}', 'kind': 'distance_y', 'value': height,
                 'targets': [{'entity_id': 'origin'}, {'entity_id': start}]},
                {'id': f'StationStart{index}', 'kind': 'distance_x', 'value': -half_span,
                 'targets': [{'entity_id': 'origin'}, {'entity_id': start}]},
                {'id': f'StationSpan{index}', 'kind': 'length', 'value': 2. * half_span,
                 'targets': [{'entity_id': segment}]},
            ])
        profile = {
            'kind': 'wire', 'edges': edges, 'normal': normal,
            'profile_frame': (origin, chord, axis, normal, half_span),
            'source_sketch_node': f'{node_id}:trim_stations', 'constraints': constraints,
            'source_sketch': {'origin': origin, 'axes': (chord, axis), 'points': points,
                              'entities': entities, 'construction': []},
        }
        return self._create_profile_sketch(profile, normal, f'SimpleCADSketch_{node_id}_trim_stations')[0]

    def _trim_cylindrical_surface(self, carrier_ref, data, node_id):
        carrier = self._surface_support_face(carrier_ref)
        if carrier is None:
            raise SimpleCADUnsupportedOpError(f'Cylindrical trim {node_id} requires the live carrier face')
        others = {self._body_name(body) for body in self._surface_bodies()}
        carrier_sheet = self._offset_sheet_from_faces([carrier], f'{node_id}_trim_input')
        sketch = self._cylindrical_trim_sketch(data, node_id)
        carrier_face, = self._body_faces(self._live_surface_body(self._body_name(carrier_sheet)))
        before = {self._feature_identity(feature) for feature in self._features()}
        self._clear_selection()
        try:
            if not self._select_entity(sketch, mark=4) or not self._select_at_mark(carrier_face, 1, append=True):
                raise RuntimeError(f'Could not select the station sketch and live face for {node_id}')
            self.model.InsertSplitLineProject(0, 0)
        finally:
            self._clear_selection()
        created = [feature for feature in self._features() if self._feature_identity(feature) not in before]
        if len(created) != 1:
            raise SimpleCADUnsupportedOpError(f'SolidWorks did not create a projected split for {node_id}')
        split, = created
        split.Name = f'SimpleCAD_{node_id}_trim_split'
        status, warning = _feature_error_status(split)
        if status and not warning:
            raise RuntimeError(f'Surface split {node_id} has feature error {status}')
        faces = [face for body in self._surface_bodies() if self._body_name(body) not in others
                 for face in self._body_faces(body)]
        if len(faces) != len(data['stations']) + 1:
            raise SimpleCADUnsupportedOpError(f'SolidWorks split {node_id} produced {len(faces)} surface regions')
        selected = _best_by_geometry([(face, self._face_signature(face)) for face in faces],
                                     data['result_face'], f'{node_id} cylindrical trim')
        self._mark_degraded(node_id, 'Native split keeps the carrier and editable trim stations; individual source loop edges are not linked')
        return self._offset_sheet_from_faces([selected], node_id)

    def _planar_boolean(self, op, refs, params, node_id):
        values = [self._referenced_output(ref) for ref in refs]
        if len(values) != 2 or any(value.get('kind') != 'face' or 'outer' not in value for value in values):
            raise SimpleCADUnsupportedOpError('SolidWorks planar Boolean requires two planar profile values')
        normal = self._profile_normal(values[0])
        distance = max(1., _distance(params['_result_face']['bbox']['min'], params['_result_face']['bbox']['max']) * .1)
        solids = [self._extrude_profile(value, {'direction': normal, 'distance': distance}, f'{node_id}_{index}')
                  for index, value in enumerate(values, start=1)]
        code = {'make_2d_cut_rface': SWBODYCUT, 'make_2d_union_rface': SWBODYADD,
                'make_2d_intersect_rface': SWBODYINTERSECT}[op]
        solid = self._boolean_body(solids[0], solids[1:], code, f'SimpleCAD_{node_id}_planar', require_native=True)
        candidates = [(face, self._face_signature(face)) for face in self._body_faces(solid)]
        face = _best_by_geometry(candidates, params['_result_face'], f'{node_id} planar Boolean output')
        return self._offset_sheet_from_faces([face], node_id)

    def _coplanar_fill_supports(self, supports):
        signatures = [self._face_signature(face) for face in supports]
        if any(sig['geom_type'] != 'PLANE' or sig['normal'] is None for sig in signatures):
            return False
        first = signatures[0]
        return all(abs(_dot(first['normal'], sig['normal'])) >= 1.0 - 1e-10
                   and abs(_dot(first['normal'], _sub(sig['center'], first['center']))) <= 1e-7
                   for sig in signatures)

    def _fill_supported_surface(self, refs, params, node_id):
        controls = {'C0': 0, 'G1': 1, 'G2': 2}
        raw_refs = params.get('input_refs') or ()
        points = params.get('points') or ()
        boundary_modes = [controls[item['continuity']] for item in params['boundaries']]
        edges, supports = [], []
        for index in range(0, len(refs), 2):
            support = self._surface_support_face(refs[index + 1])
            if support is None:
                return None
            edge_value = self._referenced_output(refs[index])
            selection = edge_value.get('params') or {}
            selector = selection.get('geo_selector')
            if not selector and index < len(raw_refs):
                selector = raw_refs[index].get('selector_hint')
            if not selector:
                return None
            candidates = [(edge, self._edge_signature(edge)) for edge in _maybe_call(support.GetEdges) or ()]
            edges.append(_best_by_geometry(candidates, selector, f'{node_id} supported fill boundary'))
            supports.append(support)
        if 2 in boundary_modes:
            if points or not self._coplanar_fill_supports(supports):
                self._mark_degraded(node_id, 'Noncoplanar G2 fill continuity is unavailable through the verified native Fill API')
                return None
            # A planar continuation matches the zero curvature of the original
            # coplanar supports exactly. Its boundary sketch retains live edge relations.
            sketch = self._create_boundary_sketch(edges, f'SimpleCADSketch_{node_id}_g2_boundary')
            profile = {'kind': 'face', 'outer': {'kind': 'wire', 'native_boundary': sketch, 'closed': True},
                       'inners': [], 'normal': (0., 0., 1.)}
            return self._planar_sheet(profile, node_id)

        constraints = None
        if points:
            constraints = self._create_3d_path_sketch(
                {'kind': 'wire', 'edges': [{'type': 'point', 'point': point} for point in points]},
                f'SimpleCADSketch_{node_id}_points',
            )
        before = {self._body_name(body) for body in self._surface_bodies()}
        dispatch_array = pythoncom.VT_ARRAY | pythoncom.VT_DISPATCH
        boundaries = win32com.client.VARIANT(dispatch_array, [edge._oleobj_ for edge in edges])
        faces = win32com.client.VARIANT(dispatch_array, [face._oleobj_ for face in supports])
        modes = win32com.client.VARIANT(pythoncom.VT_ARRAY | pythoncom.VT_I4, boundary_modes)
        self._clear_selection()
        try:
            selection = _maybe_call(self.model.SelectionManager.CreateSelectData)
            for index, (edge, mode) in enumerate(zip(edges, boundary_modes)):
                selection.Mark = 513 if mode == 1 else 1
                if not edge.Select4(index > 0, selection):
                    raise RuntimeError(f'SolidWorks could not select the support edge of Fill {node_id}')
            if constraints is not None and not self._select_entity(constraints, append=True, mark=4):
                raise RuntimeError(f'SolidWorks could not select the interior points of Fill {node_id}')
            feature = self.model.FeatureManager.InsertFillSurface2(2, 0, boundaries, modes, faces, constraints)
        finally:
            self._clear_selection()
        body = self._finish_surface_feature(
            feature, before, node_id, 'surface_fill',
            'SolidWorks Fill uses native resolution control in place of the source solver settings',
        )
        body_name = self._body_name(body)
        definition = _solidworks_interface(_maybe_call(feature.GetDefinition),
                                            'IFillSurfaceFeatureData', self.actual_type_library)
        if not definition.AccessSelections(self.model, None):
            raise RuntimeError(f'SolidWorks could not read the continuity of Fill {node_id}')
        try:
            native_edges, _ = definition.GetPatchBoundary()
            readback = [definition.GetCurvatureControl(edge) for edge in native_edges]
            if readback != boundary_modes:
                raise RuntimeError(f'SolidWorks Fill {node_id} stored continuity {readback}, expected {boundary_modes}')
        finally:
            definition.ReleaseSelectionAccess()
        return self._live_surface_body(body_name)

    def _live_surface_body(self, name):
        candidates = [sheet for sheet in self._surface_bodies() if self._body_name(sheet) == name]
        if len(candidates) != 1:
            raise RuntimeError(f'SolidWorks could not uniquely resolve live surface body {name!r}')
        return candidates[0]

    def _free_sheet_edges(self, sheet):
        edges = []
        for raw in self._body_edges(sheet):
            edge = _solidworks_interface(raw, 'IEdge', self.actual_type_library)
            faces = [face for face in edge.GetTwoAdjacentFaces2() or () if face is not None]
            if len(faces) == 1:
                edges.append((raw, self._edge_signature(edge)))
        return edges

    def _match_free_boundary(self, free_edges, selectors, label):
        selected = [_best_by_geometry(free_edges, selector, label) for selector in selectors]
        if len({id(edge) for edge in selected}) != len(selected):
            raise RuntimeError(f'SolidWorks matched a boundary edge more than once for {label}')
        return selected

    def _create_boundary_sketch(self, edges, name):
        self._clear_selection()
        before = {self._feature_identity(feature) for feature in self._features({'3DProfileFeature'})}
        manager = self.model.SketchManager
        manager.Insert3DSketch(True)
        if manager.ActiveSketch is None:
            raise RuntimeError(f'SolidWorks could not start 3D boundary sketch {name}')
        try:
            selection = _maybe_call(self.model.SelectionManager.CreateSelectData)
            selection.Mark = 0
            for index, edge in enumerate(edges):
                if not edge.Select4(index > 0, selection):
                    raise RuntimeError(f'SolidWorks could not select an edge for {name}')
            if not manager.SketchUseEdge3(False, False):
                raise RuntimeError(f'SolidWorks could not convert the live edges of {name}')
        finally:
            manager.Insert3DSketch(True)
            self._clear_selection()
        sketches = [feature for feature in self._features({'3DProfileFeature'})
                    if self._feature_identity(feature) not in before]
        if len(sketches) != 1:
            raise RuntimeError(f'SolidWorks produced {len(sketches)} new 3D sketches for {name}')
        feature, = sketches
        feature.Name = name
        error, warning = _feature_error_status(feature)
        if error and not warning:
            raise RuntimeError(f'SolidWorks boundary sketch {name} has feature error {error}')
        return feature

    def _create_free_boundaries(self, sheet, params, node_id):
        free_edges = self._free_sheet_edges(sheet)
        wires = []
        for slot, boundary in enumerate(params['_free_boundaries']):
            name = f'SimpleCADSketch_{node_id}_boundary_{slot + 1}'
            edges = self._match_free_boundary(free_edges, boundary['edges'], name)
            sketch = self._create_boundary_sketch(edges, name)
            wires.append({'kind': 'wire', 'native_boundary': sketch, 'closed': boundary['closed']})
        return wires

    def _fill_shell_holes(self, shell, params, node_id, *, form_solid):
        loops = params['_fill_boundaries']
        if not loops and not form_solid:
            return shell
        edges = self._free_sheet_edges(shell)
        caps = []
        for index, loop in enumerate(loops, 1):
            name = f'{node_id}_hole_{index}'
            selected = self._match_free_boundary(edges, loop, name)
            before = {self._body_name(body) for body in self._surface_bodies()}
            boundaries = win32com.client.VARIANT(pythoncom.VT_ARRAY | pythoncom.VT_DISPATCH,
                                                  [edge._oleobj_ for edge in selected])
            contacts = win32com.client.VARIANT(pythoncom.VT_ARRAY | pythoncom.VT_I4, [0] * len(selected))
            try:
                selection = _maybe_call(self.model.SelectionManager.CreateSelectData)
                selection.Mark = 1
                for selected_index, edge in enumerate(selected):
                    if not edge.Select4(selected_index > 0, selection):
                        raise RuntimeError(f'SolidWorks could not select a free edge for {name}')
                feature = self.model.FeatureManager.InsertFillSurface2(2, 0, boundaries, contacts, None, None)
            finally:
                self._clear_selection()
            caps.append(self._finish_surface_feature(
                feature, before, name, 'surface_fill',
                'SolidWorks Fill uses native resolution control in place of the source solver settings',
            ))
        return self._knit_sheets([shell, *caps], params['tolerance'], node_id, form_solid=form_solid)

    def _planar_trim_profile(self, data):
        # A coplanar control net with straight trim segments needs only
        # a sketch and a Planar Surface feature.
        loops = data['loops']
        if not loops or any(curve['order'] != 2 or len(curve['poles']) != 2 or curve.get('weights')
                            for loop in loops for curve in loop):
            return None
        points = [_v3(point) for row in data['poles'] for point in row]
        origin = points[0]
        offsets = [_sub(point, origin) for point in points]
        along = max(offsets, key=_norm)
        cross = max((_cross(along, offset) for offset in offsets), key=_norm)
        if _norm(cross) <= 1e-12:
            return None
        normal = _unit(cross)
        if max(abs(_dot(normal, offset)) for offset in offsets) > 1e-7:
            return None
        wires = [{'kind': 'wire', 'edges': [
            {'kind': 'edge', 'type': 'line', 'start': curve['poles'][0], 'end': curve['poles'][-1]}
            for curve in loop
        ]} for loop in loops]
        return {'kind': 'face', 'outer': wires[0], 'inners': wires[1:], 'normal': normal,
                'join_line_loops': True}

    def _planar_pole_profile(self, data):
        net = data['poles']
        if data['loops'] or len(net)!=data['u_order'] or len(net[0])!=data['v_order']:
            return None
        # Only a full, clamped Bezier patch has these four exact boundary rows.
        for axis in ('u','v'):
            knots = data[axis+'_knots']
            if knots != [knots[0]]*data[axis+'_order']+[knots[-1]]*data[axis+'_order']:
                return None
        if list(data['bounds']) != [data['u_knots'][0],data['u_knots'][-1],data['v_knots'][0],data['v_knots'][-1]]:
            return None
        origin = net[0][0]
        cross = _cross(_sub(net[-1][0],origin),_sub(net[0][-1],origin))
        if _norm(cross)<1e-9:
            return None
        normal = _unit(cross)
        if any(abs(_dot(normal,_sub(p,origin)))>1e-8 for row in net for p in row):
            return None
        def boundary(matrix):
            return ([r[0] for r in matrix], matrix[-1], [r[-1] for r in reversed(matrix)], matrix[0][::-1])

        weights = boundary(data['weights']) if data['weights'] else ([],) * 4
        edges=[]
        for row, values in zip(boundary(net), weights):
            chord = _sub(row[-1],row[0])
            if all(_norm(_cross(_sub(p,row[0]),chord))<1.e-9 for p in row[1:-1]) and all(
                    _dot(_sub(b,a),chord)>0 for a,b in zip(row,row[1:])):
                edges.append(dict(kind='edge',type='line',start=row[0],end=row[-1]))
            else:
                edges.append(dict(kind='edge',type='spline',controls=row,degree=len(row)-1,
                                  knots=[0.,1.],multiplicities=[len(row)]*2,periodic=False,weights=values,
                                  require_exact_spline=True))
        return dict(kind='face',outer=dict(kind='wire',edges=edges),inners=[],normal=normal)

    def _evaluated_surface(self, params, node_id, operation):
        data = params['_evaluated_surface']
        if (operation in ('move_surface_poles_rface','set_surface_poles_rface')
                and not data['weights'] and not data['loops'] and data['u_order']==data['v_order']==3
                and _regular_quadratic_patch(data['poles'])):
            self._mark_degraded(node_id, 'Biquadratic interior pole represented by native loft sections')
            return self._quadratic_section_loft(data['poles'],node_id)
        if operation in ('move_surface_poles_rface','set_surface_poles_rface','set_surface_weights_rface',
                         'fit_point_grid_rface','elevate_surface_degree_rface'):
            profile = self._planar_pole_profile(data)
            if profile is not None:
                self._mark_degraded(node_id, 'Planar boundary controls remain editable; interior poles are not linked')
                return self._planar_sheet(profile,node_id)
        if operation == 'trim_surface_rface':
            profile = self._planar_trim_profile(data)
            if profile is not None:
                body = self._planar_sheet(profile, node_id)
                self._mark_degraded(node_id, 'Planar trim sketch preserves the evaluated loops; carrier references are lost')
                return body
        modeler = _solidworks_interface(self._modeler(), 'IModeler', self.actual_type_library)
        carrier = self._make_nurbs_carrier(modeler, data)
        if data['loops']:
            curves = []
            tolerance = max(float(params.get('tolerance', 0.)), 1e-6)
            for loop in data['loops']:
                tolerance = max(tolerance, *(curve['tolerance'] for curve in loop))
                if curves:
                    curves.append(None)
                curves.extend(self._make_nurbs_trim(modeler, curve) for curve in loop)
            surface = _solidworks_interface(carrier, 'ISurface', self.actual_type_library)
            sheet = surface.CreateTrimmedSheet5(
                win32com.client.VARIANT(pythoncom.VT_ARRAY | pythoncom.VT_DISPATCH, tuple(curves)),
                True, _as_m(tolerance),
            )
            if sheet is not None:
                body = _solidworks_interface(sheet, 'IBody2', self.actual_type_library)
                faces = body.GetFaces() or ()
                if len(faces) != 1:
                    raise RuntimeError(f'SolidWorks trim for {node_id} did not yield one face')
                face = _solidworks_interface(faces[0], 'IFace2', self.actual_type_library)
                if face.GetLoopCount() != len(data['loops']):
                    raise RuntimeError(f'SolidWorks changed the number of trim loops for {node_id}')
        else:
            sheet = modeler.CreateSheetFromSurface(carrier, _surface_doubles(data['bounds']))
        return self._insert_surface_body(sheet, node_id, f'{operation} is an evaluated NURBS sheet')

    def _constrain_cylinder_generator(self, sketch, mapper, raw_generator, raw_axis, profile):
        start, end, base_origin = profile['cylinder_generator']
        radial = _sub(start, base_origin)
        radius = _norm(radial)
        datum_start = tuple(map(_as_m, mapper(base_origin)))
        datum_end = tuple(map(_as_m, mapper(_add(start, radial))))
        datum = sketch.CreateCenterLine(*datum_start, 0., *datum_end, 0.)
        if datum is None:
            raise RuntimeError('SolidWorks could not create the cylinder start station')
        library = self.actual_type_library
        axis = _solidworks_interface(raw_axis, 'ISketchSegment', library)
        station = _solidworks_interface(datum, 'ISketchSegment', library)
        generator = _solidworks_interface(raw_generator, 'ISketchLine', library)
        segment = _solidworks_interface(raw_generator, 'ISketchSegment', library)
        point = _solidworks_interface(_maybe_call(generator.GetStartPoint2), 'ISketchPoint', library)
        sketch.AddToDB = False
        self._add_sketch_relation(sketch, 17, axis)
        self._add_sketch_relation(sketch, 17, station)
        self._add_sketch_relation(sketch, 7, axis, segment, check_allowed=True)
        self._add_sketch_relation(sketch, 9, point, station, check_allowed=True)
        radius_anchor = _pt_m(_add(_add(base_origin, _mul(radial, 0.5)),
                                   _mul(_sub(end, start), -0.2)))
        length_anchor = _pt_m(_add(_add(start, _mul(_sub(end, start), 0.5)), _mul(radial, 0.4)))
        self._add_sketch_dimension(self.model.AddDimension2, (point, axis), radius_anchor,
                                   _as_m(radius), 'SurfaceRadius')
        self._add_sketch_dimension(self.model.AddDimension2, (segment,), length_anchor,
                                   _as_m(_distance(start, end)), 'SurfaceHeight')

    def _cylindrical_surface(self, params, node_id):
        context = params.get('_surface_context') or {}
        origin = _surface_point(params.get('origin') or (0., 0., 0.), context)
        axis = _unit(_surface_vector(params.get('axis') or (0., 0., 1.), context))
        raw_x = _surface_vector(params['x_direction'], context)
        x_axis = _unit(_sub(raw_x, _mul(axis, _dot(raw_x, axis))))
        u_start, u_end = params['u_range']
        v_start, v_end = params['v_range']
        radial = _add(_mul(x_axis, math.cos(u_start)), _mul(_cross(axis, x_axis), math.sin(u_start)))
        normal = _unit(_cross(radial, axis))
        radius = float(params['radius'])
        base = _add(origin, _mul(radial, radius))
        start = _add(base, _mul(axis, v_start))
        end = _add(base, _mul(axis, v_end))
        profile = {
            'kind': 'wire', 'normal': normal,
            'edges': [{'kind': 'edge', 'type': 'line', 'start': start, 'end': end}],
            'profile_frame': (origin, radial, axis, normal, max(radius, v_end - v_start)),
            'cylinder_generator': (start, end, _add(origin, _mul(axis, v_start))),
        }
        sketch, _, _, _, axis_entity = self._create_profile_sketch(
            profile, normal, f'SimpleCADSketch_{node_id}', use_profile_offset=True, revolve_axis=(origin, axis),
        )
        before = {self._body_name(body) for body in self._surface_bodies()}
        self._clear_selection()
        try:
            if not self._select_entity(sketch) or not self._select_entity(axis_entity, append=True, mark=4):
                raise RuntimeError('SolidWorks could not select the cylindrical generator and its axis')
            feature = self.model.FeatureManager.FeatureRevolve2(
                True, False, False, False, False, False, 0, 0, float(u_end - u_start), 0.,
                False, False, 0., 0., 0, 0., 0., False, False, True,
            )
        finally:
            self._clear_selection()
        return self._finish_surface_feature(feature, before, node_id, 'surface_revolve')
