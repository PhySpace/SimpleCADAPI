"""Additional native curves and solid features shared by package and graph inputs."""
import math
import adsk.core
import adsk.fusion
from .expressions import literal


def frame(origin, normal, x_dir=None):
    z = adsk.core.Vector3D.create(*normal)
    z.normalize()
    x = adsk.core.Vector3D.create(*(x_dir or ([1,0,0] if abs(z.x)<0.9 else [0,1,0])))
    y = z.crossProduct(x)
    if not y.normalize():
        raise ValueError("Local X direction is parallel to plane normal")
    return dict(origin=origin,x_axis=x.asArray() if x_dir else y.crossProduct(z).asArray(),y_axis=y.asArray())


CURVES = {"make_circle_redge", "make_ellipse_redge", "make_angle_arc_redge", "make_three_point_arc_redge"}


def analytic_curve(builder, node):
    op, p = node["op"], node["params"]
    if op=="make_three_point_arc_redge":
        world = [p[k] for k in ("start","middle","end")]
        sketch = builder._curve_sketch(node,world)
        points = [sketch.modelToSketchSpace(adsk.core.Point3D.create(*(v/10 for v in point))) for point in world]
        edge = sketch.sketchCurves.sketchArcs.addByThreePoints(*points)
    else:
        origin = p["center"]
        spec = frame(origin,p.get("normal",[0,0,1]),p.get("major_direction"))
        sid = node["node_id"]
        refs = node.get("param_exprs",{}).get("center")
        sketch = builder.component.sketches.add(builder._create_plane(spec,refs))
        builder._set_sketch_frame(sketch,sid,spec)
        builder.plane_refs[sid] = origin,refs
        def pt(x,y):
            return builder._point_in_sketch(sketch,[x,y],sid)
        curves = sketch.sketchCurves
        if op=="make_ellipse_redge":
            a,b = p["major_radius"],p["minor_radius"]
            edge = curves.sketchEllipses.add(pt(0,0),pt(a,0),pt(0,b))
        elif op=="make_angle_arc_redge":
            a,b = p["start_angle"],p["end_angle"]
            def arc(t):
                return pt(p["radius"]*math.cos(t), p["radius"]*math.sin(t))
            edge = curves.sketchArcs.addByThreePoints(arc(a),arc((a+b)/2),arc(b))
        else:
            edge = curves.sketchCircles.addByCenterRadius(pt(0,0),p["radius"]/10)
        builder._locate_point(sketch,sid,edge.centerSketchPoint)
        if op=="make_ellipse_redge":
            dims=sketch.sketchDimensions
            builder._link_dimension_parameter(node,"major_radius",dims.addEllipseMajorRadiusDimension(edge,pt(a*1.2,b*.5)))
            builder._link_dimension_parameter(node,"minor_radius",dims.addEllipseMinorRadiusDimension(edge,pt(a*.5,b*1.2)))
        else:
            dim = sketch.sketchDimensions.addRadialDimension(edge,pt(p["radius"]*1.3,p["radius"]*.6))
            builder._link_dimension_parameter(node,"radius",dim)
    sketch.name = node["node_id"][-80:]
    return {"entity":edge,"curves":[edge],"sketch":sketch}


def _collection(items):
    items_out = adsk.core.ObjectCollection.create()
    for item in items:
        items_out.add(item)
    return items_out


def _shell(builder,node,body,faces):
    p = node["params"]
    shells = builder.component.features.shellFeatures
    shell = shells.createInput(_collection(faces or [body]),False)
    if p["thickness"]>0:
        shell.insideThickness = builder._parameter_input(node, "thickness",p["thickness"])
    else:
        formula = builder.expr.render(node.get("param_exprs",{}).get("thickness"),p["thickness"],magnitude=True)
        shell.outsideThickness = (adsk.core.ValueInput.createByString(formula) if formula else
                                  adsk.core.ValueInput.createByReal(-p["thickness"]/10))
    return shells.add(shell)


