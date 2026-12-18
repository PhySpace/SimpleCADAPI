"""Convert solved sketch profiles to explicit SolidWorks sketch-curve inputs."""


def _dimensioned_cone_profile(node_id, bottom, axis, radial, height, bottom_radius, top_radius):
    top = _add(bottom, _mul(axis, height))
    points = {'bottom': bottom, 'top': top}
    outline = ['bottom']
    for end, radius in (('bottom', bottom_radius), ('top', top_radius)):
        if radius > 0.:
            rim = f'{end}_rim'
            points[rim] = _add(points[end], _mul(radial, radius))
            outline.append(rim)
    outline.append('top')
    edges, entities = [], {}
    targets = {}
    for start, end in zip(outline, outline[1:] + outline[:1]):
        segment = f'{start}_to_{end}'
        entities[segment] = {'kind': 'line', 'start': start, 'end': end}
        edges.append({'type': 'line', 'start': points[start], 'end': points[end], 'sketch_entity_id': segment})
        targets[start, end] = segment
    constraints = [{'id': 'BaseOrigin', 'kind': 'fix', 'targets': [{'entity_id': 'bottom'}]}]
    dimensions = [('ConeHeight', height, 'vertical', targets['top', 'bottom'])]
    if bottom_radius > 0.:
        dimensions.append(('ConeBottomRadius', bottom_radius, 'horizontal', targets['bottom', 'bottom_rim']))
    if top_radius > 0.:
        dimensions.append(('ConeTopRadius', top_radius, 'horizontal', targets['top_rim', 'top']))
    for name, value, alignment, line in dimensions:
        refs = [{'entity_id': line}]
        constraints.extend([
            {'id': f'{name}Direction', 'kind': alignment, 'targets': refs},
            {'id': name, 'native_name': name, 'kind': 'length', 'value': value, 'targets': refs},
        ])
    normal = _unit(_cross(radial, axis))
    return {'kind': 'face', 'outer': {'kind': 'wire', 'edges': edges}, 'inners': [], 'normal': normal,
            'profile_frame': (bottom, radial, axis, normal, max(height, bottom_radius, top_radius)),
            'source_sketch_node': node_id, 'constraints': constraints,
            'source_sketch': {'origin': bottom, 'axes': (radial, axis), 'points': points,
                              'entities': entities, 'construction': []}}


def _dimensioned_sphere_profile(node_id, center, axis, radial, radius):
    lower, upper = _sub(center, _mul(axis, radius)), _add(center, _mul(axis, radius))
    outer = _add(center, _mul(radial, radius))
    edges = [
        {'type': 'three_point_arc', 'start': lower, 'middle': outer, 'end': upper, 'sketch_entity_id': 'rim'},
        {'type': 'line', 'start': upper, 'end': lower, 'sketch_entity_id': 'diameter'},
    ]
    constraints = [
        {'id': 'SphereCenter', 'kind': 'fix', 'targets': [{'entity_id': 'center'}]},
        {'id': 'SphereAxisDirection', 'kind': 'vertical', 'targets': [{'entity_id': 'diameter'}]},
        {'id': 'SphereAxisContainsCenter', 'kind': 'point_on',
         'targets': [{'entity_id': 'center'}, {'entity_id': 'diameter'}]},
        {'id': 'SphereRadius', 'native_name': 'SphereRadius', 'kind': 'radius', 'value': radius,
         'targets': [{'entity_id': 'rim'}]},
    ]
    normal = _unit(_cross(radial, axis))
    entities = {'rim': {'kind': 'arc', 'center': 'center', 'start': 'lower', 'end': 'upper'},
                'diameter': {'kind': 'line', 'start': 'upper', 'end': 'lower'}}
    return {'kind': 'face', 'outer': {'kind': 'wire', 'edges': edges}, 'inners': [], 'normal': normal,
            'profile_frame': (center, radial, axis, normal, radius),
            'source_sketch_node': node_id, 'constraints': constraints,
            'source_sketch': {'origin': center, 'axes': (radial, axis),
                              'points': {'center': center, 'lower': lower, 'upper': upper},
                              'entities': entities, 'construction': []}}


