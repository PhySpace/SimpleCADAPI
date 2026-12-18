"""Build native planar patches, lofted sheets and stitched Fusion shells."""
from copy import deepcopy
import math
import adsk.core
import adsk.fusion


NET_OPS = {"make_bezier_surface_rface","fit_point_grid_rface","move_surface_poles_rface",
           "set_surface_poles_rface","set_surface_weights_rface","insert_surface_knot_rface",
           "elevate_surface_degree_rface","rebuild_surface_rface"}


def _boundaries(grid):
    return [grid[0],[row[-1] for row in grid],grid[-1][::-1],[row[0] for row in grid[::-1]]]


def extrude_sheet(builder, node, sheet, direction):
    """Close an oblique prism with the translated cap and one ruled side per edge."""
    distance = node["params"]["distance"]
    vector = [distance * v for v in direction]
    move = dict(node, op="make_translate_rshape", params=dict(vector=vector), param_exprs={})
    end = builder._emit_transform(move, [dict(sheet=sheet)])
    inputs = [dict(sheet=sheet), end]
    inputs.extend(ruled_sides(builder, node, sheet.edges, end["sheet"].edges, vector))
    result = stitch_profiles(builder, dict(node, params=dict(tolerance=1e-5)), inputs)
    body = result["shell"]
    if body.lumps.count != 1:
        raise ValueError("Extruded surface did not enclose one solid")
    builder.bodies[node["node_id"]] = [body]
    return dict(body=body, feature=result["feature"], mapping_note="Translated caps and ruled side faces")


def ruled_sides(builder, node, original, translated, vector):
    remaining = list(translated)
    for i, edge in enumerate(original):
        a, b = [tuple(x + dx/10 for x, dx in zip(v.geometry.asArray(), vector))
                for v in (edge.startVertex, edge.endVertex)]
        def matches(candidate):
            c, d = candidate.startVertex.geometry.asArray(), candidate.endVertex.geometry.asArray()
            return (min(math.dist(a,c)+math.dist(b,d), math.dist(a,d)+math.dist(b,c)) < 1e-6
                    and abs(candidate.length-edge.length) < 1e-6)
        target, = [e for e in remaining if matches(e)]
        remaining.remove(target)
        side = dict(node_id=f"{node['node_id']} side {i+1}", op="make_ruled_surface_rface", params={})
        yield section_patch(builder, side, [dict(entity=edge), dict(entity=target)])
    if remaining:
        raise ValueError("Translated boundary has unmatched edges")


def stitch_profiles(builder, node, inputs):
    """Keep planar patches and curved sheets linked to their source sketches."""
    features = builder.component.features
    operation = adsk.fusion.FeatureOperations.NewBodyFeatureOperation
    sheets = adsk.core.ObjectCollection.create()
    for face in inputs:
        if face.get("kind") == "face":
            selected, = face["entities"]
            if not selected.body.isSolid and selected.body.faces.count == 1:
                sheets.add(selected.body)
                continue
            source = adsk.core.ObjectCollection.create()
            source.add(selected)
            offsets = features.offsetFeatures
            spec = offsets.createInput(source, adsk.core.ValueInput.createByReal(0), operation, False)
            copy = offsets.add(spec)
            surfaces = [body for body in copy.bodies if not body.isSolid]
            if len(surfaces) != 1:
                raise ValueError(f"Offset returned {len(surfaces)} sheets for one selected face")
            sheets.add(surfaces[0])
            continue
        if "sheet" in face:
            if face["sheet"].isSolid:
                raise ValueError("Surface loft unexpectedly created a solid")
            sheets.add(face["sheet"])
            continue
        profile = face.get("profile")
        if not profile or profile.profileLoops.count != 1:
            raise NotImplementedError("Stitching requires single-loop planar patches")
        patch = features.patchFeatures.add(features.patchFeatures.createInput(profile, operation))
        sheets.add(patch.bodies.item(0))
    tolerance = builder._parameter_input(node, "tolerance", node["params"]["tolerance"])
    stitch = features.stitchFeatures.add(features.stitchFeatures.createInput(sheets, tolerance, operation))
    if stitch.bodies.count != 1:
        raise ValueError("Sewn profiles produced disjoint Fusion shells")
    body = stitch.bodies.item(0)
    if not body.isSolid:
        gaps = [round(e.length * 10, 6) for e in body.edges if e.faces.count < 2]
        raise ValueError(f"Open shell after stitching {len(inputs)} faces. Free edge lengths (mm): {gaps[:24]}")
    return {"shell": stitch.bodies.item(0), "feature": stitch}