def _draft(builder,node,body,faces):
    p = node["params"]
    drafts = builder.component.features.draftFeatures
    plane = builder._create_plane(frame(p["plane_origin"], p["plane_normal"]))
    draft = drafts.createInput(faces, plane, False)
    normal = plane.geometry.normal.asArray()
    draft.isDirectionFlipped = sum(a * b for a, b in zip(normal, p["plane_normal"])) < 0
    draft.setSingleAngle(False,builder._angle_parameter_input(node,"angle",p["angle"]))
    return drafts.add(draft)


def _scale(builder,node,body,faces):
    p = node["params"]
    scales = builder.component.features.scaleFeatures
    point = builder._add_construction_point(p["center"]) if any(p["center"]) else builder.component.originConstructionPoint
    factors = p["factors"]
    refs = node.get("param_exprs", {}).get("factors") or [None]*3
    factors = [builder.expr.render(ref, x, "") or literal(x, "") for ref,x in zip(refs,factors)]
    values = [adsk.core.ValueInput.createByString(factor) for factor in factors]
    scale = scales.createInput(_collection([body]),point,values[0])
    if len(set(factors))>1:
        scale.setToNonUniform(*values)
    return scales.add(scale)


def _transform(builder, node, body, faces):
    matrix = node["params"]["matrix"]
    refs = node.get("param_exprs", {}).get("matrix") or [None]*4
    if list(matrix[3]) != [0,0,0,1]:
        raise NotImplementedError("Expected an affine transform")
    factors = [matrix[i][i] for i in range(3)]
    scale_refs = [row[i] if row else None for i,row in enumerate(refs[:3])]
    shift_refs = [row[3] if row else None for row in refs[:3]]
    offsets = [row[3] for row in matrix[:3]]
    feature = None
    if any(matrix[i][j] for i in range(3) for j in range(3) if i != j) or min(factors) <= 0:
        rotation = adsk.core.Matrix3D.create()
        for i in range(3):
            for j in range(3):
                rotation.setCell(i,j,matrix[i][j])
        if (not math.isclose(rotation.determinant, 1, abs_tol=1e-9)
                or any(not math.isclose(math.hypot(*row[:3]),1,abs_tol=1e-9) for row in matrix[:3])):
            return _shear_box(builder,node,body,faces)
        moves = builder.component.features.moveFeatures
        spec = moves.createInput2(_collection([body]))
        if not spec.defineAsFreeMove(rotation):
            raise RuntimeError("Fusion rejected the rigid transformation matrix")
        feature = moves.add(spec)
        body = feature.bodies.item(0)
    elif factors != [1,1,1] or any(scale_refs):
        spec = dict(params=dict(center=[0,0,0], factors=factors), param_exprs=dict(factors=scale_refs))
        feature = _scale(builder, spec, body, faces)
        body = feature.bodies.item(0)
    if any(offsets) or any(shift_refs):
        expressions = [[builder.expr.render(ref, x) or literal(x)] for ref,x in zip(shift_refs, offsets)]
        feature = builder._offset_bodies([body], expressions, node["node_id"])
    return feature


def _shear_box(builder,node,body,faces):
    matrix = node["params"]["matrix"]
    axis = [matrix[0][2],matrix[1][2]]
    if (matrix != [[1,0,axis[0],0],[0,1,axis[1],0],[0,0,1,0],[0,0,0,1]]
            or body.faces.count != 6 or body.edges.count != 12):
        raise NotImplementedError("Only a Z-directed shear of a rectangular box is supported")
    bounds = body.preciseBoundingBox
    a,b = bounds.minPoint,bounds.maxPoint
    if not math.isclose(body.volume,(b.x-a.x)*(b.y-a.y)*(b.z-a.z),rel_tol=1e-7):
        raise ValueError("Shear requires an axis-aligned box")
    sections = []
    for z in (a.z,b.z):
        plane = builder._axis_plane(2,z*10)
        sketch = builder.component.sketches.add(plane)
        def corner(point):
            xyz = adsk.core.Point3D.create(point.x+axis[0]*z,point.y+axis[1]*z,z)
            return sketch.modelToSketchSpace(xyz)
        rectangle = sketch.sketchCurves.sketchLines.addTwoPointRectangle(corner(a),corner(b))
        for i in range(2):
            line=rectangle.item(i)
            sketch.sketchDimensions.addDistanceDimension(line.startSketchPoint,line.endSketchPoint,
                adsk.fusion.DimensionOrientations.AlignedDimensionOrientation,corner(a))
        sections.append(dict(profile=sketch.profiles.item(0),sketch=sketch))
    return builder._emit_form_feature(dict(node,op="make_loft_rsolid"),sections)["feature"]


