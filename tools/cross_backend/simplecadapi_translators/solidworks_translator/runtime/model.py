"""SolidWorks runtime fragment: the composed automation runtime."""


# Self-contained fragment: runs inside SolidWorks' host Python where
# simplecadapi is NOT importable; deliberately NOT unified with
# errors.SimpleCADError. Runtime code catches this as RuntimeError.
class SimpleCADUnsupportedOpError(RuntimeError):
    pass


class SimpleCADSolidWorksRuntime(
    SurfaceRuntimeMixin,
    DocumentMetadataMixin,
    SelectionRuntimeMixin,
    SketchRuntimeMixin,
    FeatureRuntimeMixin,
    AdvancedFeatureRuntimeMixin,
    DatumRuntimeMixin,
    BooleanRuntimeMixin,
    BodyProductRuntimeMixin,
    AssemblyRuntimeMixin,
    PersistenceRuntimeMixin,
    NativeEquationMixin,
    ProfileEditMixin,
):
    def __init__(self, payload, document_name, result_node_ids, *, visible=True, solidworks_version='2025'):
        global MODEL_SCALE
        self.payload = payload
        self.graph = payload.get('graph') or {}
        self.nodes = self.graph.get('nodes') or []
        self.node_by_id = {str(node.get('node_id')): node for node in self.nodes}
        self.child_nodes = {}
        for child in self.nodes:
            for input_ref in child.get('inputs') or []:
                input_id = str(
                    input_ref.get('node_id')
                    if isinstance(input_ref, dict)
                    else input_ref
                )
                self.child_nodes.setdefault(input_id, []).append(child)
        self.output_reference_counts = {}
        for child in self.nodes:
            for input_ref in child.get('inputs') or []:
                if isinstance(input_ref, dict):
                    input_id = str(input_ref.get('node_id'))
                    output_slot = int(input_ref.get('output_slot', 0))
                else:
                    input_id = str(input_ref)
                    output_slot = 0
                key = (input_id, output_slot)
                self.output_reference_counts[key] = self.output_reference_counts.get(key, 0) + 1
        self.detail_edge_catalog = {}
        encoded_detail_catalog = payload.get(
            'solidworks_detail_edge_catalog_z'
        )
        if isinstance(encoded_detail_catalog, str) and encoded_detail_catalog:
            try:
                decoded_detail_catalog = json.loads(
                    zlib.decompress(
                        base64.b64decode(encoded_detail_catalog.encode('ascii'))
                    ).decode('ascii')
                )
                if (
                    isinstance(decoded_detail_catalog, dict)
                    and decoded_detail_catalog.get('method') == 'gsm'
                ):
                    self.detail_edge_catalog = dict(
                        decoded_detail_catalog.get('sources') or {}
                    )
            except Exception:
                self.detail_edge_catalog = {}
        self.document_name = document_name
        self.result_node_ids = [str(v) for v in (result_node_ids or [])]
        self.outputs = {}
        self.product_values = {}
        self.selection_payloads = {}
        self.sketch_segments = {}
        self.sketch_constraint_dimensions = {}
        self.sketch_geometry_dimensions = {}
        self.primitive_center_dimensions = {}
        self.position_dimensions = {}
        self.profile_bindings = {}
        self.profile_turns = {}
        self.helix_features = {}
        self.materialized_support_surfaces = {}
        self.materialized_source_body_keys = set()
        self.component_instance_counter = 0
        self.assembly_occurrences = []
        self.degraded_features = []
        self.persisted_topology_maps = {}
        self.captured_topology_source_ids = set()
        self.pending_detail_topology = []
        self.logs = []
        self.source_equations = {}
        self.source_equation_limits = {}
        self.visible = bool(visible)
        self.solidworks_version = normalize_solidworks_version(solidworks_version)
        self.has_native_curve_result = any(
            self.node_by_id.get(node_id, {}).get('op') in {
                'free_boundaries_rwirelist', 'make_select_rwire', 'make_select_rvertex', 'make_point_rvertex',
            } or str(self.node_by_id.get(node_id, {}).get('op')).endswith(('_rworkplane', '_redge', '_rwire'))
            for node_id in self.result_node_ids
        )
        # Standalone 3D sketch outputs are stored directly in document units.
        MODEL_SCALE = 1.0 if self.has_native_curve_result else _model_work_scale(payload)
        self.logs.append(f'SolidWorks working geometry scale: {MODEL_SCALE:.9g}')

        self.sw = None
        self.model = None
        self._owns_solidworks = False
        self.actual_revision = None
        self.actual_type_library = None
        self.solidworks_pid = None
        self.solidworks_session_history = []
        # A failed feature can leave SolidWorks in the middle of a native
        # command.  Closing that document through COM has been observed to
        # crash sldappu.dll while the application is tearing down the model.
        # Keep the failure state so the owning private process can be stopped
        # without entering the unsafe document-destruction path.
        self._translation_failed = False
        try:
            self._start_solidworks()
            self.model = self._new_part()
            self._set_document_title(document_name)
            self._set_mmgs_units()
        except Exception:
            self._translation_failed = True
            self._stop_solidworks()
            raise

    def _start_solidworks(self):
        """Create and verify an owned session, including after a native reopen."""
        if self.sw is not None:
            raise RuntimeError('A SolidWorks session is already attached to this runtime')
        progid = _solidworks_progid(self.solidworks_version)
        private = os.environ.get('SIMPLECAD_SW_PRIVATE_SESSION') == '1'
        self.sw = (_start_private_solidworks(progid, visible=self.visible)
                   if private else win32com.client.DispatchEx(progid))
        self._owns_solidworks = False
        self.actual_revision = None
        self.actual_type_library = None
        self.solidworks_pid = None
        session = {
            'requested_version': self.solidworks_version,
            'pid': None,
            'revision': None,
        }
        self.solidworks_session_history.append(session)
        try:
            # Record the owned PID before any version/configuration failure so
            # an external runner can also clean up a stalled COM server.
            self.solidworks_pid = int(_maybe_call(self.sw.GetProcessID))
            if not private and int(_maybe_call(self.sw.GetDocumentCount)):
                self.sw = None
                self.sw = _start_private_solidworks(progid, visible=self.visible)
                self.solidworks_pid = int(_maybe_call(self.sw.GetProcessID))
            session['pid'] = self.solidworks_pid
            self._owns_solidworks = True
            self.actual_revision = str(_maybe_call(self.sw.RevisionNumber))
            session['revision'] = self.actual_revision
            _verify_solidworks_revision(self.solidworks_version, self.actual_revision)
            self.sw, self.actual_type_library = _bind_solidworks_dispatch(
                self.sw, self.solidworks_version
            )
            session['type_library'] = self.actual_type_library
            self.sw.Visible = self.visible
            try:
                self.sw.CommandInProgress = True
            except Exception:
                pass
            message = (
                'SIMPLECAD_SW_SESSION=%s'
                % json.dumps(session, sort_keys=True)
            )
            self.logs.append(message)
            print(message, flush=True)
            return self.sw
        except Exception:
            self._translation_failed = True
            self._stop_solidworks()
            raise

    def _stop_solidworks(self):
        """Close only this runtime's isolated application, regardless of visibility.

        SolidWorks 2023 can access freed document state when a failed feature
        is followed by ``CloseDoc`` and ``ExitApp``.  A private process is
        owned exclusively by this runtime, so failure cleanup terminates that
        exact PID and releases the Python COM references without asking
        SolidWorks to destroy the half-created feature tree.
        """
        sw = self.sw
        owned = self._owns_solidworks
        model = self.model
        pid = self.solidworks_pid
        self.model = None
        self.sw = None
        self._owns_solidworks = False
        if sw is None or not owned:
            return
        if self._translation_failed:
            self._terminate_owned_solidworks(pid)
            return
        try:
            sw.CommandInProgress = False
        except Exception:
            pass
        if model is not None:
            try:
                sw.CloseDoc(_maybe_call(model.GetTitle))
            except Exception:
                pass
        try:
            if not int(_maybe_call(sw.GetDocumentCount)):
                sw.ExitApp()
        except Exception:
            pass

    def _terminate_owned_solidworks(self, pid):
        """Stop a failed, runtime-owned SolidWorks process without COM teardown."""
        if not pid:
            return
        try:
            import ctypes
            from ctypes import wintypes

            kernel32 = ctypes.WinDLL('kernel32', use_last_error=True)
            kernel32.OpenProcess.argtypes = (
                wintypes.DWORD, wintypes.BOOL, wintypes.DWORD,
            )
            kernel32.OpenProcess.restype = wintypes.HANDLE
            kernel32.TerminateProcess.argtypes = (wintypes.HANDLE, wintypes.UINT)
            kernel32.TerminateProcess.restype = wintypes.BOOL
            kernel32.WaitForSingleObject.argtypes = (wintypes.HANDLE, wintypes.DWORD)
            kernel32.WaitForSingleObject.restype = wintypes.DWORD
            kernel32.CloseHandle.argtypes = (wintypes.HANDLE,)
            kernel32.CloseHandle.restype = wintypes.BOOL
            process = kernel32.OpenProcess(0x00100001, False, int(pid))
            if not process:
                raise ctypes.WinError(ctypes.get_last_error())
            try:
                if not kernel32.TerminateProcess(process, 1):
                    raise ctypes.WinError(ctypes.get_last_error())
                if kernel32.WaitForSingleObject(process, 5000) != 0:
                    raise RuntimeError('SolidWorks did not exit after failure cleanup')
                message = 'SIMPLECAD_SW_ABORTED_SESSION=' + json.dumps(
                    {'pid': int(pid), 'reason': 'translation_failure'},
                    sort_keys=True,
                )
                self.logs.append(message)
                print(message, flush=True)
            finally:
                kernel32.CloseHandle(process)
        except Exception as exc:
            # Preserve the original feature exception.  The runner can still
            # identify and clean up this PID from SIMPLECAD_SW_SESSION.
            self.logs.append(
                'SIMPLECAD_SW_ABORT_CLEANUP_FAILED=' + json.dumps(
                    {'pid': int(pid), 'error': str(exc)},
                    ensure_ascii=True,
                    sort_keys=True,
                )
            )

    def _result_dependency_ids(self, result_node_ids):
        needed = set()
        pending = [str(node_id) for node_id in (result_node_ids or [])]
        while pending:
            node_id = pending.pop()
            if node_id in needed:
                continue
            node = self.node_by_id.get(node_id)
            if not isinstance(node, dict):
                continue
            needed.add(node_id)
            for ref in node.get('inputs') or []:
                if isinstance(ref, dict) and ref.get('node_id') is not None:
                    pending.append(str(ref.get('node_id')))
            params = node.get('params') or {}
            for key in ('selected_edge_node_ids', 'selected_face_node_ids'):
                pending.extend(str(value) for value in (params.get(key) or []))
        return needed

    def run(self, output_path=None):
        if not self.result_node_ids:
            self.result_node_ids = [str(node.get('node_id')) for node in self.nodes[-1:]]
        active_node_ids = self._result_dependency_ids(self.result_node_ids)
        processed = 0
        total = len(active_node_ids) or len(self.nodes)
        for node in self.nodes:
            if active_node_ids and str(node.get('node_id')) not in active_node_ids:
                continue
            if processed % 25 == 0:
                print(
                    f'SIMPLECAD_SW_PROGRESS={processed}/{total}:'
                    f'{node.get("node_id")}:{node.get("op")}',
                    flush=True,
                )
            node_started = time.perf_counter()
            try:
                self._emit_node(node)
            except Exception:
                raise
            node_elapsed = time.perf_counter() - node_started
            if node_elapsed >= 5.0:
                print(
                    f'SIMPLECAD_SW_SLOW_NODE={node.get("node_id")}:'
                    f'{node.get("op")}:{node_elapsed:.3f}',
                    flush=True,
                )
            processed += 1

        self.finalize(output_path=output_path)

    def finalize(self, output_path=None):
        self._materialize_terminal_geometry()
        self._persist_source_equations()
        if self.logs:
            print('\n'.join(self.logs), flush=True)
        final_bodies = self._result_bodies()
        if not final_bodies and not any(
            any(value.get(key) is not None for key in ('native_boundary', 'datum_feature'))
            for node_id in self.result_node_ids for value in self.outputs.get(node_id, [])
            if isinstance(value, dict)
        ):
            raise RuntimeError('SolidWorks translator produced no final bodies or reference geometry')
        if (self.has_native_curve_result and output_path
                and os.path.splitext(output_path)[1].lower() in {'.step', '.stp'}):
            raise SimpleCADUnsupportedOpError('SolidWorks reference geometry requires native SLDPRT output')
        # An assembly used only to select a solid must not export its other instances.
        if all(self.node_by_id[node_id]['op'] == 'make_part_rpart' for node_id in self.result_node_ids):
            self.assembly_occurrences.clear()
        retained_source_bodies = [
            occurrence.get('source_body')
            for occurrence in self.assembly_occurrences
            if occurrence.get('source_body') is not None
        ]
        if not final_bodies:
            for body in self._surface_bodies() + self._solid_bodies():
                body.HideBody(True)
        elif any(self._surface_result_values()):
            if any(value.get('kind') != 'surface_body'
                   for node_id in self.result_node_ids for value in self.outputs.get(node_id, [])
                   if isinstance(value, dict)):
                raise SimpleCADUnsupportedOpError('SolidWorks mixed solid and surface output is not implemented')
            self._discard_intermediate_solids()
            final_bodies = self._finalize_surface_bodies(final_bodies)
        else:
            for sheet in self._surface_bodies():
                sheet.HideBody(True)
            final_bodies = self._prune_to_bodies(
                final_bodies, retained_bodies=retained_source_bodies
            )
            final_bodies = self._restore_model_scale(
                final_bodies, retained_bodies=retained_source_bodies
            )
            self._apply_result_appearance(final_bodies)
        if (
            self.assembly_occurrences
            and len(self.assembly_occurrences) == len(final_bodies)
        ):
            for occurrence, final_body in zip(
                self.assembly_occurrences, final_bodies
            ):
                occurrence['body'] = final_body
                occurrence['expected_bbox'] = self._box_from_entity(
                    final_body
                )
                # The unplaced source snapshot was captured when the terminal
                # part branch was materialized. By this point Keep Bodies may
                # have consumed both final and source Body2 proxies.
        try:
            self.model.ForceRebuild3(False)
        except Exception:
            pass
        # Internal names are used by native topology retry after the first
        # save.  Rename only when that lookup path is complete.
        if not (
            self.pending_detail_topology
            and output_path
            and not self.assembly_occurrences
        ):
            self._apply_readable_feature_names()
        self._persist_document_metadata()
        if output_path:
            extension = os.path.splitext(output_path)[1].lower()
            if extension not in ('.step', '.stp', '.sldprt'):
                raise ValueError('SolidWorks part output must end in .sldprt, .step, or .stp')
            native_part_path = (os.path.abspath(output_path) if extension == '.sldprt'
                                else _native_part_output_path(output_path))
            self._save_native_part(native_part_path)
            if self.pending_detail_topology and not self.assembly_occurrences:
                self._reopen_native_part(native_part_path)
                self._retry_pending_detail_topology()
                self._apply_readable_feature_names()
                self._persist_document_metadata()
                self._save_native_part(native_part_path)
            if extension in ('.step', '.stp'):
                self._save_step(output_path)
            if self.assembly_occurrences:
                self._save_native_assembly(
                    output_path,
                    _native_assembly_output_path(output_path),
                )
        if self.logs:
            print('\n'.join(self.logs))

    def finish(self):
        self._stop_solidworks()
        try:
            pythoncom.CoUninitialize()
        except Exception:
            pass

    def emit_node(self, node):
        """Translate a graph node; operation failures must propagate."""
        try:
            return self._emit_node(node)
        except Exception:
            self._translation_failed = True
            raise

    def mark_failed(self, error=None):
        """Mark a generated script as failed before its ``finally`` cleanup."""
        self._translation_failed = True

    def _input_ids(self, node):
        return [str(ref.get('node_id')) for ref in (node.get('inputs') or []) if isinstance(ref, dict)]

    def _is_terminal_part_feature(self, node_id):
        if str(node_id) in self.result_node_ids:
            return True
        children = self.child_nodes.get(str(node_id)) or []
        return bool(children) and all(
            str(child.get('op') or '') in {
                'make_part_rpart',
                'make_assign_material_rpart',
            }
            for child in children
        )

    def _mark_degraded(self, feature_name, reason):
        marker = {
            'feature': str(feature_name),
            'reason': str(reason),
        }
        if marker not in self.degraded_features:
            self.degraded_features.append(marker)
        self.logs.append(
            'SIMPLECAD_SW_DEGRADED=' + json.dumps(
                marker, ensure_ascii=True, sort_keys=True
            )
        )

    def _first_output(self, node_id):
        outputs = self.outputs.get(str(node_id)) or []
        if not outputs:
            raise RuntimeError(f'Missing graph output for {node_id}')
        return outputs[0]

    def _referenced_output(self, ref):
        node_id = str(ref['node_id'])
        values = self.outputs.get(node_id) or []
        slot = ref.get('output_slot')
        if slot is None and len(values) > 1:
            raise SimpleCADUnsupportedOpError(
                f'The source graph does not record which output of {node_id} this operation consumes'
            )
        slot = int(slot or 0)
        if not 0 <= slot < len(values):
            raise RuntimeError(f'Missing graph output {slot} of {node_id}')
        return values[slot]

    def _set_output(self, node, values):
        node_id = str(node.get('node_id'))
        if not isinstance(values, list):
            values = [values]
        for value in values:
            if not isinstance(value, dict):
                continue
            if value.get('kind') == 'compound':
                bodies = [
                    body for body in value.get('bodies') or []
                    if body is not None
                ]
                value.setdefault(
                    '_body_names', [self._body_name(body) for body in bodies]
                )
                value.setdefault(
                    '_body_bboxes', [
                        self._box_from_entity(body) for body in bodies
                    ],
                )
                value.setdefault(
                    '_body_persist_refs', [
                        self._persistent_reference_bytes(body) for body in bodies
                    ],
                )
                continue
            if value.get('kind') != 'body':
                continue
            body = value.get('body')
            if body is None:
                continue
            value.setdefault('_body_name', self._body_name(body))
            value.setdefault('_body_bbox', self._box_from_entity(body))
            value.setdefault('_body_persist_ref', self._persistent_reference_bytes(body))
            if '_body_snapshot' not in value:
                try:
                    value['_body_snapshot'] = self._copy_temp_body(body)
                except Exception as exc:
                    self.logs.append(
                        f'body snapshot failed for {node_id}: {exc}'
                    )
        self.outputs[node_id] = values
        return values

    def _emit_node(self, node):
        op = str(node.get('op'))
        params = node.get('params') or {}
        node_id = str(node.get('node_id'))
        inputs = self._input_ids(node)

        if op in {'load_brep_region_rshell', 'load_brep_region_rsolid'}:
            return self._set_output(node, _import_brep_region(self, node))
        if op.endswith('_rworkplane'):
            return self._set_output(node, self._workplane_feature(op, node['inputs'], params, node_id))
        if op == 'make_point_rvertex':
            coordinates = _surface_point((params['x'], params['y'], params['z']), params['_feature_context'])
            point, feature = self._native_datum_point(coordinates, f'SimpleCAD_{node_id}_point')
            return self._set_output(node, {'kind': 'vertex', 'point': point, 'datum_feature': feature,
                                           'coordinates': coordinates})
        if '_evaluated_curve' in params:
            curve = dict(params['_evaluated_curve'])
            if node_id in self.result_node_ids:
                curve['native_boundary'] = self._create_3d_path_sketch(curve, f'SimpleCADSketch_{node_id}_spline')
            self._mark_degraded(node_id, f'{op} transfers the evaluated spline without its upstream construction history')
            return self._set_output(node, curve)
        if op == 'make_interpolated_spline_redge':
            exact = params.get('_exact_bspline')
            if isinstance(exact, dict) and exact.get('control_points'):
                return self._set_output(node, {
                    'kind': 'edge',
                    'type': 'spline',
                    'controls': [_v3(point) for point in (exact.get('control_points') or [])],
                    'degree': int(exact.get('degree') or 3),
                    'knots': [float(value) for value in (exact.get('knots') or [])],
                    'multiplicities': [int(value) for value in (exact.get('multiplicities') or [])],
                    'weights': [float(value) for value in (exact.get('weights') or [])],
                    'periodic': bool(params.get('periodic', False)),
                })
            points = params.get('points') or []
            return self._set_output(node, {
                'kind': 'edge',
                'type': 'spline',
                'controls': [_v3(point) for point in points],
                'periodic': bool(params.get('periodic', False)),
            })
        if op == 'make_box_rsolid':
            width = float(params.get('width', 0.0))
            height = float(params.get('height', 0.0))
            depth = float(params.get('depth', 0.0))
            center = _v3(params.get('bottom_face_center') or (0.0, 0.0, 0.0))
            x0, x1 = center[0] - width * 0.5, center[0] + width * 0.5
            y0, y1 = center[1] - height * 0.5, center[1] + height * 0.5
            z = center[2]
            points = [(x0, y0, z), (x1, y0, z), (x1, y1, z), (x0, y1, z)]
            edges = [
                {'kind': 'edge', 'type': 'line', 'start': points[index], 'end': points[(index + 1) % 4]}
                for index in range(4)
            ]
            profile = {
                'kind': 'face',
                'outer': {'kind': 'wire', 'edges': edges},
                'inners': [],
                'normal': (0.0, 0.0, 1.0),
                'box_dimensions': (center, width, height),
                'primitive_center': (node_id, center),
            }
            body = self._extrude_profile(
                profile, {'direction': (0.0, 0.0, 1.0), 'distance': depth}, node_id
            )
            return self._set_output(node, {'kind': 'body', 'body': body})
        if op == 'make_cylinder_rsolid':
            center = _v3(params.get('bottom_face_center') or (0.0, 0.0, 0.0))
            axis = _unit(params.get('axis') or (0.0, 0.0, 1.0))
            offset = (0., 0., 0.)
            if max(map(abs, axis)) < 1. - 1e-10:
                offset = self._position_offset(node, 'bottom_face_center')
                center = _sub(center, offset)
            radius = float(params.get('radius', 0.0))
            profile = {
                'kind': 'face',
                'outer': {
                    'kind': 'wire',
                    'edges': [{
                        'kind': 'edge',
                        'type': 'circle',
                        'sketch_entity_id': 'primitive_circle',
                        'dimension_center': True,
                        'center': center,
                        'radius': radius,
                        'normal': axis,
                        '_kernel_x_axis': _plane_axes(axis)[0],
                    }],
                },
                'inners': [],
                'normal': axis,
                'primitive_center': (node_id, center),
                'constraints': [{
                    'id': 'primitive_radius',
                    'native_name': 'CylinderRadius',
                    'kind': 'radius',
                    'targets': [{'entity_id': 'primitive_circle'}],
                    'value': radius,
                }],
            }
            body = self._extrude_profile(
                profile,
                {'direction': axis, 'distance': float(params.get('height', 0.0))},
                node_id,
            )
            body = self._position_body(body, node_id, offset)
            return self._set_output(node, {'kind': 'body', 'body': body})
        if op == 'make_cone_rsolid':
            bottom = _v3(params.get('bottom_face_center') or (0.0, 0.0, 0.0))
            axis = _unit(params.get('axis') or (0.0, 0.0, 1.0))
            radial, _unused = _plane_axes(axis)
            profile = _dimensioned_cone_profile(node_id, bottom, axis, radial, float(params['height']),
                                                float(params['bottom_radius']), float(params['top_radius']))
            profile['workplane'] = self._point_datum_plane(
                bottom, profile['normal'], f'SimpleCAD_{node_id}_section', axes=(radial, axis))
            body = self._revolve_profile(
                profile, {'origin': bottom, 'axis': axis, 'angle': 360.0}, node_id
            )
            return self._set_output(node, {'kind': 'body', 'body': body})
        if op == 'make_sphere_rsolid':
            center = _v3(params.get('center') or (0.0, 0.0, 0.0))
            offset = self._position_offset(node, 'center')
            center = _sub(center, offset)
            radius = float(params.get('radius', 0.0))
            axis = (0.0, 0.0, 1.0)
            radial = (1.0, 0.0, 0.0)
            profile = _dimensioned_sphere_profile(node_id, center, axis, radial, radius)
            body = self._revolve_profile(
                profile, {'origin': center, 'axis': axis, 'angle': 360.0}, node_id
            )
            children = self.child_nodes.get(node_id, ())
            if any(offset) and len(children) == 1 and node_id not in self.result_node_ids:
                rotation = children[0]
                if (rotation['op'] == 'make_rotate_rshape'
                        and rotation['params'].get('origin') == params['center']
                        and (rotation.get('param_exprs') or {}).get('origin') == node['param_exprs']['center']):
                    # Rotate the unplaced sphere around its local centre, then place it once.
                    return self._set_output(node, {'kind': 'body', 'body': body, 'pending_center': offset})
            body = self._position_body(body, node_id, offset)
            return self._set_output(node, {'kind': 'body', 'body': body})
        if op == 'apply_tag_rselection':
            value = self._first_output(inputs[0])
            if isinstance(value, dict):
                value = dict(value)
                value.setdefault('tag_bindings', []).append(
                    dict(params.get('tag_binding') or {})
                )
            return self._set_output(node, value)
        if op == 'make_line_redge':
            edge = {'kind': 'edge', 'type': 'line', 'start': _v3(params['start']), 'end': _v3(params['end'])}
            if node.get('param_exprs'):
                edge['line_node'] = node_id
            return self._set_output(node, edge)
        if op == 'make_circle_redge':
            return self._set_output(node, {
                'kind': 'edge',
                'type': 'circle',
                'center': _v3(params.get('center')),
                'radius': float(params.get('radius', 1.0)),
                'normal': _unit(params.get('normal') or (0.0, 0.0, 1.0)),
                '_kernel_x_axis': params.get('_kernel_x_axis'),
                '_kernel_y_axis': params.get('_kernel_y_axis'),
            })
        if op == 'make_ellipse_redge':
            center = _v3(params.get('center'))
            normal = _unit(params.get('normal') or (0.0, 0.0, 1.0))
            default_x, _ = _plane_axes(normal)
            major_direction = _v3(params.get('major_direction'), default=default_x)
            x_axis = _unit(_sub(major_direction, _mul(normal, _dot(normal, major_direction))),
                           fallback=default_x)
            y_axis = _unit(_cross(normal, x_axis))
            return self._set_output(node, {
                'kind': 'edge', 'type': 'ellipse', 'center': center,
                'major': _add(center, _mul(x_axis, float(params['major_radius']))),
                'minor': _add(center, _mul(y_axis, float(params['minor_radius']))),
                'normal': normal,
            })
        if op == 'make_angle_arc_redge':
            return self._set_output(node, {
                'kind': 'edge',
                'type': 'angle_arc',
                'center': _v3(params.get('center')),
                'radius': float(params.get('radius', 1.0)),
                'start_angle': float(params.get('start_angle', 0.0)),
                'end_angle': float(params.get('end_angle', 0.0)),
                'normal': _unit(params.get('normal') or (0.0, 0.0, 1.0)),
                '_kernel_x_axis': params.get('_kernel_x_axis'),
                '_kernel_y_axis': params.get('_kernel_y_axis'),
            })
        if op == 'make_three_point_arc_redge':
            return self._set_output(node, {'kind': 'edge', 'type': 'three_point_arc', 'start': _v3(params.get('start')), 'middle': _v3(params.get('middle')), 'end': _v3(params.get('end'))})
        if op == 'make_spline_redge':
            controls = params.get('control_points') or params.get('controls') or params.get('points') or []
            return self._set_output(node, {
                'kind': 'edge',
                'type': 'spline',
                'controls': [_v3(point) for point in controls],
                'editable_weights': True,
                'degree': int(params.get('degree') or min(3, max(1, len(controls) - 1))),
                'knots': [float(value) for value in (params.get('knots') or [])],
                'multiplicities': [int(value) for value in (params.get('multiplicities') or [])],
                'weights': [float(value) for value in (params.get('weights') or [])],
                'periodic': bool(params.get('periodic', False)),
            })
        if op == 'make_helix_redge':
            return self._set_output(node, {'kind': 'edge', 'type': 'helix', 'params': dict(params),
                                           'helix_node': node_id})
        if op == 'make_wire_from_edges_rwire':
            edges = []
            for ref in node['inputs']:
                value = self._referenced_output(ref)
                if isinstance(value, dict) and value.get('kind') == 'wire':
                    edges.extend(value.get('edges') or [])
                else:
                    edges.append(value)
            return self._set_output(node, {'kind': 'wire', 'edges': edges})
        if op in {'make_face_from_wire_rface', 'make_face_from_wires_rface'}:
            wires = [self._referenced_output(ref) for ref in node['inputs']]
            expected = 1 + int(params.get('inner_wire_count', 0))
            if len(wires) != expected:
                raise RuntimeError(f'{op} requires {expected} ordered wire inputs')
            profile = {'kind': 'face', 'outer': wires[0], 'inners': wires[1:], 'wire_profile': True,
                       'normal': _unit(params.get('normal') or (0.0, 0.0, 1.0))}
            if node_id in self.result_node_ids:
                profile = {'kind': 'surface_body', 'body': self._planar_sheet(profile, node_id)}
            return self._set_output(node, profile)
        if op.endswith('_rsketch'):
            parent = self._first_output(inputs[0]) if inputs else {}
            plane = parent if parent.get('kind') == 'workplane' else parent.get('workplane')
            origin = ((node.get('param_exprs') or {}).get('plane') or {}).get('origin')
            return self._set_output(node, {'kind': 'sketch_ir', 'workplane': plane,
                                           'plane_refs': (node.get('param_exprs') or {}).get('plane') or parent.get('plane_refs'),
                                           'origin_exprs': origin or parent.get('origin_exprs')})
        if op in {'make_wire_from_sketch_rwire', 'make_face_from_sketch_rface'}:
            profile = _solved_sketch_profile(params, face=op == 'make_face_from_sketch_rface')
            profile['boundary_width'] = _edited_rectangle(node['inputs'],self.node_by_id,params['sketch'])
            profile['source_sketch_entity_order'] = [
                str(entity['id']) for entity in params['sketch'].get('entities') or []
            ]
            profile['source_sketch_param_exprs'] = (
                (node.get('param_exprs') or {}).get('sketch') or {}
            )
            workplane = self._first_output(inputs[0]).get('workplane') if inputs else None
            if workplane is not None:
                profile['workplane'] = workplane['datum_feature']
                profile['origin_reference'] = workplane['origin_reference']
            profile['source_sketch_node'] = node_id
            if inputs and workplane is None:
                profile['origin_exprs'] = self._first_output(inputs[0]).get('origin_exprs')
                profile['plane_refs'] = self._first_output(inputs[0]).get('plane_refs')
            return self._set_output(node, profile)
        if op == 'make_extrude_rsolid':
            value = (self._referenced_output(node['inputs'][0]) if inputs
                     else self._press_pull_profile(params, node_id))
            if value.get('kind') == 'face' and value.get('source_ref'):
                source = self._referenced_output(value['source_ref'])
                if source.get('region'):
                    face = self._surface_support_face(node['inputs'][0])
                    sheet = source['body']
                    if len(self._body_faces(sheet)) != 1:
                        sheet = self._offset_sheet_from_faces([face], node_id)
                    value = {'kind': 'surface_body', 'body': sheet}
            if value.get('kind') == 'surface_body':
                sheet = value['body']
                face, = self._body_faces(sheet)
                normal = self._face_signature(face).get('normal')
                direction = _unit(params['direction'])
                if not normal or abs(abs(_dot(normal, direction)) - 1.) > 1e-7:
                    raise SimpleCADUnsupportedOpError('SolidWorks sheet-based extrusion requires a planar, normal direction')
                distance = float(params['distance']) * (1. if _dot(normal, direction) > 0. else -1.)
                body = self._thicken_sheet(sheet, distance, node_id)
            else:
                value, offset = self._local_profile(node, value)
                value, turn = self._profile_turn(value, params)
                body = self._extrude_profile(value, params, node_id)
                if turn:
                    angle, origin, plane, refs = turn
                    feature = f'SimpleCAD_{node_id}_profile_turn'
                    body = self._rotate_body_feature(body, (0., 0., 1.), angle, origin, feature, require_native=True)
                    self.profile_turns[node_id] = (feature, plane, refs)
                body = self._position_body(body, node_id, offset)
            if isinstance(body, list):
                return self._set_output(node, {'kind': 'compound', 'bodies': body})
            return self._set_output(node, {'kind': 'body', 'body': body})
        if op == 'make_extrude_taper_rsolid':
            profile = self._first_output(inputs[0])
            vector = _v3(params['vector'])
            taper = float(params['taper'])
            if abs(abs(_dot(_unit(vector), self._profile_normal(profile))) - 1.0) > 1.0e-8:
                raise SimpleCADUnsupportedOpError(
                    'SolidWorks tapered extrusion currently requires a profile-normal vector'
                )
            if profile.get('inners') and taper != 0.0:
                raise SimpleCADUnsupportedOpError(
                    'SolidWorks tapered extrusion with inner loops requires a separately verified hole draft mapping'
                )
            body = self._extrude_profile(
                profile, {'direction': vector, 'distance': _norm(vector), 'taper': taper}, node_id
            )
            return self._set_output(node, {'kind': 'body', 'body': body})
        if op == 'make_revolve_rsolid':
            value, offset = self._local_profile(node, self._first_output(inputs[0]))
            if any(offset):
                params = dict(params, origin=_sub(params['origin'], offset))
            body = self._revolve_profile(value, params, node_id)
            body = self._position_body(body, node_id, offset)
            return self._set_output(node, {'kind': 'body', 'body': body})
        if op == 'make_loft_rsolid':
            body = self._loft_profiles([self._referenced_output(ref) for ref in node['inputs']], params, node_id)
            return self._set_output(node, {'kind': 'body', 'body': body})
        if op == 'make_loft_rshell':
            body = self._loft_surface_profiles([self._referenced_output(ref) for ref in node['inputs']], params, node_id)
            return self._set_output(node, {'kind': 'surface_body', 'body': body})
        if op == 'free_boundaries_rwirelist':
            shell = self._first_output(inputs[0])
            if shell['kind'] != 'surface_body':
                raise SimpleCADUnsupportedOpError('SolidWorks free boundaries require a live sheet body')
            return self._set_output(node, self._create_free_boundaries(shell['body'], params, node_id))
        if op == 'make_cylindrical_surface_rface':
            return self._set_output(node, {'kind': 'surface_body', 'body': self._cylindrical_surface(params, node_id)})
        if op == 'make_bezier_surface_rface':
            return self._set_output(node, {'kind': 'surface_body', 'body': self._bezier_surface(params, node_id)})
        if op == 'make_surface_patch_rface' and not params.get('hole_count'):
            refs = node['inputs']
            modes = params['boundaries']
            if not params.get('support_count'):
                edges = [self._referenced_output(ref) for ref in refs]
                if (len(edges) == 1 and edges[0].get('type') == 'circle'
                        and modes[0]['continuity'] == 'C0' and self.child_nodes.get(node_id)
                        and all(child['op'] == 'make_extrude_rsolid' for child in self.child_nodes[node_id])):
                    return self._set_output(node, {'kind': 'face', 'normal': edges[0]['normal'],
                                                    'outer': {'kind': 'wire', 'edges': edges}, 'inners': []})
                if (all(item['continuity'] == 'C0' for item in modes)
                        and all(edge.get('type') in {'line', 'three_point_arc', 'angle_arc', 'spline'} for edge in edges)):
                    return self._set_output(node, {'kind': 'surface_body',
                                                   'body': self._fill_surface(edges, params, node_id)})
            elif all(item.get('has_support') for item in modes):
                sheet = self._fill_supported_surface(refs, params, node_id)
                if sheet is not None:
                    return self._set_output(node, {'kind': 'surface_body', 'body': sheet})
        if op == 'trim_surface_rface':
            if '_cylindrical_trim' in params:
                body = self._trim_cylindrical_surface(node['inputs'][0], params['_cylindrical_trim'], node_id)
                return self._set_output(node, {'kind': 'surface_body', 'body': body})
            native_trim = self._trim_planar_surface(node['inputs'], params, node_id)
            if native_trim is None and params['_evaluated_surface'].get('bilinear_isoparametric_trim'):
                native_trim = self._trim_bilinear_surface(node['inputs'], node_id)
            if native_trim is not None:
                return self._set_output(node, {'kind': 'surface_body', 'body': native_trim})
        if '_evaluated_surface' in params:
            return self._set_output(node, {'kind': 'surface_body', 'body': self._evaluated_surface(params, node_id, op)})
        if op == 'make_ruled_surface_rface':
            body = self._ruled_surface([self._first_output(input_id) for input_id in inputs], node_id)
            return self._set_output(node, {'kind': 'surface_body', 'body': body})
        if op in {'sew_faces_rshell', 'fill_holes_rshell'}:
            users = self.child_nodes.get(node_id, [])
            form_solid = (node_id not in self.result_node_ids and len(users) == 1
                          and users[0]['op'] == 'make_solid_from_shell_rsolid')
            if op == 'fill_holes_rshell':
                shell = self._first_output(inputs[0])
                if shell['kind'] != 'surface_body':
                    raise SimpleCADUnsupportedOpError('SolidWorks Fill Holes requires a live sheet body')
                body = self._fill_shell_holes(shell['body'], params, node_id, form_solid=form_solid)
            else:
                body = self._knit_surface_faces(inputs, params, node_id, form_solid=form_solid)
            kind = 'knit_solid' if form_solid else 'surface_body'
            return self._set_output(node, {'kind': kind, 'body': body})
        if op == 'make_solid_from_shell_rsolid':
            shell = self._first_output(inputs[0])
            if shell.get('kind') == 'knit_solid':
                body = shell['body']
            elif shell.get('kind') == 'surface_body':
                body = self._thicken_sheet(shell['body'], 0., node_id, fill_volume=True)
            else:
                raise SimpleCADUnsupportedOpError('SolidWorks solid-from-shell requires a closed native sheet body')
            return self._set_output(node, {'kind': 'body', 'body': body})
        if op == 'make_sweep_rsolid':
            body = self._sweep_profile(self._first_output(inputs[0]), self._first_output(inputs[1]), params, node_id)
            return self._set_output(node, {'kind': 'body', 'body': body})
        if op == 'make_sweep_multisection_rsolid':
            body = self._multisection_sweep(node['inputs'], params, node_id)
            return self._set_output(node, {'kind': 'body', 'body': body})
        if op == 'make_twisted_sweep_rsolid':
            body = self._twisted_sweep(self._referenced_output(node['inputs'][0]), params, node_id)
            return self._set_output(node, {'kind': 'body', 'body': body})
        if op == 'make_draft_rsolid':
            body = self._draft_body(node['inputs'], params, node_id)
            return self._set_output(node, {'kind': 'body', 'body': body})
        if op == 'make_extrude_until_rsolid':
            profile = self._referenced_output(node['inputs'][0])
            target_index, selector = params['_extrusion_stop']
            target = self._body_from_value(self._referenced_output(node['inputs'][target_index + 1]))
            faces = [(face, self._face_signature(face)) for face in self._body_faces(target)]
            stop = _best_by_geometry(faces, selector, f'{node_id} extrusion stop')
            direction = _surface_vector(params['direction'], params['_feature_context'])
            if params['until'].upper() in {'FIRST', 'PREVIOUS'}:
                direction = _mul(direction, -1.)
            body = self._extrude_profile(profile, {'distance': 1., 'direction': direction, '_end_face': stop}, node_id)
            return self._set_output(node, {'kind': 'body', 'body': body})
        if op == 'make_offset_rsolid':
            body = self._offset_solid(node['inputs'], params, node_id)
            return self._set_output(node, {'kind': 'body', 'body': body})
        if op == 'make_inset_face_rsolid':
            body = self._inset_face(node['inputs'], params, node_id)
            return self._set_output(node, {'kind': 'body', 'body': body})
        if op in {'make_2d_cut_rface', 'make_2d_union_rface', 'make_2d_intersect_rface'}:
            body = self._planar_boolean(op, node['inputs'], params, node_id)
            return self._set_output(node, {'kind': 'surface_body', 'body': body})
        if op in {'make_cut_rsolid_list', 'make_boolean_rsolidlist'}:
            bodies = self._set_boolean_feature(node, params)
            return self._set_output(node, [{'kind': 'body', 'body': body} for body in bodies])
        if op == 'make_cut_rsolid':
            base_ref, *tool_refs = node['inputs']
            if base_ref in tool_refs:
                raise SimpleCADUnsupportedOpError(
                    f'{node_id} subtracts its entire base and cannot produce a solid'
                )
            bases = self._bodies_from_value(self._referenced_output(base_ref))
            tool_entries = []
            for ref in self._unique_boolean_input_refs(tool_refs):
                value = self._referenced_output(ref)
                needs_copy = self._boolean_input_needs_copy(ref)
                tool_entries.extend(
                    (body, needs_copy)
                    for body in self._bodies_from_value(value)
                )
            tools = [body for body, _needs_copy in tool_entries]
            tool_copy_flags = [needs_copy for _body, needs_copy in tool_entries]
            base_copy_flag = self._boolean_input_needs_copy(base_ref)
            if len(bases) > 1:
                # A disjoint Union is a live body set, not a failed single-body
                # union. Apply the shared cutters independently to each target
                # section. A cutter may belong to at most one section here;
                # otherwise SolidWorks would consume the same live tool twice.
                tool_owners = []
                for tool in tools:
                    owners = [
                        index for index, base in enumerate(bases)
                        if self._body_intersection_has_volume(base, tool)
                    ]
                    tool_owners.append(owners)
                cut_bodies = []
                for base_index, base in enumerate(bases):
                    section_tools = []
                    section_tool_copy_flags = []
                    for tool, owners, needs_copy in zip(
                        tools, tool_owners, tool_copy_flags,
                    ):
                        if base_index in owners:
                            section_tools.append(tool)
                            section_tool_copy_flags.append(needs_copy)
                    section_result = self._boolean_body(
                        base,
                        section_tools,
                        SWBODYCUT,
                        f'SimpleCAD_{node_id}_section_{base_index + 1}',
                        # Bbox-disjoint tools are exact no-ops for this section.
                        skip_non_intersecting=True,
                        allow_split_sections=True,
                        prefer_native=True,
                        copy_base=base_copy_flag,
                        copy_tools=section_tool_copy_flags,
                    )
                    if isinstance(section_result, list):
                        cut_bodies.extend(section_result)
                    else:
                        cut_bodies.append(section_result)
                self.logs.append(
                    f'cut SimpleCAD_{node_id} preserved '
                    f'{len(cut_bodies)} live result sections'
                )
                if len(cut_bodies) > 1:
                    return self._set_output(
                        node, {'kind': 'compound', 'bodies': cut_bodies}
                    )
                return self._set_output(
                    node, {'kind': 'body', 'body': cut_bodies[0]}
                )
            body = self._boolean_body(
                bases[0],
                tools,
                SWBODYCUT,
                f'SimpleCAD_{node_id}',
                skip_non_intersecting=bool(params.get('skip_non_intersecting', False)),
                # Keep the edited base live even when this Cut is followed by
                # another graph node; static boolean copies sever propagation.
                prefer_native=True,
                copy_base=base_copy_flag,
                copy_tools=tool_copy_flags,
            )
            if isinstance(body, list):
                return self._set_output(node, {'kind': 'compound', 'bodies': body})
            return self._set_output(node, {'kind': 'body', 'body': body})
        if op == 'make_union_rsolid':
            union_entries = []
            for ref in self._unique_boolean_input_refs(node['inputs']):
                value = self._referenced_output(ref)
                needs_copy = self._boolean_input_needs_copy(ref)
                union_entries.extend(
                    (body, needs_copy)
                    for body in self._bodies_from_value(value)
                )
            bodies = [body for body, _needs_copy in union_entries]
            body_copy_flags = [needs_copy for _body, needs_copy in union_entries]
            if not bodies:
                raise RuntimeError(f'Union SimpleCAD_{node_id} has no bodies')
            components, unresolved = self._union_components(bodies)
            if unresolved:
                self.logs.append(
                    f'Union {node_id}: testing all operands in native Combine '
                    f'after an inconclusive pairwise probe: {unresolved[0]}'
                )
                body = self._boolean_body(
                    bodies[0], bodies[1:], SWBODYADD,
                    f'SimpleCAD_{node_id}', require_native=True,
                    copy_base=body_copy_flags[0],
                    copy_tools=body_copy_flags[1:],
                )
            elif len(components) > 1:
                # Disconnected components cannot intersect. Combine
                # only within each connected group, then preserve the
                # exact union as a live body set across the groups.
                component_body_sets = []
                for component_index, component in enumerate(components):
                    component_bodies = [bodies[index] for index in component]
                    if len(component_bodies) == 1:
                        component_result = component_bodies[0]
                    else:
                        component_copy_flags = [
                            body_copy_flags[index] for index in component
                        ]
                        component_result = self._boolean_body(
                            component_bodies[0],
                            component_bodies[1:],
                            SWBODYADD,
                            f'SimpleCAD_{node_id}_component_'
                            f'{component_index + 1}',
                            clean=bool(params.get('clean', False)),
                            prefer_native=True,
                            copy_base=component_copy_flags[0],
                            copy_tools=component_copy_flags[1:],
                        )
                    component_body_sets.append(
                        list(component_result)
                        if isinstance(component_result, list)
                        else [component_result]
                    )
                body = [
                    candidate
                    for body_set in component_body_sets
                    for candidate in body_set
                ]
                self.logs.append(
                    f'union SimpleCAD_{node_id} preserved '
                    f'{len(body)} disconnected live components '
                    f'from {len(bodies)} input bodies'
                )
            else:
                body = self._boolean_body(
                    bodies[0],
                    bodies[1:],
                    SWBODYADD,
                    f'SimpleCAD_{node_id}',
                    clean=bool(params.get('clean', False)),
                    prefer_native=True,
                    copy_base=body_copy_flags[0],
                    copy_tools=body_copy_flags[1:],
                )
            if isinstance(body, list):
                if len(body) == 1:
                    return self._set_output(
                        node, {'kind': 'body', 'body': body[0]}
                    )
                return self._set_output(
                    node, {'kind': 'compound', 'bodies': body}
                )
            return self._set_output(node, {'kind': 'body', 'body': body})
        if op == 'make_intersect_rsolid':
            input_refs = self._unique_boolean_input_refs(node['inputs'])
            bodies = [
                self._body_from_value(self._referenced_output(ref))
                for ref in input_refs
            ]
            body_copy_flags = [
                self._boolean_input_needs_copy(ref) for ref in input_refs
            ]
            body = self._boolean_body(
                bodies[0],
                bodies[1:],
                SWBODYINTERSECT,
                f'SimpleCAD_{node_id}',
                prefer_native=True,
                copy_base=body_copy_flags[0],
                copy_tools=body_copy_flags[1:],
            )
            return self._set_output(node, {'kind': 'body', 'body': body})
        if op == 'make_select_redge':
            source_ref = dict(node['inputs'][0], output_slot=params.get('source_output_slot', 0))
            payload = {'kind': 'edge', 'params': params, 'input': inputs[0], 'source_ref': source_ref}
            self.selection_payloads[node_id] = payload
            if os.environ.get('SIMPLECAD_SW_TRACE_SELECTIONS') == '1' and inputs:
                try:
                    source = self._body_from_value(self._first_output(inputs[0]))
                    selector = params.get('geo_selector') or params
                    signatures = [
                        self._edge_signature(edge)
                        for edge in self._body_edges(source)
                    ]
                    ranked = sorted(
                        signatures,
                        key=lambda signature: _geom_score(signature, selector),
                    )
                    trace = {
                        'node_id': node_id,
                        'source_id': inputs[0],
                        'best_score': (
                            _geom_score(ranked[0], selector)
                            if ranked else None
                        ),
                        'type_mismatch': (
                            _geom_type_mismatch(ranked[0], selector)
                            if ranked else None
                        ),
                        'selector': _selector_geometry(selector),
                        'best': ranked[0] if ranked else None,
                    }
                    print(
                        'SIMPLECAD_SW_SELECTION=' + json.dumps(
                            trace, ensure_ascii=True, sort_keys=True
                        ),
                        flush=True,
                    )
                except Exception as exc:
                    print(
                        f'SIMPLECAD_SW_SELECTION_ERROR={node_id}:{exc}',
                        flush=True,
                    )
            return self._set_output(node, payload)
        if op == 'make_select_rface':
            source_ref = dict(node['inputs'][0], output_slot=params.get('source_output_slot', 0))
            payload = {'kind': 'face', 'params': params, 'input': inputs[0], 'source_ref': source_ref}
            self.selection_payloads[node_id] = payload
            return self._set_output(node, payload)
        if op == 'make_select_rwire':
            source_ref = dict(node['inputs'][0], output_slot=params.get('source_output_slot', 0))
            return self._set_output(node, self._select_native_wire(source_ref, params['geo_selector'], node_id))
        if op in {'make_select_rsolid', 'make_select_rvertex', 'make_select_rshell'}:
            source_ref = dict(node['inputs'][0], output_slot=params.get('source_output_slot', 0))
            return self._set_output(node, self._select_native_topology(op, source_ref, params['geo_selector'], node_id))
        if op == 'make_fillet_rsolid':
            body = self._feature_detail_edges(params, inputs, 'fillet', node_id)
            if isinstance(body, list):
                return self._set_output(
                    node, {'kind': 'compound', 'bodies': body}
                )
            return self._set_output(node, {'kind': 'body', 'body': body})
        if op == 'make_chamfer_rsolid':
            body = self._feature_detail_edges(params, inputs, 'chamfer', node_id)
            if isinstance(body, list):
                return self._set_output(
                    node, {'kind': 'compound', 'bodies': body}
                )
            return self._set_output(node, {'kind': 'body', 'body': body})
        if op == 'make_shell_rsolid':
            body = self._feature_shell(params, inputs, node_id)
            return self._set_output(node, {'kind': 'body', 'body': body})
        if op == 'make_scale_rsolid':
            source = self._body_from_value(self._referenced_output(node['inputs'][0]))
            if '_affine_factors' in params:
                body = self._affine_body(source, params['_affine_factors'], f'SimpleCAD_{node_id}')
            else:
                body = self._scale_body_feature(source, params, node_id)
            return self._set_output(node, {'kind': 'body', 'body': body})
        if op == 'make_transform_rsolid':
            source = self._body_from_value(self._referenced_output(node['inputs'][0]))
            body = self._affine_body(source, params['_affine_factors'], f'SimpleCAD_{node_id}')
            return self._set_output(node, {'kind': 'body', 'body': body})
        if op == 'make_translate_rshape':
            value = self._first_output(inputs[0])
            vector = _v3(params.get('vector') or (0.0, 0.0, 0.0))
            if isinstance(value, dict) and value.get('kind') in {'edge', 'wire', 'face'}:
                transformed = _transform_geometry_value(
                    value,
                    lambda point: _add(_v3(point), vector),
                    lambda direction: _v3(direction),
                )
                return self._set_output(node, transformed)
            if _norm(vector) <= 1.0e-12:
                return self._set_output(node, value)
            bodies = [
                self._transform_body_feature(
                    body,
                    _translation_matrix(vector),
                    f'SimpleCAD_{node_id}_{index + 1}',
                )
                for index, body in enumerate(self._bodies_from_value(value))
            ]
            if len(bodies) > 1:
                return self._set_output(
                    node, {'kind': 'compound', 'bodies': bodies}
                )
            return self._set_output(node, {'kind': 'body', 'body': bodies[0]})
        if op == 'make_rotate_rshape':
            value = self._first_output(inputs[0])
            axis = params.get('axis') or (0.0, 0.0, 1.0)
            angle = params.get('angle', 0.0)
            origin = params.get('origin') or (0.0, 0.0, 0.0)
            offset = value.get('pending_center') if isinstance(value, dict) else None
            if offset:
                origin = _sub(origin, offset)
                self.position_dimensions[node_id, 'origin'] = []
            if isinstance(value, dict) and value.get('kind') in {'edge', 'wire', 'face'}:
                transformed = _transform_geometry_value(
                    value,
                    lambda point: _rotate_point_payload(point, axis, angle, origin),
                    lambda direction: _rotate_direction_payload(direction, axis, angle),
                )
                return self._set_output(node, transformed)
            bodies = [
                self._rotate_body_feature(
                    body,
                    axis,
                    angle,
                    origin,
                    f'SimpleCAD_{node_id}_{index + 1}',
                )
                for index, body in enumerate(self._bodies_from_value(value))
            ]
            if offset:
                bodies = [self._position_body(bodies[0], inputs[0], offset)]
            if len(bodies) > 1:
                return self._set_output(
                    node, {'kind': 'compound', 'bodies': bodies}
                )
            return self._set_output(node, {'kind': 'body', 'body': bodies[0]})
        if op == 'make_mirror_rshape':
            value = self._first_output(inputs[0])
            plane_origin = params.get('plane_origin') or (0.0, 0.0, 0.0)
            plane_normal = params.get('plane_normal') or (0.0, 0.0, 1.0)
            if isinstance(value, dict) and value.get('kind') in {'edge', 'wire', 'face'}:
                transformed = _transform_geometry_value(
                    value,
                    lambda point: _mirror_point_payload(point, plane_origin, plane_normal),
                    lambda direction: _mirror_direction_payload(direction, plane_normal),
                )
                return self._set_output(node, transformed)
            body = self._mirror_body_feature(self._body_from_value(value), plane_origin, plane_normal, f'SimpleCAD_{node_id}')
            return self._set_output(node, {'kind': 'body', 'body': body})
        if op == 'make_material_rmaterial':
            return self._set_output(node, {'kind': 'material', 'params': params})
        if op in {'make_placement_rplacement', 'make_identity_placement_rplacement'}:
            return self._set_output(node, {'kind': 'placement', 'params': params})
        if op == 'make_part_rpart':
            value = {'kind': 'part', 'params': params, 'body_node': inputs[0], 'body': self._first_output(inputs[0])}
            self.product_values[node_id] = value
            return self._set_output(node, value)
        if op == 'make_assign_material_rpart':
            value = dict(self._first_output(inputs[0]))
            value['material'] = self._first_output(inputs[1])
            self.product_values[node_id] = value
            return self._set_output(node, value)
        if op == 'make_set_body_appearance_rpart':
            value = dict(self._referenced_output(node['inputs'][0]))
            state = {} if params.get('reset') else dict(value.get('appearance') or {})
            state.update({key: params[key] for key in ('color', 'opacity', 'name') if params.get(key) is not None})
            value['appearance'] = state
            self.product_values[node_id] = value
            return self._set_output(node, value)
        if op == 'make_assembly_rassembly':
            value = {'kind': 'assembly', 'params': params, 'components': []}
            self.product_values[node_id] = value
            return self._set_output(node, value)
        if op == 'make_add_component_rassembly':
            assembly = dict(self._first_output(inputs[0]))
            components = list(assembly.get('components') or [])
            components.append({
                'component_id': str(params.get('component_id') or ''),
                'item': self._first_output(inputs[1]),
                'placement': self._first_output(inputs[2]) if len(inputs) > 2 else {'kind': 'placement', 'params': {}},
                'params': params,
            })
            assembly['components'] = components
            self.product_values[node_id] = assembly
            return self._set_output(node, assembly)
        if op == 'make_place_component_rassembly':
            assembly = dict(self._first_output(inputs[0]))
            placement = self._first_output(inputs[1])
            component_id = str(params.get('component_id') or '')
            components = []
            for component in assembly.get('components') or []:
                component = dict(component)
                if str(component.get('component_id') or '') == component_id:
                    component['placement'] = placement
                components.append(component)
            assembly['components'] = components
            self.product_values[node_id] = assembly
            return self._set_output(node, assembly)
        if op == 'make_solve_assembly_constraints_rassembly':
            assembly = self._assembly_with_placements(
                self._first_output(inputs[0]),
                dict(params.get('component_placements') or {}),
            )
            self.product_values[node_id] = assembly
            return self._set_output(node, assembly)
        if op == 'evaluate_assembly_definition':
            placements = {}
            for record in params.get('component_placements') or []:
                component_id = str(record['instance_id'])
                if component_id in placements:
                    raise RuntimeError(f'Duplicate solved component: {component_id}')
                placements[component_id] = record['placement']
            assembly = self._assembly_with_placements(self._first_output(inputs[0]), placements)
            assembly['constraint_report'] = dict(params.get('constraint_report') or {})
            self.product_values[node_id] = assembly
            return self._set_output(node, assembly)
        if op == 'make_set_public_connector_rassembly':
            assembly = self._assembly_with_public_connector(self._first_output(inputs[0]), params)
            self.product_values[node_id] = assembly
            return self._set_output(node, assembly)
        if op == 'make_compound_from_assembly_rcompound':
            bodies = self._materialize_product_bodies(
                self._first_output(inputs[0]),
                f'SimpleCAD_{node_id}_component',
            )
            if not bodies:
                raise RuntimeError('assembly compound has no bodies')
            return self._set_output(node, {'kind': 'compound', 'bodies': bodies})
        if op.startswith('make_') and op.endswith('_rconnector'):
            return self._set_output(node, {'kind': 'connector', 'params': params})
        if op == 'make_add_connector_rpart':
            part = dict(self._first_output(inputs[0]))
            part['connectors'] = list(part.get('connectors') or []) + [self._first_output(inputs[1])]
            self.product_values[node_id] = part
            return self._set_output(node, part)
        if op in {
            'make_connector_ref_rconnectorref', 'make_scalar_limit_rscalarlimit',
            'make_ground_component_rassembly', 'make_unground_component_rassembly',
            'make_fixed_constraint_rassembly', 'make_revolute_constraint_rassembly',
            'make_prismatic_constraint_rassembly',
        }:
            value = self._first_output(inputs[0]) if inputs else {'kind': op, 'params': params}
            return self._set_output(node, value)
        raise SimpleCADUnsupportedOpError(f'Unsupported SimpleCAD op for SolidWorks translation: {op}')
