def _local_line_from_edge(obj, origin, x_axis, y_axis):
    start_3d = _edge_start_point(obj)
    end_3d = _edge_end_point(obj)
    start = _local_point_on_frame(start_3d, origin, x_axis, y_axis)
    end = _local_point_on_frame(end_3d, origin, x_axis, y_axis)
    projected_len = float((end - start).Length)
    source_len = float((_vec(end_3d) - _vec(start_3d)).Length)
    if source_len > 1e-9 and projected_len <= 1e-9:
        raise RuntimeError(
            "Projected non-zero edge collapsed to zero length; sketch frame is not coplanar with the source wire"
        )
    return Part.LineSegment(
        start,
        end,
    )


def _local_arc_from_edge(obj, origin, x_axis, y_axis):
    return Part.Arc(
        _local_point_on_frame(_edge_start_point(obj), origin, x_axis, y_axis),
        _local_point_on_frame(_edge_mid_point(obj), origin, x_axis, y_axis),
        _local_point_on_frame(_edge_end_point(obj), origin, x_axis, y_axis),
    )


def _angle_arc_axes(normal, kernel_x_axis=None, kernel_y_axis=None):
    if kernel_x_axis is not None and kernel_y_axis is not None:
        return _normalized_vec(kernel_x_axis), _normalized_vec(kernel_y_axis)
    circle = Part.Circle(
        App.Vector(0.0, 0.0, 0.0),
        _normalized_vec(normal),
        1.0,
    )
    return _normalized_vec(circle.XAxis), _normalized_vec(circle.YAxis)


def _periodic_axis_x(axis, kernel_x_axis=None, kernel_y_axis=None):
    z_axis = _normalized_vec(axis)
    if kernel_x_axis is not None:
        x_axis = _normalized_vec(kernel_x_axis)
    elif kernel_y_axis is not None:
        x_axis = _normalized_vec(_normalized_vec(kernel_y_axis).cross(z_axis))
    else:
        x_axis = _normalized_vec(
            Part.Circle(App.Vector(0.0, 0.0, 0.0), z_axis, 1.0).XAxis
        )
    projected = x_axis - z_axis * float(x_axis.dot(z_axis))
    if float(getattr(projected, "Length", 0.0)) <= 1e-12:
        projected = Part.Circle(App.Vector(0.0, 0.0, 0.0), z_axis, 1.0).XAxis
    return _normalized_vec(projected)


def _periodic_axis_rotation(axis, kernel_x_axis=None, kernel_y_axis=None):
    z_axis = _normalized_vec(axis)
    x_axis = _periodic_axis_x(z_axis, kernel_x_axis, kernel_y_axis)
    y_axis = _normalized_vec(z_axis.cross(x_axis))
    x_axis = _normalized_vec(y_axis.cross(z_axis))
    return App.Rotation(x_axis, y_axis, z_axis, "ZXY")


def _kernel_ellipse_from_params(params, param_exprs):
    """Part.Ellipse from center/radii/normal/major_direction params."""
    normal = (
        _resolve_vec3_param(params, param_exprs, "normal")
        if "normal" in params
        else (0.0, 0.0, 1.0)
    )
    center = _vec(_resolve_vec3_param(params, param_exprs, "center"))
    major_radius = float(
        _resolve_param_value(params, param_exprs, "major_radius")
    )
    minor_radius = float(
        _resolve_param_value(params, param_exprs, "minor_radius")
    )
    normal_vec = _normalized_vec(normal)
    major_direction = params.get("major_direction")
    if major_direction is None:
        major_vec = _periodic_axis_x(normal_vec)
    else:
        major_vec = _normalized_vec(_vec(major_direction))
        major_vec = major_vec - normal_vec * float(major_vec.dot(normal_vec))
        if float(getattr(major_vec, "Length", 0.0)) <= 1e-12:
            major_vec = _periodic_axis_x(normal_vec)
        major_vec = _normalized_vec(major_vec)
    minor_vec = _normalized_vec(normal_vec.cross(major_vec))
    return Part.Ellipse(
        center + major_vec * major_radius,
        center + minor_vec * minor_radius,
        center,
    )


