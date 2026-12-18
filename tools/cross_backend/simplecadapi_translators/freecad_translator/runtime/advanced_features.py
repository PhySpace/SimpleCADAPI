"""Additional solid construction and modification operations."""


def _linked_extrusion(name, profile, params, bindings):
    obj = doc.addObject('Part::Extrusion', name)
    obj.Base = profile
    obj.DirMode = 'Custom'
    obj.Dir = _vec(_resolve_vec3_param(params, bindings, 'direction'))
    obj.LengthFwd = float(_resolve_param_value(params, bindings, 'distance'))
    obj.Solid = True
    return obj


def _extrude_planar_union(name, merged, params, bindings):
    # OCC keeps the internal boundaries of coplanar faces. Distribute
    # extrusion over union so the final volume is one editable feature.
    first = _linked_extrusion(name + '_first', merged.Base, params, bindings)
    second = _linked_extrusion(name + '_second', merged.Tool, params, bindings)
    _bind_expression_from_param(first, 'LengthFwd', bindings, 'distance')
    second.setExpression('LengthFwd', f'{first.Name}.LengthFwd')
    obj = doc.addObject('Part::Fuse', name)
    obj.Base, obj.Tool = first, second
    obj.Refine = True
    return obj


def _press_pull_tool(name, base, params, bindings, hint):
    doc.recompute()
    axis = _vec(params['direction']).normalize()
    vector = axis * float(params['distance'])
    candidates = []
    for index, face in enumerate(base.Shape.Faces, start=1):
        if isinstance(face.Surface, Part.Plane) and abs(face.normalAt(0, 0).dot(axis)) > 1 - 1e-8:
            prism = face.extrude(vector)
            candidates.append((f'Face{index}', _freecad_geometry_signature(prism, hint)))
    selected = _gsm_select(candidates, hint, name)
    return _extrude_bound_face(name, base, selected, params, bindings)


def _extrude_selected_face(name, selection, params, bindings):
    base = GRAPH_NODES[selection['inputs'][0]]
    face = 'Face' + str(selection['index'] + 1)
    return _extrude_bound_face(name, base, face, params, bindings)


def _extrude_bound_face(name, base, selected, params, bindings):
    binder = doc.addObject('PartDesign::SubShapeBinder', name + '_support')
    binder.Support = [(base, [selected])]
    tool = _linked_extrusion(name, binder, params, bindings)
    _bind_expression_from_param(tool, 'LengthFwd', bindings, 'distance')
    return tool


