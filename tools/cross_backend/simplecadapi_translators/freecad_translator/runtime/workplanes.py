"""Build editable FreeCAD datum planes from recorded SimpleCAD frames."""


def _attach_sketch_workplane(sketch, inputs):
    # Each sketch edit takes the previous sketch as its first input.
    while inputs:
        source = inputs[0]
        op = GRAPH_METADATA[source]["op"]
        if op.endswith("_rworkplane"):
            sketch.AttachmentSupport = [(GRAPH_NODES[source], "")]
            sketch.MapMode = "ObjectXY"
            sketch.positionBySupport()
            return True
        if not op.endswith("_rsketch"):
            break
        inputs = GRAPH_METADATA[source]["inputs"]
    return False


def _workplane_ref(name, source, kind):
    selected = GRAPH_SELECTIONS.get(source)
    if selected and len(selected["indices"]) == 1:
        owner = GRAPH_NODES[selected["inputs"][0]]
        if hasattr(owner, "Shape"):
            return owner, f"{kind}{selected['index'] + 1}"
    obj = GRAPH_NODES[source]
    if not hasattr(obj, "Shape"):
        obj = doc.addObject("Part::Feature", name)
        obj.Shape = _shape_from_graph_node(source)
        obj.Visibility = False
    return obj, kind + "1"


def _workplane_point(name, point, inputs):
    if isinstance(point, dict):
        return _workplane_ref(name, inputs[point["input"]], "Vertex")
    vertex = doc.addObject("Part::Vertex", name)
    vertex.X, vertex.Y, vertex.Z = point
    vertex.Visibility = False
    return vertex, "Vertex1"


def _attach_plane(plane, mode, refs, frame):
    plane.AttachmentSupport = refs
    plane.MapMode = mode
    plane.positionBySupport()
    # Correct the attacher's choice of origin and in-plane axes once. Later
    # edits move the support and carry this local transform with it.
    plane.AttachmentOffset = plane.Placement.inverse().multiply(frame)
    plane.positionBySupport()


def _make_workplane(name, op, params, inputs, expressions):
    frame = _placement_from_frame(*_sketch_plane_frame(params["frame"]))
    plane = doc.addObject("PartDesign::Plane", name)
    plane.Visibility = False
    if op == "make_workplane_rworkplane":
        plane.Placement = frame
        for index, key in enumerate("xyz"):
            _bind_expression_from_param(plane, "Placement.Base." + key, expressions, "origin", index)
    elif op == "make_workplane_from_points_rworkplane":
        refs = [_workplane_point(name + "_" + key, params[key], inputs) for key in ("a", "b", "c")]
        doc.recompute()
        _attach_plane(plane, "ThreePointsPlane", refs, frame)
    elif op == "make_workplane_from_face_rworkplane":
        support = _workplane_ref(name + "_Base", inputs[0], "Face")
        _attach_plane(plane, "FlatFace", [support], frame)
    elif op == "make_workplane_midplane_rworkplane":
        a, b = [_workplane_ref(name + "_Support", source, "Face") for source in inputs]
        _attach_plane(plane, "FlatFace", [a], frame)
        # The signed half-gap is measured in the local support direction.
        axis = plane.Placement.multiply(plane.AttachmentOffset.inverse()).Rotation.multVec(App.Vector(0, 0, 1))
        plane.addProperty("App::PropertyLink", "MidplaneBase", "Workplane")
        plane.addProperty("App::PropertyLink", "MidplaneReference", "Workplane")
        plane.MidplaneBase = a[0]
        plane.MidplaneReference = b[0]
        delta = f"(MidplaneReference.Shape.{b[1]}.CenterOfGravity - MidplaneBase.Shape.{a[1]}.CenterOfGravity)"
        plane.setExpression("AttachmentOffset.Base.z", f"{delta} * vector({axis.x}; {axis.y}; {axis.z}) / 2 * 1 mm")
    elif op == "make_workplane_from_axis_rworkplane":
        axis = _workplane_ref(name + "_Axis", inputs[0], "Edge")
        doc.recompute()
        _attach_plane(plane, "NormalToEdge", [axis], frame)
    elif op == "make_workplane_normal_to_curve_rworkplane":
        curve = _workplane_ref(name + "_Path", inputs[0], "Edge")
        doc.recompute()
        plane.MapPathParameter = float(params["at"])
        _attach_plane(plane, "NormalToEdge", [curve], frame)
    elif op == "make_workplane_offset_rworkplane":
        if inputs:
            base = GRAPH_NODES[inputs[0]]
        else:
            base = doc.addObject("PartDesign::Plane", name + "_Base")
            base.Placement = _placement_from_frame(*_sketch_plane_frame(params["base"]))
            base.Visibility = False
        _attach_plane(plane, "ObjectXY", [(base, "")], frame)
    return plane