def _kernel_circle_from_params(params, param_exprs):
    normal = (
        _resolve_vec3_param(params, param_exprs, "normal")
        if "normal" in params
        else (0.0, 0.0, 1.0)
    )
    circle = Part.Circle(
        _vec(_resolve_vec3_param(params, param_exprs, "center")),
        _vec(normal),
        float(_resolve_param_value(params, param_exprs, "radius")),
    )
    dynamic_normal = _contains_expr_refs(
        param_exprs.get("normal") if isinstance(param_exprs, dict) else None
    )
    circle.XAxis = _periodic_axis_x(
        normal,
        None if dynamic_normal else params.get("_kernel_x_axis"),
        None if dynamic_normal else params.get("_kernel_y_axis"),
    )
    return circle


def _angle_arc_world_point(
    circle_center,
    radius,
    angle,
    normal,
    kernel_x_axis=None,
    kernel_y_axis=None,
):
    center = _vec(circle_center)
    local_x, local_y = _angle_arc_axes(normal, kernel_x_axis, kernel_y_axis)
    r = float(radius)
    theta = float(angle)
    return App.Vector(
        center.x + r * math.cos(theta) * local_x.x + r * math.sin(theta) * local_y.x,
        center.y + r * math.cos(theta) * local_x.y + r * math.sin(theta) * local_y.y,
        center.z + r * math.cos(theta) * local_x.z + r * math.sin(theta) * local_y.z,
    )


def _angle_arc_curve(
    circle_center,
    radius,
    start_angle,
    end_angle,
    normal,
    kernel_x_axis=None,
    kernel_y_axis=None,
):
    sa = float(start_angle)
    ea = float(end_angle)
    mid_angle = 0.5 * (sa + ea)
    start_world = _angle_arc_world_point(
        circle_center, radius, sa, normal, kernel_x_axis, kernel_y_axis
    )
    mid_world = _angle_arc_world_point(
        circle_center, radius, mid_angle, normal, kernel_x_axis, kernel_y_axis
    )
    end_world = _angle_arc_world_point(
        circle_center, radius, ea, normal, kernel_x_axis, kernel_y_axis
    )
    return Part.Arc(start_world, mid_world, end_world)


def _local_angle_arc(
    circle_center,
    radius,
    start_angle,
    end_angle,
    normal,
    origin,
    x_axis,
    y_axis,
    kernel_x_axis=None,
    kernel_y_axis=None,
):
    sa = float(start_angle)
    ea = float(end_angle)
    mid_angle = 0.5 * (sa + ea)
    start_local = _local_point_on_frame(
        _vec_tuple(
            _angle_arc_world_point(
                circle_center, radius, sa, normal, kernel_x_axis, kernel_y_axis
            )
        ),
        origin,
        x_axis,
        y_axis,
    )
    mid_local = _local_point_on_frame(
        _vec_tuple(
            _angle_arc_world_point(
                circle_center, radius, mid_angle, normal, kernel_x_axis, kernel_y_axis
            )
        ),
        origin,
        x_axis,
        y_axis,
    )
    end_local = _local_point_on_frame(
        _vec_tuple(
            _angle_arc_world_point(
                circle_center, radius, ea, normal, kernel_x_axis, kernel_y_axis
            )
        ),
        origin,
        x_axis,
        y_axis,
    )
    return Part.Arc(start_local, mid_local, end_local)