def _advanced_solid(name, **record):
    doc.recompute()
    op = record['op']
    params = record['params']
    inputs = record['inputs']
    context = record['context']
    bindings = record['param_exprs']
    base = GRAPH_NODES[inputs[0]]
    if op in ('make_boolean_rsolidlist', 'make_cut_rsolid_list'):
        return _boolean_pieces(name, record)
    if op == 'make_extrude_until_rsolid':
        obj = _pad_to_target(name, inputs, params, context)
    elif op == 'make_sweep_multisection_rsolid':
        if params.get('binormal') is not None or params.get('binormal_is_wire'):
            raise ValueError('Part::Sweep cannot preserve an auxiliary binormal')
        count = int(params['profile_count'])
        obj = doc.addObject('Part::Sweep', name)
        obj.Sections = [GRAPH_NODES[item] for item in inputs[:count]]
        obj.Spine = _spine_object(inputs[count])
        obj.Frenet = bool(params.get('is_frenet'))
        obj.Solid = True
    elif op == 'make_transform_rsolid':
        frame = App.Placement(_surface_context_point((0, 0, 0), context),
                              _rotation_from_context_axes(context)).toMatrix()
        local = App.Matrix(*[v for row in params['matrix'] for v in row])
        matrix = frame * local * frame.inverse()
        if (base.TypeId == 'Part::Box' and base.Placement.Rotation.Angle == 0
                and (matrix.multVec(App.Vector(1, 0, 0)) - App.Vector(1, 0, 0)).Length < 1e-10
                and (matrix.multVec(App.Vector(0, 1, 0)) - App.Vector(0, 1, 0)).Length < 1e-10
                and matrix.multVec(App.Vector()).Length < 1e-10 and matrix.A33 > 0):
            bottom, = [i for i, f in enumerate(base.Shape.Faces, 1) if f.normalAt(0, 0).z < -.999999]
            binder = doc.addObject('PartDesign::SubShapeBinder', name + '_section')
            binder.Support = [(base, [f'Face{bottom}'])]
            direction = App.Vector(matrix.A13, matrix.A23, matrix.A33)
            obj = doc.addObject('Part::Extrusion', name)
            obj.Base = binder
            obj.DirMode = 'Custom'
            obj.Dir = direction
            obj.setExpression('LengthFwd', f'{base.Name}.Height * {direction.Length}')
            obj.Solid = True
            doc.recompute()
            if obj.Shape.isNull() or not obj.Shape.isValid():
                raise ValueError('Invalid oblique extrusion')
            return _register_graph_object(obj, **record)
        return _make_feature(name, base.Shape.transformGeometry(matrix), **record)
    elif op == 'make_offset_rsolid':
        openings = _selected_indices_from_nodes(inputs[1:], [], base.Shape, 'face')
        obj = doc.addObject('Part::Thickness' if openings else 'Part::Offset', name)
        if openings:
            obj.Faces = (base, [f'Face{i + 1}' for i in openings])
        else:
            obj.Source = base
        obj.Join = {'ARC': 'Arc', 'INTERSECTION': 'Intersection', 'TANGENT': 'Tangent'}[params['kind']]
        obj.Value = float(_resolve_param_value(params, bindings, 'amount'))
        _bind_expression_from_param(obj, 'Value', bindings, 'amount')
    elif op == 'make_inset_face_rsolid':
        index, = _selected_indices_from_nodes(inputs[1:], [], base.Shape, 'face')
        face = base.Shape.Faces[index]
        if (base.TypeId == 'Part::Box' and base.Placement.Rotation.Angle == 0
                and face.normalAt(0, 0).z > .999999 and params['distance'] > 0):
            core = doc.addObject('Part::Box', name + '_inset')
            core.addProperty('App::PropertyLength', 'Inset', 'Dimensions')
            core.Inset = float(params['distance'])
            for dim in ('Length', 'Width'):
                core.setExpression(dim, f'{base.Name}.{dim} - 2 * Inset')
            core.setExpression('Height', f'{base.Name}.Height / 2')
            for coord in ('x','y'):
                core.setExpression(f'Placement.Base.{coord}', f'{base.Name}.Placement.Base.{coord} + Inset')
            core.setExpression('Placement.Base.z', f'{base.Name}.Placement.Base.z + Height')
            obj = doc.addObject('Part::Fuse', name)
            obj.Base, obj.Tool, obj.Refine = base, core, False
            doc.recompute()
            if len(obj.Shape.Faces) != 7:
                raise ValueError('Inset did not partition the upper face')
            return _register_graph_object(obj, **record)
        inner = face.OuterWire.makeOffset2D(-float(params['distance']), 2)
        split, _ = base.Shape.generalFuse([inner])
        solid, = split.Solids
        if len(solid.Faces) <= len(base.Shape.Faces):
            raise ValueError('The inward offset did not split the selected face')
        return _make_feature(name, solid, **record)
    elif op == 'make_draft_rsolid':
        indices = _selected_indices_from_nodes(inputs[1:], [], base.Shape, 'face')
        origin = _surface_context_point(params['plane_origin'], context)
        normal = _surface_context_vector(params['plane_normal'], context).normalize()
        obj = _draft_faces(name, base, indices, origin, normal, params['angle'], bindings)
    doc.recompute()
    if obj.Shape.isNull() or not obj.Shape.Solids or not obj.Shape.isValid():
        raise RuntimeError(f'{op} did not produce a valid solid: {obj.getStatusString()}')
    return _register_graph_object(obj, **record)


def _draft_faces(name, base, indices, origin, normal, angle, bindings):
    body = doc.addObject('PartDesign::Body', name)
    body.BaseFeature = base
    support = body.Tip
    body.setExpression('Placement', f'{base.Name}.Placement')
    doc.recompute()
    neutral = body.newObject('PartDesign::Plane', f'{name}_neutral')
    neutral.Placement = body.Placement.inverse().multiply(
        App.Placement(origin, App.Rotation(App.Vector(0, 0, 1), normal)))
    doc.recompute()
    draft = body.newObject('PartDesign::Draft', f'{name}_draft')
    draft.Base = (support, [f'Face{i + 1}' for i in indices])
    draft.NeutralPlane = (neutral, [''])
    draft.Angle = abs(float(angle))
    draft.Reversed = angle < 0
    if angle > 0:
        _bind_expression_from_param(draft, 'Angle', bindings, 'angle')
    doc.recompute()
    if 'Invalid' in draft.State or 'Error' in draft.State:
        raise RuntimeError(draft.getStatusString())
    _set_visibility(neutral, False)
    _set_visibility(support, False)
    return body


