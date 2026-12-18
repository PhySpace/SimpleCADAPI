"""SolidWorks runtime fragment: DocumentMetadataMixin."""


class DocumentMetadataMixin:
    @staticmethod
    def _readable_name_token(value, fallback='operation'):
        """Make a source variable usable as a SolidWorks tree name."""
        token = ''.join(
            char if (str(char).isalnum() or char == '_') else '_'
            for char in str(value or '')
        ).strip('_')
        if not token:
            token = str(fallback)
        if token[0].isdigit():
            token = f'{fallback}_{token}'
        return token[:80]

    @classmethod
    def _source_tree_names(cls, nodes):
        """Return stable, readable names derived from SimpleCADAPI bindings.

        ``assignment_targets`` are the user's Python variable names.  A helper
        assignment such as ``_tool`` is attached to its sole named consumer,
        producing names such as ``cut_1_tool``.
        Names are presentation names only.  The node id remains the stable
        identity used by the translator and is persisted separately.
        """
        records = {}
        op_counts = {}
        for node in nodes or ():
            node_id = str(node.get('node_id') or '')
            op = str(node.get('op') or 'operation')
            source = node.get('source') or {}
            targets = [
                cls._readable_name_token(value)
                for value in (source.get('assignment_targets') or [])
                if str(value).strip()
                and not str(value).strip().startswith('_')
            ]
            private_targets = [
                str(value).strip().lstrip('_')
                for value in (source.get('assignment_targets') or [])
                if str(value).strip().startswith('_')
                and str(value).strip() not in {'_'}
            ]
            records[node_id] = {
                'op': op,
                'targets': targets,
                'private_targets': private_targets,
            }

        for node_id, record in records.items():
            if record['targets'] or not record['private_targets']:
                continue
            consumers = []
            for candidate in nodes or ():
                refs = candidate.get('inputs') or ()
                input_ids = {
                    str(ref.get('node_id')) if isinstance(ref, dict) else str(ref)
                    for ref in refs
                }
                if node_id in input_ids:
                    consumer_targets = records.get(
                        str(candidate.get('node_id') or ''), {}
                    ).get('targets') or []
                    consumers.extend(consumer_targets)
            consumers = list(dict.fromkeys(consumers))
            stem = consumers[0] if len(consumers) == 1 else ''
            helper = record['private_targets'][0]
            record['targets'] = [f'{stem}_{helper}' if stem else helper]

        names = {}
        used = set()
        for node in nodes or ():
            node_id = str(node.get('node_id') or '')
            record = records.get(node_id, {})
            targets = record.get('targets') or []
            if targets:
                base = targets[0]
            else:
                token = str(record.get('op') or 'operation')
                if token.startswith('make_'):
                    token = token[5:]
                for suffix in (
                    '_rsolid', '_rface', '_rwire', '_redge', '_rvertex',
                    '_rshape', '_rsketch', '_rassembly', '_rpart',
                    '_rcompound', '_rselection',
                ):
                    if token.endswith(suffix):
                        token = token[:-len(suffix)]
                        break
                op_counts[token] = op_counts.get(token, 0) + 1
                base = f'{cls._readable_name_token(token)}_{op_counts[token]}'
            base = cls._readable_name_token(base)
            candidate = base
            index = 2
            while candidate.lower() in used:
                candidate = f'{base}_{index}'
                index += 1
            used.add(candidate.lower())
            names[node_id] = candidate
        return names

    @staticmethod
    def _feature_node_match(name, node_ids):
        text = str(name or '')
        for node_id in sorted(node_ids, key=len, reverse=True):
            prefixes = (
                f'SimpleCAD_{node_id}',
                f'SimpleCADSketch_{node_id}',
                f'SimpleCADDirection_{node_id}',
                f'SimpleCADHelix_{node_id}',
            )
            for prefix in prefixes:
                if text == prefix or text.startswith(prefix + '_'):
                    return node_id, text[len(prefix):].lstrip('_')
        return None, ''

    def _apply_readable_feature_names(self):
        """Rename tree features and bodies after all internal lookups finish."""
        names = self._source_tree_names(self.nodes)
        if not names:
            return
        features = list(self._features())
        used = set()
        renamed = {}
        for feature in features:
            try:
                existing = str(_maybe_call(feature.Name) or '')
            except Exception:
                continue
            if not self._feature_node_match(existing, names)[0]:
                used.add(existing.lower())
        for feature in features:
            try:
                old = str(_maybe_call(feature.Name) or '')
            except Exception:
                continue
            node_id, suffix = self._feature_node_match(old, names)
            if not node_id:
                continue
            base = names[node_id]
            new = base if not suffix else f'{base}_{suffix}'
            candidate = new
            index = 2
            while candidate.lower() in used:
                candidate = f'{new}_{index}'
                index += 1
            try:
                feature.Name = candidate
                actual = str(_maybe_call(feature.Name) or old)
                renamed[old] = actual
                used.add(actual.lower())
            except Exception as exc:
                self.logs.append(f'could not rename SolidWorks feature {old!r}: {exc}')
        self._sync_equation_dimensions(renamed)
        self.display_names = names
        self.logs.append(
            'SIMPLECAD_SW_DISPLAY_NAMES=' + json.dumps(names, ensure_ascii=True, sort_keys=True)
        )

    def _sync_equation_dimensions(self, renamed):
        """SolidWorks updates equation text on rename, but external bindings need the new names."""
        def current(label):
            dimension, sep, feature = label.partition('@')
            return dimension + sep + renamed.get(feature, feature)

        for equation in self.source_equations.values():
            equation['dimensions'] = [current(label) for label in equation['dimensions']]
            equation['length_form_by_dimension'] = {
                current(label): form for label, form in equation['length_form_by_dimension'].items()
            }

    def _set_document_custom_property(self, manager, name, value):
        errors = []
        for call in (
            lambda: manager.Add3(str(name), 30, str(value), 2),
            lambda: manager.Set2(str(name), str(value)),
        ):
            try:
                call()
                return
            except Exception as exc:
                errors.append(str(exc))
        raise RuntimeError(
            f'could not write custom property {name!r}: {errors!r}'
        )

    def _document_custom_property_value(self, manager, name):
        try:
            return str(_maybe_call(manager.Get(str(name))) or '')
        except Exception as exc:
            raise RuntimeError(
                f'could not read custom property {name!r}: {exc}'
            ) from exc

    def _persist_chunked_json_property(
        self, manager, prefix, payload, schema
    ):
        raw = json.dumps(
            payload,
            ensure_ascii=True,
            separators=(',', ':'),
            sort_keys=True,
        ).encode('ascii')
        encoded = base64.b64encode(
            zlib.compress(raw, level=9)
        ).decode('ascii')
        chunk_size = 900
        chunks = [
            encoded[index:index + chunk_size]
            for index in range(0, len(encoded), chunk_size)
        ] or ['']
        metadata = json.dumps(
            {
                'schema': str(schema),
                'chunks': len(chunks),
                'sha256': hashlib.sha256(raw).hexdigest(),
            },
            ensure_ascii=True,
            separators=(',', ':'),
            sort_keys=True,
        )
        for index, chunk in enumerate(chunks):
            self._set_document_custom_property(
                manager, f'{prefix}.{index:04d}', chunk
            )
        self._set_document_custom_property(
            manager, f'{prefix}.Meta', metadata
        )

        persisted_meta = json.loads(
            self._document_custom_property_value(
                manager, f'{prefix}.Meta'
            )
        )
        persisted_encoded = ''.join(
            self._document_custom_property_value(
                manager, f'{prefix}.{index:04d}'
            )
            for index in range(int(persisted_meta.get('chunks', 0)))
        )
        persisted_raw = zlib.decompress(
            base64.b64decode(persisted_encoded.encode('ascii'))
        )
        if (
            persisted_meta.get('schema') != str(schema)
            or persisted_meta.get('sha256')
            != hashlib.sha256(persisted_raw).hexdigest()
            or persisted_raw != raw
        ):
            raise RuntimeError(
                f'custom property readback mismatch for {prefix!r}'
            )
        return len(chunks)

    def _persist_topology_maps(self, manager):
        chunk_size = 900
        for source_node_id in sorted(self.persisted_topology_maps):
            payload = self.persisted_topology_maps[source_node_id]
            raw = json.dumps(
                payload,
                ensure_ascii=True,
                separators=(',', ':'),
                sort_keys=True,
            ).encode('ascii')
            encoded = base64.b64encode(
                zlib.compress(raw, level=9)
            ).decode('ascii')
            chunks = [
                encoded[index:index + chunk_size]
                for index in range(0, len(encoded), chunk_size)
            ] or ['']
            prefix = f'SimpleCADTopo.{source_node_id}'
            try:
                for index, chunk in enumerate(chunks):
                    self._set_document_custom_property(
                        manager,
                        f'{prefix}.{index:04d}',
                        chunk,
                    )
                metadata = json.dumps(
                    {
                        'schema': 'simplecad-sw-topology-v1',
                        'method': 'gsm',
                        'chunks': len(chunks),
                        'sha256': hashlib.sha256(raw).hexdigest(),
                    },
                    ensure_ascii=True,
                    separators=(',', ':'),
                    sort_keys=True,
                )
                # Meta is written last so a partial chunk set is never valid.
                self._set_document_custom_property(
                    manager, f'{prefix}.Meta', metadata
                )
                self.logs.append(
                    f'persisted GSM topology properties for {source_node_id}: '
                    f'entries={len(payload.get("mappings") or {})} '
                    f'chunks={len(chunks)}'
                )
            except Exception as exc:
                self.logs.append(
                    f'could not persist GSM topology map for '
                    f'{source_node_id}: {exc}'
                )

    def _persist_document_metadata(self):
        try:
            manager = self.model.Extension.CustomPropertyManager('')
            if self.degraded_features:
                payload = json.dumps(
                    self.degraded_features,
                    ensure_ascii=True,
                    separators=(',', ':'),
                    sort_keys=True,
                )
                for call in (
                    lambda: manager.Add3(
                        'SimpleCADDegradedFeatures', 30, payload, 2
                    ),
                    lambda: manager.Set2(
                        'SimpleCADDegradedFeatures', payload
                    ),
                ):
                    try:
                        call()
                        break
                    except Exception:
                        pass
            self._persist_topology_maps(manager)
            native_ops = {
                'make_extrude_rsolid', 'make_revolve_rsolid',
                'make_cut_rsolid', 'make_union_rsolid',
                'make_intersect_rsolid', 'make_fillet_rsolid',
                'make_chamfer_rsolid', 'make_shell_rsolid',
                'make_translate_rshape', 'make_rotate_rshape',
                'make_mirror_rshape',
            }
            for node in self.nodes:
                op = str(node.get('op') or '')
                if op not in native_ops:
                    continue
                node_id = str(node.get('node_id') or '')
                body_names = []
                for output in self.outputs.get(node_id) or []:
                    if not isinstance(output, dict):
                        continue
                    if output.get('kind') == 'body':
                        output_names = [output.get('_body_name')]
                    elif output.get('kind') == 'compound':
                        output_names = output.get('_body_names') or []
                    else:
                        output_names = []
                    for body_name in output_names:
                        body_name = str(body_name or '')
                        if body_name and body_name not in body_names:
                            body_names.append(body_name)
                value = json.dumps(
                    {
                        'NodeId': node_id,
                        'Op': op,
                        'Params': node.get('params') or {},
                        'Inputs': self._input_ids(node),
                        'BodyNames': body_names,
                        'DisplayName': (getattr(self, 'display_names', {}) or {}).get(node_id, ''),
                        'SourceTargets': (node.get('source') or {}).get('assignment_targets') or [],
                        'FeatureNamePrefix': f'SimpleCAD_{node_id}_',
                        'DisplayFeatureNamePrefix': (
                            f"{getattr(self, 'display_names', {}).get(node_id)}_"
                            if (getattr(self, 'display_names', {}) or {}).get(node_id)
                            else ''
                        ),
                    },
                    ensure_ascii=True,
                    separators=(',', ':'),
                    sort_keys=True,
                )
                try:
                    manager.Add3(
                        f'SimpleCADNode.{node_id}', 30, value, 2
                    )
                except Exception as exc:
                    self.logs.append(
                        f'could not persist node metadata for {node_id}: {exc}'
                    )
        except Exception as exc:
            self.logs.append(f'could not persist degraded feature metadata: {exc}')

    def _persistent_reference_bytes(self, entity):
        def coerce(value):
            if value is None:
                return None
            if isinstance(value, bytes):
                return value
            if isinstance(value, bytearray):
                return bytes(value)
            if isinstance(value, memoryview):
                return value.tobytes()
            if hasattr(value, 'value'):
                nested = coerce(value.value)
                if nested:
                    return nested
            if isinstance(value, (list, tuple)):
                if value and all(
                    isinstance(item, int) and 0 <= item <= 255
                    for item in value
                ):
                    return bytes(value)
                for item in value:
                    nested = coerce(item)
                    if nested:
                        return nested
            return None

        extension = self.model.Extension
        for call in (
            lambda: extension.GetPersistReference3(entity),
            lambda: extension.GetPersistReference(entity),
        ):
            try:
                reference = coerce(call())
                if reference:
                    return reference
            except Exception:
                pass
        return None

    def _resolve_persistent_reference_bytes(self, reference):
        if not reference:
            return None
        try:
            value = win32com.client.VARIANT(
                pythoncom.VT_ARRAY | pythoncom.VT_UI1,
                tuple(bytes(reference)),
            )
            error = win32com.client.VARIANT(
                pythoncom.VT_BYREF | pythoncom.VT_I4, 0
            )
            entity = self.model.Extension.GetObjectByPersistReference3(
                value, error
            )
            if entity is not None and int(error.value) == 0:
                return entity
        except Exception:
            pass
        return None


__all__ = ["DocumentMetadataMixin"]
