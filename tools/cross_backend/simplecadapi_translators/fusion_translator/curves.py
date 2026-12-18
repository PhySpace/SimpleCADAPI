"""Non-destructive edits of native sketch splines in homogeneous coordinates."""
from collections import Counter
import adsk.core
import adsk.fusion


EDIT_CURVES = {"convert_to_bspline_redge","set_curve_poles_redge","move_curve_poles_redge",
               "set_curve_weights_redge","insert_curve_knot_redge","elevate_curve_degree_redge",
               "rebuild_curve_redge"}


def periodic_data(controls, degree, knots, weights):
    """Expand one OCCT period to the full knot sequence used by Fusion."""
    if len(knots) == len(controls) + degree + 1:
        return controls, knots, weights
    if not knots:
        knots = list(range(len(controls) + 1))
    start, end = knots[0], knots[-1]
    seam = knots.count(start)
    if seam != knots.count(end) or len(knots) - seam != len(controls):
        raise ValueError("Periodic spline knots and poles describe different periods")
    # Only the initial poles contributing across the join repeat. A knot
    # with higher multiplicity requires fewer repeated poles.
    count = degree + 1 - seam
    period = end - start
    before = [u - period for u in knots[-seam-count:-seam]]
    after = [u + period for u in knots[seam:seam+count]]
    return controls + controls[:count], before + knots + after, weights + weights[:count]


def stable_end_spans(knots):
    """Keep the original NURBS if splitting would produce a very short end span."""
    values = list(dict.fromkeys(knots))
    spans = [b - a for a, b in zip(values, values[1:])]
    return bool(spans) and min(spans[0], spans[-1]) >= 0.05 * max(spans)


def sweep_segments(controls, degree, knots, weights):
    """Split a clamped spline exactly where an internal knot permits a tangent break."""
    from itertools import groupby

    start = 0
    knot_start = 0
    prefix = []
    index = 0
    for value, group in groupby(knots):
        count = len(list(group))
        index += count
        if count != degree or value == knots[0] or value == knots[-1]:
            continue
        end = index - degree
        yield controls[start:end], prefix + knots[knot_start:index] + [value], weights[start:end]
        start = end - 1
        knot_start = end
        prefix = [value]
    yield controls[start:], prefix + knots[knot_start:], weights[start:]


def closed_period(controls, degree, knots, weights):
    """Clamp one exact period. Fusion fixed sketch splines need clamped ends."""
    controls, knots, weights = periodic_data(controls, degree, knots, weights)
    poles = [[v * w for v in pt.asArray()] + [w]
             for pt, w in zip(controls, weights or [1.] * len(controls))]
    for _ in range(2):
        start = knots[degree]
        for _ in range(degree + 1 - knots.count(start)):
            poles, knots = insert(poles, knots, degree, start)
        trim = knots.index(start)
        poles = poles[trim:][::-1]
        knots = [-u for u in reversed(knots[trim:])]
    points = [adsk.core.Point3D.create(x/w, y/w, z/w) for x, y, z, w in poles]
    return points, knots, [p[3] for p in poles] if weights else []


def mix(a,b,s):
    return [(1-s)*x+s*y for x,y in zip(a,b)]


def insert(poles,knots,degree,value):
    k = max(i for i,x in enumerate(knots) if x<=value)
    if not degree<=k<len(poles):
        raise ValueError("The inserted knot must be inside the spline domain")
    result=poles[:k-degree+1]
    for i in range(k-degree+1,k+1):
        left,right=knots[i],knots[i+degree]
        result.append(mix(poles[i-1],poles[i],(value-left)/(right-left)))
    return result+poles[k:],knots[:k+1]+[value]+knots[k+1:]


def bezier_spans(points,knots,degree=3):
    """Exact Bezier decomposition of a clamped B-spline."""
    for value,count in sorted(Counter(knots[degree+1:-degree-1]).items()):
        for _ in range(degree-count):
            points,knots=insert(points,knots,degree,value)
    return [points[i:i+degree+1] for i in range(0,len(points)-1,degree)]


