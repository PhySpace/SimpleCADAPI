"""Editable FreeCAD edge details with their native base and dimensions."""


_PART_DESIGN_EDGE_DETAILS = {
    'make_fillet_rsolid': ('Fillet', 'radius', 'Radius'),
    'make_chamfer_rsolid': ('Chamfer', 'distance', 'Size'),
}


def _is_part_design_edge_detail(obj):
    return (getattr(obj, 'TypeId', '') == 'PartDesign::Body'
            and getattr(getattr(obj, 'Tip', None), 'TypeId', '')
            in ('PartDesign::Fillet', 'PartDesign::Chamfer')
            and getattr(obj, 'BaseFeature', None) is not None)


def _make_part_design_edge_detail(name, base, kind, position_names, properties, expressions):
    body = doc.addObject('PartDesign::Body', name)
    try:
        body.BaseFeature = base
        support = body.Tip
        if support is None:
            raise RuntimeError('FreeCAD did not create a Part Design base feature')
        # FreeCAD's generated FeatureBase takes the source shape in local coordinates.
        # Follow the linked object's placement as its dimensions and position change.
        body.setExpression('Placement', f'{base.Name}.Placement')
        doc.recompute()
        detail = body.newObject(f'PartDesign::{kind}', f'{body.Name}_{kind}')
        detail.Base = (support, position_names)
        for property_name, value in properties.items():
            setattr(detail, property_name, value)
        for property_name, expression in expressions.items():
            detail.setExpression(property_name, expression)
        doc.recompute()
        if (body.Shape.isNull() or len(body.Shape.Solids) != 1 or not body.Shape.isValid()
                or 'Invalid' in detail.State or 'Error' in detail.State):
            raise RuntimeError(f'{detail.TypeId} failed: {detail.getStatusString()}')
        _set_visibility(support, False)
        return body
    except Exception:
        for child in reversed(body.Group):
            doc.removeObject(child.Name)
        doc.removeObject(body.Name)
        raise


def _chamfer_reference_flip(shape, indices, direction):
    direction = App.Vector(*direction)
    flips = set()
    for index in indices:
        faces = shape.ancestorsOfType(shape.Edges[index], Part.Face)
        if len(faces) != 2:
            raise ValueError('A directional chamfer requires two adjacent faces per edge')
        scores = []
        for face in faces:
            umin, umax, vmin, vmax = face.ParameterRange
            normal = face.normalAt((umin + umax) / 2., (vmin + vmax) / 2.)
            scores.append(normal.dot(direction))
        if math.isclose(*scores, rel_tol=1e-9, abs_tol=1e-9):
            raise ValueError('The chamfer reference direction does not distinguish the adjacent faces')
        flips.add(scores[1] > scores[0])
    if len(flips) != 1:
        raise ValueError('Selected edges require different directions, but a native chamfer has one FlipDirection')
    return flips.pop()


def _make_edge_detail(name, node_id, operation, base_id, params, bindings):
    kind, field, property_name = _PART_DESIGN_EDGE_DETAILS[operation]
    base = GRAPH_NODES[base_id]
    shape = _shape_from_graph_node(base_id)
    indices = _selected_indices_from_nodes(params.get('selected_edge_node_ids', []),
                                         params.get('selected_edge_indices', []),
                                         shape, 'edge')
    value = float(_resolve_param_value(params, bindings, field))
    second = float(_resolve_param_value(params, bindings, 'distance2')) if 'distance2' in params else value
    reference = _expr_ref_to_freecad_expr(_nested_expr_ref(bindings, field))
    angle_ref = _expr_ref_to_freecad_expr(_nested_expr_ref(bindings, 'angle'))
    second_ref = _expr_ref_to_freecad_expr(_nested_expr_ref(bindings, 'distance2'))
    angle = params.get('angle')
    if indices and (reference or angle_ref or second_ref):
        try:
            properties = {property_name: value}
            expressions = {property_name: reference} if reference else {}
            if kind == 'Chamfer' and (angle is not None or second != value or second_ref):
                properties['ChamferType'] = 'Two distances'
                properties['Size2'] = second
                direction = params.get('reference_direction')
                if direction is not None:
                    properties['FlipDirection'] = _chamfer_reference_flip(shape, indices, direction)
                if angle is not None:
                    angle_formula = angle_ref or repr(float(angle))
                    expressions['Size2'] = f'Size * tan(({angle_formula}) * 1 deg)'
                elif second_ref:
                    expressions['Size2'] = second_ref
            return _make_part_design_edge_detail(
                name, base, kind, [f'Edge{index + 1}' for index in indices], properties, expressions,
            )
        except Exception as error:
            GRAPH_LIMITATIONS[node_id] = {'op': operation, 'reason': str(error)}
    obj = doc.addObject(f'Part::{kind}', name)
    obj.Base = base
    obj.Edges = [(index + 1, value, second) for index in indices]
    return obj