def _offset(builder, node, body, faces):
    p = node["params"]
    if p.get("removed_face_count"):
        if p.get("kind") != "INTERSECTION" or len(faces) != p["removed_face_count"]:
            raise NotImplementedError("Offset shell requires intersection joins and all opening faces")
        shells = builder.component.features.shellFeatures
        spec = shells.createInput(_collection(faces), False)
        expression = builder.expr.render(node.get("param_exprs",{}).get("amount"),p["amount"],magnitude=True)
        thickness = (adsk.core.ValueInput.createByString(expression) if expression
                     else adsk.core.ValueInput.createByReal(abs(p["amount"]) / 10))
        if p["amount"] > 0:
            spec.outsideThickness = thickness
        else:
            spec.insideThickness = thickness
        return shells.add(spec)
    distance = p["amount"]
    rounded = p.get("kind") == "ARC" and distance > 0
    if rounded and not (body.faces.count == 6 and body.edges.count == 12 and all(
            face.geometry.objectType.endswith("Plane") for face in body.faces)):
        raise NotImplementedError("Rounded outward offset requires a convex box")
    features = builder.component.features
    offsets = features.offsetFacesFeatures
    amount = builder._parameter_input(node, "amount", distance)
    moved = offsets.add(offsets.createInput(list(body.faces), amount))
    if not rounded:
        return moved
    fillets = features.filletFeatures
    fillet = fillets.createInput()
    radius = adsk.core.ValueInput.createByString(moved.distance.name)
    fillet.edgeSetInputs.addConstantRadiusEdgeSet(_collection(moved.bodies.item(0).edges), radius, False)
    return fillets.add(fillet)


def _inset(builder, node, body, faces):
    face, = faces
    if not face.geometry.objectType.endswith("Plane") or face.loops.count != 1:
        raise NotImplementedError("Inset requires a single planar outer loop")
    sketch = builder.component.sketches.add(face)
    curves = list(sketch.sketchCurves)
    if not curves:
        curves = list(sketch.project2(list(face.edges),True))
    constraints = sketch.geometricConstraints
    offset = adsk.core.ValueInput.createByReal(-node["params"]["distance"]/10)
    chain = list(sketch.findConnectedCurves(curves[0]))
    relation = constraints.addOffset2(constraints.createOffsetInput(chain,offset))
    if sketch.profiles.count != 2:
        raise ValueError("Inset must form one closed interior loop")
    loops = [p for p in sketch.profiles if p.profileLoops.count == 1]
    if not loops or loops[0].areaProperties().area >= face.area:
        relation.deleteMe()
        offset = builder._parameter_input(node,"distance",node["params"]["distance"])
        relation = constraints.addOffset2(constraints.createOffsetInput(chain,offset))
    if relation.dimension:
        param=relation.dimension.parameter
        formula=builder.expr.render(node.get("param_exprs",{}).get("distance"),node["params"]["distance"])
        if formula:
            param.expression=("-" if param.value<0 else "")+f"({formula})"
    splits = builder.component.features.splitFaceFeatures
    split = splits.createInput(_collection([face]),_collection(relation.childCurves),False)
    split.setClosestPointSplitType()
    return splits.add(split)