def capped_cylinder(builder, node, inputs):
    """A full cylindrical surface plus two matching planar disks is a circular extrusion."""
    side, = [v["cylinder"] for v in inputs if "cylinder" in v]
    disks = [v["profile"] for v in inputs if "profile" in v]
    start, end = side["v_range"]
    u0, u1 = side["u_range"]
    if len(disks) != 2 or not math.isclose(abs(u1 - u0), math.tau) or start >= end:
        raise NotImplementedError("Only complete cylinders with two planar end caps can be extruded")
    axis = side["axis"]
    axis = [v / math.hypot(*axis) for v in axis]
    def center(t):
        return [x + t*d for x,d in zip(side["origin"],axis)]
    def matches(profile,t):
        loop = profile.profileLoops.item(0)
        if profile.profileLoops.count != 1 or loop.profileCurves.count != 1:
            return False
        circle = loop.profileCurves.item(0).sketchEntity.worldGeometry
        return (circle.objectType.endswith("Circle3D")
                and abs(circle.radius*10-side["radius"]) < 1e-6
                and math.dist([10*x for x in circle.center.asArray()],center(t)) < 1e-6
                and abs(sum(x*y for x,y in zip(axis,circle.normal.asArray()))) > 1-1e-8)
    if not matches(disks[0],start):
        disks.reverse()
    if not matches(disks[0],start) or not matches(disks[1],end):
        raise ValueError("End caps do not match the cylinder")
    cylinder=next(v["source"] for v in inputs if "cylinder" in v)
    if cylinder.get("param_exprs",{}).get("radius"):
        sketches=[disk.parentSketch for disk in disks]
        for disk in disks:
            circle=disk.profileLoops.item(0).profileCurves.item(0).sketchEntity
            dims=disk.parentSketch.sketchDimensions
            dim=next((d for d in dims if d.objectType.endswith("SketchRadialDimension") and d.isDriving),None)
            if dim is None:
                dim=dims.addRadialDimension(circle,adsk.core.Point3D.create(circle.radius,.2,0))
            builder._link_dimension_parameter(cylinder,"radius",dim)
        disks=[sketch.profiles.item(0) for sketch in sketches]
    params = dict(direction=axis,distance=end-start)
    result = builder._emit_extrude(dict(node,op="make_extrude_rsolid",params=params),[dict(profile=disks[0],sketch=disks[0].parentSketch)])
    return dict(result, mapping_note="Circular extrusion of verified cylindrical shell and end caps")


def _linear(pts):
    a,b = pts[0],pts[-1]
    return all(abs(math.dist(a,p)+math.dist(p,b)-math.dist(a,b))<1e-7 for p in pts)