def _solved_sketch_profile(params, *, face):
    sketch = params['sketch']
    snapshot = params.get('solve_snapshot') or {}
    plane = sketch.get('plane', 'XY')
    if isinstance(plane, str):
        axes = {
            'XY': ((1, 0, 0), (0, 1, 0)),
            'XZ': ((1, 0, 0), (0, 0, 1)),
            'YZ': ((0, 1, 0), (0, 0, 1)),
        }
        x_axis, y_axis = axes[plane.upper()]
        origin = (0, 0, 0)
    else:
        origin = _v3(plane.get('origin'))
        x_axis, y_axis = _unit(plane['x_axis']), _unit(plane['y_axis'])
    normal = _unit(_cross(x_axis, y_axis))
    y_axis = _cross(normal, x_axis)
    entities = {entity['id']: entity for entity in sketch['entities']}
    points = snapshot.get('solved_points') or {}
    scalars = snapshot.get('solved_scalars') or {}

    def xy(identifier):
        if identifier in points:
            return tuple(points[identifier])
        entity = entities[identifier]
        return float(entity['x']), float(entity['y'])

    def world(point):
        x, y = point
        return _add(origin, _add(_mul(x_axis, x), _mul(y_axis, y)))

    def control_point(control):
        if isinstance(control, dict):
            return world(xy(control.get('point_id', control.get('point'))))
        return world(control)

    def edge(identifier):
        entity = entities[identifier]
        kind = entity['kind']
        output = {'kind': 'edge', 'type': kind, 'normal': normal, 'sketch_entity_id': identifier}
        if kind == 'line':
            output.update(start=world(xy(entity['start'])), end=world(xy(entity['end'])))
        elif kind == 'circle':
            output.update(center=world(xy(entity['center'])),
                          radius=float(scalars.get(f'circle:{identifier}:radius', entity['radius'])),
                          _kernel_x_axis=x_axis, _kernel_y_axis=y_axis)
        elif kind == 'arc':
            start, end, center = (xy(entity[key]) for key in ('start', 'end', 'center'))
            first = math.atan2(start[1] - center[1], start[0] - center[0])
            last = math.atan2(end[1] - center[1], end[0] - center[0])
            middle_angle = first + ((last - first) % math.tau) / 2
            radius = math.dist(start, center)
            middle = (center[0] + radius * math.cos(middle_angle),
                      center[1] + radius * math.sin(middle_angle))
            output.update(type='three_point_arc', start=world(start), middle=world(middle), end=world(end))
        elif kind == 'ellipse':
            output.update({key: world(xy(entity[key])) for key in ('center', 'major', 'minor')})
        elif kind == 'bspline':
            output.update(type='spline', editable_weights=True,
                          controls=[control_point(item) for item in entity['control_points']],
                          degree=int(entity['degree']), knots=entity.get('knots') or [],
                          multiplicities=entity.get('multiplicities') or [],
                          weights=entity.get('weights') or [], periodic=bool(entity.get('periodic')))
        else:
            raise RuntimeError(f'unsupported SolidWorks sketch profile entity {kind!r}')
        return output

    promotion = params.get('promotion_map') or {}
    loops = promotion.get('loops') or [{'edges': promotion.get('edges') or []}]
    if not loops[0]['edges']:
        raise RuntimeError('solved sketch promotion contains no profile edges')
    wires = [{'kind': 'wire', 'edges': [edge(item['entity_id']) for item in loop['edges']]}
             for loop in loops]
    if not face and len(wires) != 1:
        raise RuntimeError('expected one wire from sketch promotion')
    profile = ({'kind': 'face', 'outer': wires[0], 'inners': wires[1:], 'normal': normal}
               if face else wires[0])
    profile['constraints'] = list(sketch.get('constraints') or [])
    promoted = {item['entity_id'] for loop in loops for item in loop['edges']}
    referenced = {target['entity_id'] for constraint in profile['constraints']
                  for target in constraint['targets']}
    profile['source_sketch'] = {
        'origin': origin, 'axes': (x_axis, y_axis), 'entities': entities,
        'points': {identifier: world(xy(identifier)) for identifier, entity in entities.items()
                   if entity['kind'] == 'point'},
        'construction': [edge(identifier) for identifier, entity in entities.items()
                         if identifier not in promoted and entity['kind'] in {'line', 'circle', 'arc', 'ellipse', 'bspline'}
                         and (entity.get('construction') or identifier in referenced)],
    }
    return profile
