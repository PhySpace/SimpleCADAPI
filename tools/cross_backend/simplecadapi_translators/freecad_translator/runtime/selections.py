def _subshape_candidates_for_kind(shape, kind):
    kind = str(kind).lower()
    if kind == "solid":
        return list(getattr(shape, "Solids", []) or [shape])
    if kind == "face":
        return list(getattr(shape, "Faces", []) or [])
    if kind == "shell":
        return list(
            getattr(shape, "Shells", [])
            or ([shape] if getattr(shape, "ShapeType", "") == "Shell" else [])
        )
    if kind == "edge":
        return list(getattr(shape, "Edges", []) or [])
    if kind == "wire":
        return list(getattr(shape, "Wires", []) or [])
    if kind == "vertex":
        return list(getattr(shape, "Vertexes", []) or [])
    return []


def _point_tuple(point):
    return (float(point.x), float(point.y), float(point.z))


def _candidate_center(candidate):
    center = getattr(candidate, "CenterOfMass", None)
    if center is not None:
        return _point_tuple(center)
    bound_box = getattr(candidate, "BoundBox", None)
    if bound_box is not None:
        return (
            (float(bound_box.XMin) + float(bound_box.XMax)) / 2.0,
            (float(bound_box.YMin) + float(bound_box.YMax)) / 2.0,
            (float(bound_box.ZMin) + float(bound_box.ZMax)) / 2.0,
        )
    return None


def _tuple3(value):
    if isinstance(value, (list, tuple)) and len(value) == 3:
        return (float(value[0]), float(value[1]), float(value[2]))
    return None


def _dist3(a, b):
    if a is None or b is None:
        return 1e6
    return math.dist(a, b)


def _relative_scalar_delta(actual, expected, floor=1.0):
    try:
        actual_f = float(actual)
        expected_f = float(expected)
    except Exception:
        return 1e6
    return abs(actual_f - expected_f) / max(
        abs(actual_f), abs(expected_f), float(floor)
    )


def _unit_tuple(value):
    if value is None:
        return None
    length = math.sqrt(sum(float(v) * float(v) for v in value))
    if length <= 1e-12:
        return None
    return tuple(float(v) / length for v in value)


def _selector_bbox_diagonal(selector):
    bbox = selector.get("bbox") if isinstance(selector, dict) else None
    if not isinstance(bbox, dict):
        return 1.0
    expected_min = _tuple3(bbox.get("min"))
    expected_max = _tuple3(bbox.get("max"))
    if expected_min is None or expected_max is None:
        return 1.0
    return max(_dist3(expected_min, expected_max), 1.0)


def _candidate_face_normal(candidate):
    try:
        u_min, u_max, v_min, v_max = candidate.ParameterRange
        normal = candidate.normalAt(
            0.5 * (float(u_min) + float(u_max)), 0.5 * (float(v_min) + float(v_max))
        )
        return _unit_tuple(_point_tuple(normal))
    except Exception:
        try:
            normal = candidate.normalAt(0.0, 0.0)
            return _unit_tuple(_point_tuple(normal))
        except Exception:
            return None


def _edge_endpoints(candidate):
    vertices = list(getattr(candidate, "Vertexes", []) or [])
    if len(vertices) >= 2:
        return _point_tuple(vertices[0].Point), _point_tuple(vertices[-1].Point)
    try:
        return (
            _point_tuple(candidate.valueAt(float(candidate.FirstParameter))),
            _point_tuple(candidate.valueAt(float(candidate.LastParameter))),
        )
    except Exception:
        return None