def planar_net(builder,node,inputs):
    p,op=node["params"],node["op"]
    data=inputs[0] if inputs else {}
    net=deepcopy(p.get("control_points") or p.get("points") or p.get("poles") or data.get("net"))
    if not net:
        raise ValueError("A tensor product grid is required")
    for i,j,point in p.get("moves",[]):
        net[i][j]=point
    weights=p.get("weights") or data.get("net_weights") or [[1.]*len(row) for row in net]
    if op in {"rebuild_surface_rface","fit_point_grid_rface"} and not all(_linear(boundary) for boundary in _boundaries(net)):
        raise NotImplementedError("Curved interpolation boundaries require a native spline fit")
    sketch = builder._curve_sketch(node,[p for row in net for p in row])
    def local(pt):
        return sketch.modelToSketchSpace(adsk.core.Point3D.create(*(v/10 for v in pt)))
    if any(abs(local(pt).z)>1e-8 for row in net for pt in row):
        raise NotImplementedError("Only planar control nets map to an editable sketch boundary")
    for pts,w in zip(_boundaries(net),_boundaries(weights)):
        if _linear(pts):
            sketch.sketchCurves.sketchLines.addByTwoPoints(local(pts[0]),local(pts[-1]))
        else:
            degree=len(pts)-1
            knots=[0.]*(degree+1)+[1.]*(degree+1)
            geom=adsk.core.NurbsCurve3D.createRational([local(pt) for pt in pts],degree,knots,w,False)
            sketch.sketchCurves.sketchFixedSplines.addByNurbsCurve(geom)
    if sketch.profiles.count!=1:
        raise ValueError("Planar boundary did not form a single closed loop")
    return dict(profile=sketch.profiles.item(0),sketch=sketch,net=net,net_weights=weights,
                mapping_note="Planar boundary only; no independently editable interior control net")


def section_patch(builder, node, inputs):
    curves = []
    for value in inputs:
        if value.get("kind") == "edge":
            edge, = value["entities"]
            curves.append(edge)
        else:
            curves.append(value["entity"])
    if node["op"] == "make_ruled_surface_rface" or not all(c.objectType.endswith("SketchLine") for c in curves):
        count = node["params"].get("profile_count", 2)
        if count == 2 and len(curves) == 4:
            # Tangent side rails are invalid for a Fusion loft. A four-sided
            # patch has the same boundary but a different interior interpolation.
            chain = adsk.core.ObjectCollection.create()
            for index in (0, 3, 1, 2):
                chain.add(curves[index])
            path = adsk.fusion.Path.create(chain, adsk.fusion.ChainedCurveOptions.noChainedCurves)
            if path is None or path.count != 4 or not path.isClosed:
                raise ValueError("Surface boundary must contain all four connected curves")
            patches = builder.component.features.patchFeatures
            spec = patches.createInput(path, adsk.fusion.FeatureOperations.NewBodyFeatureOperation)
            patch = patches.add(spec)
            patch.name = node["node_id"][-80:]
            return dict(sheet=patch.bodies.item(0), feature=patch,
                        mapping_note="Four-curve surface patch. Interior interpolation is Fusion-specific.")
        lofts = builder.component.features.loftFeatures
        spec = lofts.createInput(adsk.fusion.FeatureOperations.NewBodyFeatureOperation)
        spec.isSolid = False
        for curve in curves[:count]:
            section = adsk.fusion.Path.create(curve, adsk.fusion.ChainedCurveOptions.noChainedCurves)
            spec.loftSections.add(section)
        for guide in curves[count:]:
            if not spec.centerLineOrRails.addRail(guide):
                raise ValueError("Fusion rejected a surface guide curve")
        loft = lofts.add(spec)
        loft.name = node["node_id"][-80:]
        if loft.bodies.count != 1:
            raise ValueError(f"Missing surface loft: {loft.errorOrWarningMessage}")
        return dict(sheet=loft.bodies.item(0), feature=loft,
                    mapping_note="Native surface loft with the recorded sections and guide curves")
    def ends(line):
        return [[v*10 for v in pt.worldGeometry.asArray()] for pt in (line.startSketchPoint,line.endSketchPoint)]
    a,b=ends(curves[0]),ends(curves[1])
    if math.dist(a[0],b[0])+math.dist(a[1],b[1]) > math.dist(a[0],b[1])+math.dist(a[1],b[0]):
        b.reverse()
    if len(curves)>2:
        corners=[*a,*b]
        if any(min(math.dist(pt,c) for c in corners)>1e-6 for curve in curves[2:] for pt in ends(curve)):
            raise NotImplementedError("Guide curves do not terminate at patch corners")
    return planar_net(builder,dict(node,params={"control_points":[a,b]}),[])