def quadratic_as_cubic(builder, sketch, sid, keys, native):
    """Use the affine degree-elevation formula on both points and driving dimensions."""
    frame = builder.sketch_frames[sid]
    def elevated(i):
        a, b = native[i].geometry, native[1].geometry
        point = sketch.sketchPoints.add(adsk.core.Point3D.create(*mix(a.asArray(), b.asArray(), 2/3)))
        terms = [[], []]
        for key,weight in ((keys[i],1/3),(keys[1],2/3)):
            node = builder.point_nodes[key]
            for field in ("x","y"):
                ref = node.get("param_exprs",{}).get(field)
                if not ref:
                    continue
                value = node["params"][field]
                expression = builder.expr.render(ref,value)
                for j,component in enumerate(frame[field+"_axis"]):
                    if abs(component)>1e-9:
                        terms[j].append((weight*component*10,expression,value))
        builder._locate_point(sketch,sid,point,extra_terms=terms)
        return point
    return [native[0],elevated(0),elevated(2),native[2]]


def linked_spline(sketch,points,degree):
    """Keep native control-point copies attached to the dimensioned sketch points."""
    positions=[getattr(pt,"geometry",pt) for pt in points]
    curve=sketch.sketchCurves.sketchControlPointSplines.add(positions,degree)
    for source,native in zip(points,curve.controlPoints):
        if hasattr(source,"geometry") and source!=native:
            try:
                sketch.geometricConstraints.addCoincident(native,source)
            except RuntimeError as exc:
                # Fusion sometimes creates this relation when two splines share an endpoint.
                if "约束已应用" not in str(exc) and "already applied" not in str(exc).lower():
                    raise
    return curve


def end_spans(points, knots, degree):
    """Isolate the two endpoint basis functions; keep the interior NURBS intact."""
    interior = knots[degree + 1:-degree - 1]
    if not interior:
        return [(points, knots)]
    for value in sorted({interior[0], interior[-1]}):
        for _ in range(degree - knots.count(value)):
            points, knots = insert(points, knots, degree, value)
    left = (points[:degree + 1], knots[:2*degree + 1] + [interior[0]])
    right = (points[-degree - 1:], [interior[-1]] + knots[-2*degree - 1:])
    if interior[0] == interior[-1]:
        return [left, right]
    middle = [interior[0]] + knots[degree + 1:-degree - 1] + [interior[-1]]
    return [left, (points[degree:-degree], middle), right]


def editable_ends(sketch,controls,knots,degree,start,end):
    points = [pt.asArray() for pt in controls]
    spans = end_spans(points, knots, degree)
    spline_type = (adsk.fusion.SplineDegrees.SplineDegreeThree if degree == 3
                   else adsk.fusion.SplineDegrees.SplineDegreeFive)
    created=[]
    for i,(span, local_knots) in enumerate(spans):
        pts=[adsk.core.Point3D.create(*point) for point in span]
        if i and i < len(spans)-1:
            curve = adsk.core.NurbsCurve3D.createNonRational(pts, degree, local_knots, False)
            created.append(sketch.sketchCurves.sketchFixedSplines.addByNurbsCurve(curve))
            continue
        if i==0:
            pts[0]=start
        elif len(spans)==2:
            pts[0]=created[-1].endSketchPoint
        if i==len(spans)-1:
            pts[-1]=end
        spline=linked_spline(sketch,pts,spline_type)
        for point in list(spline.controlPoints)[1:-1]:
            point.isFixed=True
        if i and len(spans)>2:
            spline.startSketchPoint.isFixed=True
        if i<len(spans)-1:
            spline.endSketchPoint.isFixed=True
        created.append(spline)
    return created


def driven_spans(builder,sketch,sid,controls,knots,degree,formulas,start,end):
    """Apply the knot-insertion matrix to both coordinates and their variable weights."""
    keys=sorted({key for pole in formulas for axis in pole for key in axis})
    coords=[list(pt.asArray())+[axis.get(key,0) for axis in row for key in keys]
            for pt,row in zip(controls,formulas)]
    spans=bezier_spans(coords,knots,degree)
    if degree==2:
        spans=[[a,mix(a,b,2/3),mix(c,b,2/3),c] for a,b,c in spans]
    kind=(adsk.fusion.SplineDegrees.SplineDegreeFive if degree==5
          else adsk.fusion.SplineDegrees.SplineDegreeThree)
    frame=builder.sketch_frames[sid]
    expressions=[]
    for key in keys:
        value=builder.expr.nodes[key]["default"]
        expressions.append((builder.expr.render(dict(expr_id=key),value),value))
    curves=[]
    for i,span in enumerate(spans):
        pts=[adsk.core.Point3D.create(*row[:3]) for row in span]
        pts[0]=curves[-1].endSketchPoint if curves else start
        if i==len(spans)-1:
            pts[-1]=end
        curve=linked_spline(sketch,pts,kind)
        for j,(pt,row) in enumerate(zip(curve.controlPoints,span)):
            if j==0 or (j==len(span)-1 and i==len(spans)-1):
                continue
            terms=[[],[]]
            for k,(expr,value) in enumerate(expressions):
                x,y=row[3+k],row[3+k+len(keys)]
                for axis in range(2):
                    scale=10*(frame["x_axis"][axis]*x+frame["y_axis"][axis]*y)
                    if abs(scale)>1e-10:
                        terms[axis].append((scale,expr,value))
            builder._locate_point(sketch,sid,pt,extra_terms=terms)
        curves.append(curve)
    return curves