def _freecad_geometry_signature(candidate, selector):
    kind = _gsm_kind(selector)
    carrier = getattr(candidate, 'Curve' if kind == 'edge' else 'Surface', None)
    geometry = type(carrier).__name__ if carrier is not None else None
    signature = {'kind': kind, 'geom_type': geometry, 'center': _candidate_center(candidate)}
    box = getattr(candidate, 'BoundBox', None)
    if box is not None:
        signature['bbox'] = {'min': (float(box.XMin), float(box.YMin), float(box.ZMin)), 'max': (float(box.XMax), float(box.YMax), float(box.ZMax))}
    for attr, key in (('Length', 'length'), ('Area', 'area'), ('Volume', 'volume')):
        value = getattr(candidate, attr, None)
        if value is not None:
            signature[key] = float(value)
    if kind == 'edge':
        endpoints = _edge_endpoints(candidate)
        if endpoints:
            signature['start'], signature['end'] = endpoints
    if kind == 'face':
        signature['normal'] = _candidate_face_normal(candidate)
        signature['inner_wire_count'] = max(0, len(list(getattr(candidate, 'Wires', []) or [])) - 1)
    if kind in ('face', 'wire'):
        signature['edge_count'] = len(list(getattr(candidate, 'Edges', []) or []))
    point = getattr(candidate, 'Point', None)
    if kind == 'vertex' and point is not None:
        signature['coordinates'] = _point_tuple(point)
    return signature


def _safe_freecad_geometry_signature(candidate, selector):
    """Return a GSM signature without letting an unknown OCC curve abort replay.

    FreeCAD can expose an edge whose Curve property raises ``undefined curve
    type`` after a boolean or imported BREP operation.  Such an edge has no
    usable geometric type for GSM and must be left out of the candidate set.
    Other candidates remain eligible for matching.
    """
    try:
        return _freecad_geometry_signature(candidate, selector)
    except (AttributeError, RuntimeError, TypeError, ValueError):
        return None


def _geo_selector_score(candidate, selector, candidate_index):
    return _gsm_score(_freecad_geometry_signature(candidate, selector), selector)


def _selector_candidates(source_shape, selector):
    candidates = []
    for index, candidate in enumerate(_subshape_candidates_for_kind(source_shape, _gsm_kind(selector))):
        signature = _safe_freecad_geometry_signature(candidate, selector)
        if signature is not None:
            candidates.append((index, signature))
    return candidates


def _selection_index_for_selector(source_shape, selector, context=None):
    return _gsm_select(_selector_candidates(source_shape, selector), selector, context)


def _resolve_gsm_indices(signatures, selector, context):
    try:
        return [_gsm_select(signatures, selector, context)]
    except GSMMatchError:
        fragmented = _gsm_split(signatures, selector, context)
        if fragmented is None:
            raise
        return fragmented


def _selection_indices_for_selector(source_shape, selector, context=None):
    return _resolve_gsm_indices(_selector_candidates(source_shape, selector), selector, context)


def _selection_indices_for_selectors(source_shape, selectors, context=None):
    if not selectors:
        return []
    signatures = _selector_candidates(source_shape, selectors[0])
    resolved, failed = {}, {}
    for index, selector in enumerate(selectors):
        try:
            resolved[index] = _resolve_gsm_indices(signatures, selector, f'{context} selector {index}')
        except GSMMatchError as error:
            failed[index] = error
    occupied = {candidate for group in resolved.values() for candidate in group}
    merged = _gsm_merge(signatures, selectors, set(failed), reserved=occupied, context=context)
    for indices, candidate_index in merged:
        for index in indices:
            resolved[index] = [signatures[candidate_index][0]]
    unresolved = set(failed) - resolved.keys()
    if unresolved:
        raise failed[min(unresolved)]
    return list(dict.fromkeys(candidate for index in range(len(selectors)) for candidate in resolved[index]))