MODIFIERS = {"make_shell_rsolid": _shell, "make_draft_rsolid": _draft, "make_scale_rsolid": _scale,
             "make_transform_rsolid": _transform,
             "make_inset_face_rsolid": _inset, "make_offset_rsolid": _offset}


def modifier(builder,node,inputs):
    body = builder._resolve_bodies(node,inputs)[0]
    selections = [source for source in inputs if source.get("kind") == "face"]
    if builder.remaining[node["inputs"][0]]:
        body = builder.component.features.copyPasteBodies.add(_collection([body])).bodies.item(0)
        faces = [face for source in selections for face in
                 builder._select_geometry(body.faces, source["selector"], "face", node["node_id"])]
    else:
        faces = [face for source in selections for face in source["entities"]]
    feature = MODIFIERS[node["op"]](builder,node,body,faces)
    if feature is None:
        builder.bodies[node["node_id"]] = body
        return {"body":body, "mapping_note":"Identity transform"}
    feature.name = node["node_id"][-80:]
    result = feature.bodies.item(0)
    result.name = feature.name
    builder.bodies[node["node_id"]] = result
    return {"body":result, "feature":feature}


def edit_sketch(builder,node,inputs):
    p = node["params"]
    op = node["op"]
    sid = p["sketch_id"]
    sketch = builder._sketch_for(p)
    if op == "project_rsketch":
        source = [curve for obj in inputs for curve in obj.get("curves",obj.get("entities",[]))]
        projected = sketch.project2(source, True)
        if not projected:
            raise ValueError("No sketch projection")
        for curve in projected:
            curve.isConstruction=bool(p.get("construction",False))
    elif op in ("trim_rsketch","extend_rsketch"):
        curve=builder.entities[sid,p["entity"]]
        if op=="trim_rsketch":
            point=builder._point_in_sketch(sketch,p["at"],sid)
            curve.trim(point)
        else:
            endpoint=curve.endSketchPoint if p["end"]=="end" else curve.startSketchPoint
            curve.extend(endpoint.geometry)
    else:
        a,b = [builder.entities[sid,p[k]] for k in ("a","b")]
        def endpoints(line):
            return line.startSketchPoint,line.endSketchPoint
        pa,pb=min(((x,y) for x in endpoints(a) for y in endpoints(b)),
                  key=lambda pair:pair[0].geometry.distanceTo(pair[1].geometry))
        if op=="fillet_corner_rsketch":
            arc=sketch.sketchCurves.sketchArcs.addFillet(a,pa.geometry,b,pb.geometry,p["radius"]/10)
            if not arc:
                raise ValueError("Sketch fillet was rejected")
            if node.get("param_exprs",{}).get("radius"):
                point=arc.centerSketchPoint.geometry
                dim=sketch.sketchDimensions.addRadialDimension(
                    arc,adsk.core.Point3D.create(point.x+.2,point.y+.2,0))
                builder._link_dimension_parameter(node,"radius",dim)
        else:
            corner=pa.geometry
            others=[next(pt for pt in endpoints(line) if pt!=pt0) for line,pt0 in [(a,pa),(b,pb)]]
            lines=sketch.sketchCurves.sketchLines
            tips=[]
            for line,origin in zip((a,b),others):
                direction=corner.vectorTo(origin.geometry)
                direction.normalize()
                direction.scaleBy(p["distance"]/10)
                tip=corner.copy()
                tip.translateBy(direction)
                line.isConstruction=True
                trim=lines.addByTwoPoints(origin,tip)
                tips.append(trim.endSketchPoint)
                sketch.geometricConstraints.addCollinear(line,trim)
                dim=sketch.sketchDimensions.addDistanceDimension(pa,tips[-1],
                    adsk.fusion.DimensionOrientations.AlignedDimensionOrientation,tip)
                builder._link_dimension_parameter(node,"distance",dim)
            lines.addByTwoPoints(*tips)
    return {"sketch":sketch}