def planar_segments(builder,sketch,controls,knots,refs,positions):
    """Use the same knot insertion for coordinates and their original dimension weights."""
    count=len(controls)
    basis=[[float(i==j) for j in range(count)] for i in range(count)]
    weights=bezier_spans(basis,knots)
    spans=bezier_spans([pt.asArray() for pt in controls],knots)
    result=[]
    for group,coefficients in zip(spans,weights):
        points=[adsk.core.Point3D.create(*row) for row in group]
        if result:
            points[0]=result[-1].endSketchPoint
        spline=linked_spline(sketch,points,adsk.fusion.SplineDegrees.SplineDegreeThree)
        for i,(point,row) in enumerate(zip(spline.controlPoints,coefficients)):
            if i==0 and result:
                continue
            terms=[[],[]]
            for k,w in enumerate(row):
                if not w:
                    continue
                for axis,ref in enumerate(refs[k][:2]):
                    if not ref:
                        continue
                    value=positions[k][axis]
                    expr=builder.expr.render(ref,value)
                    terms[axis].append((w,expr,value))
            builder._locate_point(sketch,sketch.name,point,extra_terms=terms)
        result.append(spline)
    return result


def edited(params,op,edit):
    points=[list(p) for p in params["control_points"]]
    degree=params["degree"]
    knots=list(params["knots"])
    if len(knots)!=len(points)+degree+1:
        knots=[x for x,count in zip(knots,params["multiplicities"]) for _ in range(count)]
    weights=list(params.get("weights") or [1.0]*len(points))
    if op=="set_curve_poles_redge":
        points=edit["poles"]
    if op=="move_curve_poles_redge":
        for i,point in edit["moves"]:
            points[i]=point
    if op=="set_curve_weights_redge":
        weights=edit["weights"]
    if len(weights)!=len(points):
        raise ValueError("NURBS control count and weight count differ")
    poles=[[v*w for v in point]+[w] for point,w in zip(points,weights)]
    if op=="insert_curve_knot_redge":
        for _ in range(edit.get("multiplicity",1)):
            poles,knots=insert(poles,knots,degree,edit["parameter"])
    if op in ("elevate_curve_degree_redge","rebuild_curve_redge"):
        target=edit["degree"]
        if target<degree or (target!=degree and len(set(knots))!=2):
            raise NotImplementedError("Degree changes currently require a single Bezier span and nondecreasing degree")
        while degree<target:
            degree+=1
            poles=[poles[0]]+[mix(poles[i],poles[i-1],i/degree) for i in range(1,degree)]+[poles[-1]]
            knots=[knots[0]]+knots+[knots[-1]]
        if op=="rebuild_curve_redge":
            if len(poles)>edit["pole_count"]:
                raise NotImplementedError("Rebuilding to fewer control points requires fitting")
            while len(poles)<edit["pole_count"]:
                a,b=max(zip(knots,knots[1:]),key=lambda pair:pair[1]-pair[0])
                poles,knots=insert(poles,knots,degree,(a+b)/2)
    weights=[pt[-1] for pt in poles]
    points=[[v/p[-1] for v in p[:-1]] for p in poles]
    return dict(control_points=points,degree=degree,knots=knots,weights=weights if any(w!=1 for w in weights) else None,
                periodic=params.get("periodic",False))


def curve_edit(builder,node,inputs):
    source=inputs[0]
    if node["op"]=="convert_to_bspline_redge":
        sketch=source["sketch"]
        geometry=source["entity"].geometry.asNurbsCurve
        spline=sketch.sketchCurves.sketchFixedSplines.addByNurbsCurve(geometry)
        source["entity"].isConstruction=True
        return dict(entity=spline,sketch=sketch,curves=[spline])
    params=edited(source["spline_data"],node["op"],node["params"])
    return builder._emit_edge_geometry(dict(node,op="make_spline_redge",params=params))