def _register_geo_selection_node(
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
    allow_deferred=False,
):
    if not inputs:
        raise RuntimeError(f"Selection node {node_id!r} is missing its source input")
    selector = dict(params.get("geo_selector") or {})
    source_node_id = str(inputs[0])
    source_shape = _shape_from_graph_node(source_node_id)
    resolution_error = None
    try:
        indices = _selection_indices_for_selector(
            source_shape, selector, context=f"node {node_id}"
        )
    except RuntimeError as error:
        if not allow_deferred:
            raise
        indices = []
        resolution_error = str(error)
    candidates = _subshape_candidates_for_kind(source_shape, selector.get("kind"))
    selected_shapes = [candidates[index] for index in indices]
    selected_shape = (
        selected_shapes[0]
        if len(selected_shapes) == 1
        else Part.makeCompound(selected_shapes) if selected_shapes else Part.Shape()
    )
    payload = {
        "node_id": node_id,
        "op": op,
        "params": params,
        "inputs": list(inputs),
        "context": context or {},
        "tags": list(tags or []),
        "output_count": int(output_count),
        "selector": selector,
        "index": int(indices[0]) if indices else None,
        "indices": [int(index) for index in indices],
        "resolution_error": resolution_error,
        "kind": str(selector.get("kind", "")),
        "shape": selected_shape,
    }
    obj = doc.addObject("Part::Feature", f"{str(op)}_{str(node_id)}")
    obj.Shape = selected_shape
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
    GRAPH_SELECTIONS[node_id] = payload
    return registered


def _register_tag_metadata_node(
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
    if len(inputs) != 1:
        raise RuntimeError(
            f"Tag selection node {node_id!r} requires exactly one source input"
        )
    binding = params.get("tag_binding")
    if not isinstance(binding, dict):
        raise RuntimeError(
            f"Tag selection node {node_id!r} is missing its TagBinding payload"
        )
    source_node_id = str(inputs[0])
    source_obj = _node_object(source_node_id)
    if source_obj is None or not hasattr(source_obj, "addProperty"):
        raise RuntimeError(
            f"Tag selection node {node_id!r} has no traceable source object"
        )

    _ensure_string_property(source_obj, "SimpleCADTagBindings", "SimpleCAD Tags")
    _ensure_string_list_property(source_obj, "SimpleCADTagNodeIds", "SimpleCAD Tags")
    _ensure_string_list_property(source_obj, "SimpleCADAppliedTags", "SimpleCAD Tags")
    node_ids = [
        str(value)
        for value in list(getattr(source_obj, "SimpleCADTagNodeIds", []) or [])
    ]
    try:
        bindings = list(
            json.loads(getattr(source_obj, "SimpleCADTagBindings", "") or "[]")
        )
    except Exception:
        bindings = []
    if len(bindings) != len(node_ids):
        raise RuntimeError(
            f"Tag metadata on source object {source_obj.Name!r} has mismatched bindings and node ids"
        )
    if str(node_id) in node_ids:
        bindings[node_ids.index(str(node_id))] = dict(binding)
    else:
        node_ids.append(str(node_id))
        bindings.append(dict(binding))
    source_obj.SimpleCADTagBindings = json.dumps(
        bindings, ensure_ascii=True, sort_keys=True
    )
    source_obj.SimpleCADTagNodeIds = node_ids
    source_obj.SimpleCADAppliedTags = [
        str(value.get("tag")) for value in bindings if value.get("tag") is not None
    ]

    registered = _register_graph_alias(
        node_id=node_id,
        source_node_id=source_node_id,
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
    GRAPH_METADATA[node_id]["metadata_host_node_id"] = source_node_id
    GRAPH_METADATA[node_id]["tag_binding"] = dict(binding)
    return registered


def _selected_indices_from_nodes(
    node_ids, fallback_indices, base_shape=None, kind=None
):
    selectors = []
    legacy_indices = []
    for node_id in node_ids or []:
        payload = GRAPH_SELECTIONS.get(str(node_id)) or GRAPH_NODES.get(str(node_id))
        if isinstance(payload, dict) and base_shape is not None:
            selector = dict(
                payload.get("selector")
                or payload.get("params", {}).get("geo_selector")
                or {}
            )
            if kind is not None:
                selector["kind"] = str(kind)
            if selector:
                selectors.append(selector)
                continue
        if isinstance(payload, dict) and "index" in payload:
            legacy_indices.append(int(payload["index"]))
    if selectors and base_shape is not None:
        return _selection_indices_for_selectors(
            base_shape, selectors, context=f'{kind or "shape"} detail selector set'
        )
    if legacy_indices:
        return legacy_indices
    return [int(idx) for idx in (fallback_indices or [])]