def _pad_to_target(name, inputs, params, context):
    profile = GRAPH_NODES[inputs[0]]
    section = _face_shape_from_wire_shape(profile)
    mode = params['until'].upper()
    direction = _surface_context_vector(params['direction'], context).normalize()
    if mode in ('PREVIOUS', 'FIRST'):
        direction = -direction
    targets = [GRAPH_NODES[node] for node in inputs[1:]]
    bounds = section.BoundBox
    for target in targets:
        bounds.add(target.Shape.BoundBox)
    prism = section.extrude(direction * bounds.DiagonalLength)
    stops = []
    for target in targets:
        for i, face in enumerate(target.Shape.Faces, start=1):
            contact = face.common(prism)
            if contact.Area > 1e-10:
                distance = contact.distToShape(section)[0]
                if distance > 1e-7:
                    stops.append((distance, target, f'Face{i}'))
    if not stops:
        raise ValueError('No target face intersects the extrusion')
    choose = min if mode in ('NEXT', 'PREVIOUS') else max
    _, target, face_name = choose(stops, key=lambda entry: entry[0])
    stop = target.Shape.getElement(face_name)
    if not isinstance(stop.Surface, Part.Plane):
        raise ValueError('FreeCAD requires a planar extrusion stop')
    normal = stop.normalAt(0, 0)
    if abs(normal.dot(section.normalAt(0, 0))) < 1 - 1e-8 or abs(normal.dot(direction)) < 1e-8:
        raise ValueError('FreeCAD requires a stop parallel to the starting section')
    length = (stop.CenterOfMass - section.CenterOfMass).dot(normal) / normal.dot(direction)
    pad = doc.addObject('Part::Extrusion', name)
    pad.Base = profile
    pad.DirMode = 'Custom'
    pad.Dir = direction
    pad.LengthFwd = length
    pad.Solid = True
    return pad


def _boolean_pieces(name, record):
    params = record['params']
    refs = params['input_refs']
    shapes = [_node_object(node, ref.get('output_slot', 0)).Shape
              for node, ref in zip(record['inputs'], refs)]
    split = params.get('left_count', len(shapes) - params.get('tool_count', 0))
    left, right = shapes[:split], shapes[split:]
    operation = params.get('operation', 'cut')

    def union(group):
        return group[0].fuse(group[1:]) if len(group) > 1 else group[0]

    if operation == 'union':
        result = union(shapes)
    elif operation == 'intersect':
        result = union(left).common(union(right))
    else:
        result = union(left).cut(right)
    if params.get('clean'):
        result = result.removeSplitter()
    pieces = result.Solids
    if len(pieces) != record['output_count']:
        raise ValueError(f'{name} expected {record["output_count"]} bodies and produced {len(pieces)}')
    if len(shapes) == 2 and operation in ('cut', 'union', 'intersect'):
        native = {'cut': 'Part::Cut', 'union': 'Part::Fuse', 'intersect': 'Part::Common'}
        result = doc.addObject(native[operation], name)
        result.Base, result.Tool = [_node_object(node, ref.get('output_slot', 0))
                                    for node, ref in zip(record['inputs'], refs)]
        result.Refine = bool(params.get('clean'))
        doc.recompute()
        if len(pieces) == 1:
            return _register_graph_object(result, **record)
        objects = []
        for i, shape in enumerate(pieces):
            idx, = [j for j, s in enumerate(result.Shape.Solids, 1)
                    if (s.CenterOfMass - shape.CenterOfMass).Length < 1e-6
                    and math.isclose(s.Volume, shape.Volume, rel_tol=1e-7)]
            child = doc.addObject('PartDesign::SubShapeBinder', f'{name}_{i+1}')
            child.Support = [(result, [f'Solid{idx}'])]
            doc.recompute()
            objects.append(_register_graph_object(child, **record))
    else:
        objects = [_make_feature(f'{name}_{i+1}', shape, **record) for i, shape in enumerate(pieces)]
    GRAPH_NODES[record['node_id']] = objects[0]
    return objects[0]