def _bspline_curve_from_params(params, transform_point=None, context=None):
    exact_params = params.get("_freecad_exact_bspline")
    source = exact_params or params

    def mapped_point(point):
        point3 = tuple(point) + (0.0,) if len(tuple(point)) == 2 else tuple(point)
        world = (
            _vec(point3)
            if exact_params is not None
            else _surface_context_point(point3, context)
        )
        return transform_point(world) if transform_point is not None else world

    poles = [mapped_point(point) for point in source.get("control_points") or []]
    if not poles and source.get("points"):
        poles = [mapped_point(point) for point in source.get("points") or []]
        if len(poles) < 2:
            raise RuntimeError("B-spline has fewer than two points")
        curve = Part.BSplineCurve()
        curve.interpolate(
            Points=poles,
            PeriodicFlag=bool(source.get("periodic", False)),
            Tolerance=float(source.get("tolerance", 1.0e-6)),
        )
        return curve
    if not poles:
        raise RuntimeError("B-spline has no control points")
    mults = tuple(int(value) for value in (source.get("multiplicities") or []))
    knots = tuple(float(value) for value in (source.get("knots") or []))
    degree = int(source.get("degree", 3))
    periodic = bool(source.get("periodic", False))
    weights = source.get("weights")
    curve = Part.BSplineCurve()
    if weights is None:
        curve.buildFromPolesMultsKnots(poles, mults, knots, periodic, degree)
    else:
        curve.buildFromPolesMultsKnots(
            poles,
            mults,
            knots,
            periodic,
            degree,
            tuple(float(value) for value in weights),
        )
    return curve


def _wire_shape_from_edge_objects(node_ids):
    shapes = []
    for node_id in node_ids:
        shape = _shape_from_graph_node(node_id)
        shapes.append(shape)
    return Part.Wire(shapes)


def _native_wire(name, wire):
    edges = wire.Edges
    if len(edges) == 1:
        edge = edges[0]
        curve = edge.Curve
        if isinstance(curve, Part.Line):
            obj = doc.addObject('Part::Line', name)
            start, end = edge.valueAt(edge.FirstParameter), edge.valueAt(edge.LastParameter)
            obj.X1, obj.Y1, obj.Z1 = tuple(start)
            obj.X2, obj.Y2, obj.Z2 = tuple(end)
            return obj
        if isinstance(curve, Part.Circle) or (edge.isClosed() and isinstance(curve, Part.Ellipse)):
            if isinstance(curve, Part.Circle):
                obj = doc.addObject('Part::Circle', name)
                obj.Radius = curve.Radius
                if not edge.isClosed():
                    obj.Angle1, obj.Angle2 = map(math.degrees, (edge.FirstParameter, edge.LastParameter))
            else:
                obj = doc.addObject('Part::Ellipse', name)
                obj.MajorRadius, obj.MinorRadius = curve.MajorRadius, curve.MinorRadius
            obj.Placement = App.Placement(curve.Center, _periodic_axis_rotation(curve.Axis, curve.XAxis))
            return obj
    if len(edges) > 64 or not all(isinstance(e.Curve, (Part.Line, Part.Circle, Part.BSplineCurve)) for e in edges):
        return None
    plane = wire.findPlane()
    if plane is None:
        return None
    # Preserve the original curve parameterization when projecting onto the sketch.
    origin = wire.CenterOfMass
    placement = App.Placement(origin, App.Rotation(App.Vector(0, 0, 1), plane.Axis))
    local = wire.copy()
    local.Placement = placement.inverse().multiply(wire.Placement)
    geometry = []
    for e in local.Edges:
        c = e.Curve
        if isinstance(c, Part.Line):
            geometry.append(Part.LineSegment(e.valueAt(e.FirstParameter), e.valueAt(e.LastParameter)))
        elif isinstance(c, Part.Circle):
            geometry.append(c if e.isClosed() else Part.ArcOfCircle(c, e.FirstParameter, e.LastParameter))
        else:
            if abs(c.FirstParameter-e.FirstParameter)>1e-8 or abs(c.LastParameter-e.LastParameter)>1e-8:
                return None
            geometry.append(c)
    obj = doc.addObject('Sketcher::SketchObject', name)
    obj.Placement = placement
    obj.addGeometry(geometry, False)
    if all(isinstance(g, Part.LineSegment) for g in geometry):
        count = len(geometry)
        for i,g in enumerate(geometry):
            j = (i+1) % count
            if (g.EndPoint-geometry[j].StartPoint).Length < 1.e-8:
                obj.addConstraint(Sketcher.Constraint('Coincident', i, 2, j, 1))
        if count == 4 and wire.isClosed() and all(
                abs((g.EndPoint-g.StartPoint)[1-i%2]) < 1.e-8 for i,g in enumerate(geometry)):
            for i in range(4):
                obj.addConstraint(Sketcher.Constraint('Vertical' if i%2 else 'Horizontal',i))
            obj.addConstraint(Sketcher.Constraint('Symmetric',0,1,2,1,-1,1))
            for i,label in enumerate(('Width','Height')):
                g = geometry[i]
                idx = obj.addConstraint(Sketcher.Constraint('Distance',i,(g.EndPoint-g.StartPoint).Length))
                obj.renameConstraint(idx,label)
    return obj


def _editable_wire(name, **record):
    wire = _wire_shape_from_edge_objects(record['inputs'])
    obj = _native_wire(name, wire)
    if obj is not None:
        doc.recompute()
        shape = obj.Shape
        if (not shape.isNull() and shape.isValid() and 'Invalid' not in obj.State
                and math.isclose(sum(e.Length for e in shape.Edges), sum(e.Length for e in wire.Edges), rel_tol=1.e-7)
                and (shape.CenterOfMass-wire.CenterOfMass).Length < 1.e-6):
            return _register_graph_object(obj, **record)
        doc.removeObject(obj.Name)
    return _make_feature(name, wire, **record)


def _editable_face(name, **record):
    sources = [GRAPH_NODES[k] for k in record['inputs']]
    shape = _face_shape_from_wire_shapes(sources[0], sources[1:], record['op'])
    if all(o.TypeId == 'Part::Circle' for o in sources):
        obj = doc.addObject('Part::Face',name)
        obj.Sources = sources
        obj.FaceMakerClass = 'Part::FaceMakerBullseye'
        doc.recompute()
        if len(obj.Shape.Faces)==1 and math.isclose(obj.Shape.Area,shape.Area,rel_tol=1.e-8):
            return _register_graph_object(obj, **record)
        doc.removeObject(obj.Name)
    return _make_feature(name,shape,**record)


def _shape_is_null(shape):
    try:
        return shape is None or shape.isNull()
    except Exception:
        return shape is None


def _spine_object(node_id):
    node_id = str(node_id)
    cached = GRAPH_SPINE_OBJECTS.get(node_id)
    if cached is not None:
        return cached
    obj = GRAPH_NODES[node_id]
    try:
        shape = getattr(obj, "Shape", None)
    except Exception:
        shape = None
    if not _shape_is_null(shape):
        return obj
    meta = GRAPH_METADATA.get(node_id, {})
    if str(meta.get("op", "")) == "make_wire_from_edges_rwire":
        edge_ids = list(meta.get("inputs") or [])
        if edge_ids:
            fallback = doc.addObject("Part::Feature", f"make_spine_wire_{node_id}")
            fallback.Shape = _wire_shape_from_edge_objects(edge_ids)
            _set_visibility(fallback, False)
            GRAPH_SPINE_OBJECTS[node_id] = fallback
            return fallback
    return obj


def _build_face_from_source(source_obj, name):
    face_obj = doc.addObject("Part::Face", name)
    face_obj.Sources = [source_obj]
    return face_obj


def _face_feature_from_wire(source, name, node_id):
    if getattr(source, 'TypeId', '') in {'Sketcher::SketchObject', 'Part::Circle', 'Part::Ellipse'}:
        doc.recompute()
        face = _build_face_from_source(source, name)
        doc.recompute()
        if not face.Shape.isNull() and len(face.Shape.Faces) == 1 and face.Shape.isValid():
            return face
        reason = face.getStatusString()
        doc.removeObject(face.Name)
        GRAPH_LIMITATIONS[node_id] = {'op': 'make_face_from_wire_rface', 'reason': reason}
    face = doc.addObject('Part::Feature', name)
    face.Shape = _face_shape_from_wire_shape(source)
    return face
