"""In-process Fusion graph rebuilder.

This module is imported by a script running inside Autodesk Fusion.  It keeps
the API calls in one place so the offline adapter can prepare a graph manifest
and the Atlas can show the same routes.
"""

from __future__ import annotations

import json
import hashlib
import math
import os
import re
import tempfile
import time
import shutil
import traceback
from pathlib import Path
from collections import Counter
from typing import Any

import adsk.core
import adsk.fusion
from .expressions import Expressions, literal
from . import features as native
from . import curves as nurbs
from . import surfaces
from .source_frames import bind_rotations

from ..geometry_signature import (
    GSM_DEFAULTS,
    GSMMatchError,
    _gsm_box,
    _gsm_center,
    _gsm_geom,
    _gsm_kind,
    _gsm_scale,
    _gsm_merge,
    _gsm_score,
    _gsm_select,
    _gsm_split,
)


def _vec(values):
    return [float(value) for value in values]


def _norm(values):
    length = math.sqrt(sum(float(value) ** 2 for value in values))
    if length < 1e-12:
        raise ValueError("zero direction vector")
    return [float(value) / length for value in values]


def _cross(a, b):
    return [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]]


def _dot(a, b):
    return sum(float(x) * float(y) for x, y in zip(a, b))


def _circular_strokes(points, tolerance):
    """Recognize a planar arc on a trimmed NURBS intersection, in cm."""
    if len(points) < 9:
        return False
    origin = points[0]
    def relative(p):
        return [x - y for x, y in zip(p, origin)]
    a, b = (relative(points[i * (len(points)-1) // 3]) for i in (1, 2))
    cross = _cross(a,b)
    if math.hypot(*cross) <= tolerance * max(math.hypot(*a),math.hypot(*b)):
        return False
    normal = _norm(cross)
    center = [(x*_dot(a,a) + y*_dot(b,b))/(2*_dot(cross,cross))
              for x,y in zip(_cross(b,cross), _cross(cross,a))]
    radius = math.hypot(*center)
    return all(abs(_dot(normal, v)) <= tolerance and abs(math.dist(center,v)-radius) <= tolerance
               for v in map(relative,points))


def _angle_label(a, b, c, d, degrees):
    """Place the label in the intended angular sector, in sketch coordinates."""
    u = _norm([b.x-a.x, b.y-a.y])
    v = _norm([d.x-c.x, d.y-c.y])
    determinant = u[0]*v[1] - u[1]*v[0]
    if abs(determinant) < 1e-10:
        return a.x, a.y + 0.2
    t = ((c.x-a.x)*v[1] - (c.y-a.y)*v[0]) / determinant
    sign = -1 if _dot(u,v) * math.cos(math.radians(degrees)) < 0 else 1
    direction = _norm([x + sign*y for x,y in zip(u,v)])
    radius = min(math.hypot(b.x-a.x,b.y-a.y), math.hypot(d.x-c.x,d.y-c.y)) / 2
    return a.x+t*u[0]+radius*direction[0], a.y+t*u[1]+radius*direction[1]


def _point_mm(values):
    return adsk.core.Point3D.create(*(float(value) / 10.0 for value in values))


def _point_cm(values):
    return adsk.core.Point3D.create(*(float(value) for value in values))


def _vector(values):
    return adsk.core.Vector3D.create(*_norm(values))


def _value_mm(value):
    return adsk.core.ValueInput.createByReal(float(value) / 10.0)


def _object_collection(values):
    result = adsk.core.ObjectCollection.create()
    for value in values:
        result.add(value)
    return result


def _safe_name(value):
    name = re.sub(r"[^A-Za-z0-9_]", "_", str(value))
    if not name or name[0].isdigit():
        name = "sc_" + name
    return name[:240]


def _write_json(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(path.suffix + ".tmp")
    temp.write_text(json.dumps(value, ensure_ascii=False, indent=2, default=str) + "\n", encoding="utf-8")
    temp.replace(path)


class FusionGraphRebuilder:
    """Build a feature graph with Fusion sketches and parametric features."""

    def __init__(self, design):
        self.design = design
        self.component = design.rootComponent
        self.values = {}
        self.sketches = {}
        self.sketch_frames = {}
        self.entities = {}
        self.entity_names = {}
        self.bodies = {}
        self.planes = {}
        self.node_errors = []
        self.node_reports = []
        self.user_parameters = {}
        self.axis_planes = {}
        self.fixed_planes = {}
        self.signature_cache = {}
        self.selection_errors = []
        self.construction_points = {}
        self.constraint_fallbacks = []
        self.pending_dimensions = {}
        self.bulk_bindings = 0
        self.progress_path = None

    def rebuild(self, graph, expression_graph=None, final_ids=()):
        from .placement import datums
        from .scheduling import contiguous_sketches, schedule_face_extrusions

        self._create_user_parameters(expression_graph or {})
        nodes, self.press_tools = schedule_face_extrusions(contiguous_sketches(graph.get("nodes", [])))
        placement = datums(nodes, expression_graph or {})
        # Build the feature tree in its recorded position. Apply any change of
        # the common datum once, after all topology-dependent features.
        local = {"nodes":[dict(kind="const", expr_id=row["expr_id"], value=row["default"])
                          if row["expr_id"] in placement else row
                          for row in (expression_graph or {}).get("nodes",())]}
        self.expr = Expressions(local,{k:p for k,p in self.user_parameters.items() if k not in placement})
        snapshots = [n.get("params", {}).get("solve_snapshot") for n in nodes]
        self.solved = {s["sketch_id"]: s["solved_entities"] for s in snapshots if s and s.get("solved_entities")}
        self.anchor_edits = {(n["params"]["sketch_id"],n["params"]["spline"]) for n in nodes
                             if n["op"] in {"convert_spline_to_anchors_rsketch","insert_spline_anchor_rsketch",
                                             "remove_spline_anchor_rsketch"}}
        self.point_nodes = {}
        self.coordinate_sketches = set()
        self.coordinate_drivers = {}
        self.closed_spline_sketches = set()
        for n in nodes:
            if n["op"] != "make_face_from_sketch_rface":
                continue
            record = n["params"].get("sketch") or {}
            entities = record.get("entities", [])
            boundary = [e for e in entities if e["kind"]!="point"]
            if (len(boundary)==1 and boundary[0]["kind"]=="bspline"
                    and boundary[0].get("start") and boundary[0]["start"]==boundary[0].get("end")):
                self.closed_spline_sketches.add(record["sketch_id"])
            if (entities and all(e["kind"] in ("point","line") for e in entities)
                    and all(c["kind"]=="fix" for c in record.get("constraints",[]))):
                self.coordinate_sketches.add(record["sketch_id"])
        self.circle_nodes = {}
        self.radius_constraints = {(n["params"]["sketch_id"],n["params"]["targets"][0])
                                   for n in nodes if n["op"] in
                                   {"make_constrain_radius_rsketch","make_constrain_diameter_rsketch"}
                                   and n["params"].get("driving",True)}
        equal_radii = [{(n["params"]["sketch_id"], curve) for curve in n["params"]["targets"]}
                       for n in nodes if n["op"] == "make_constrain_equal_radius_rsketch"]
        while equal_radii:
            before = len(self.radius_constraints)
            for group in equal_radii:
                if self.radius_constraints.intersection(group):
                    self.radius_constraints.update(group)
            if before == len(self.radius_constraints):
                break
        self.spline_points = {}
        self.arc_ends = {}
        self.plane_refs = {}
        self.located = set()
        self.finished_sketches = set()
        self.new_profiles = {n["params"]["sketch"]["sketch_id"] for n in nodes
                             if n["op"] in ("make_face_from_sketch_rface", "make_wire_from_sketch_rwire")
                             and n["params"].get("sketch")}
        # Dimension guides can bisect a profile. Keep their constraints but
        # exclude them from region detection when all source loops are known.
        boundaries = {(n["params"]["sketch"]["sketch_id"], edge["entity_id"])
                      for n in nodes if n["op"] in ("make_face_from_sketch_rface", "make_wire_from_sketch_rwire")
                      and n["params"].get("sketch")
                      for edge in (n["params"].get("promotion_map") or {}).get("edges", [])}
        incomplete = {n["params"]["sketch"]["sketch_id"] for n in nodes
                      if n["op"] in ("make_face_from_sketch_rface", "make_wire_from_sketch_rwire")
                      and n["params"].get("sketch")
                      and not (n["params"].get("promotion_map") or {}).get("edges")}
        profiled = {sid for sid, _ in boundaries} - incomplete
        self.guide_curves = {(n["params"]["sketch_id"], n["params"]["entity_id"])
                             for n in nodes if n["op"] in ("add_line_rsketch", "add_circle_rsketch", "add_arc_rsketch")
                             and n["params"]["sketch_id"] in profiled} - boundaries
        driven = Counter(n["params"]["sketch_id"] for n in nodes
                         if n["op"].startswith("make_constrain_") and n.get("param_exprs",{}).get("value"))
        driven.update(n["params"]["sketch_id"] for n in nodes
                      if n["op"] == "add_point_rsketch" and n.get("param_exprs"))
        driven.update(n["params"]["sketch_id"] for n in nodes if n.get("pole_formulas")
                      for _ in n["params"]["control_points"])
        counts = Counter(n["params"]["sketch_id"] for n in nodes if n["op"]=="add_bspline_rsketch")
        self.point_dimensions = {}
        for n in nodes:
            sid = n.get("params",{}).get("sketch_id")
            if (counts[sid] >= 8 and sid in self.new_profiles and n["op"] in
                    ("make_constrain_distance_x_rsketch", "make_constrain_distance_y_rsketch")):
                self.point_dimensions.setdefault(sid,[]).append(n)
        self.early_dimensions = {}
        self.batch_sketches = {sid for sid in self.new_profiles if driven[sid] >= 16}
        self.guides = {}
        self.rotations = {}
        self.remaining = Counter(dep for n in nodes for dep in n.get("inputs",[]))
        self.wire_sketches = {}
        self.sketch_segments = {}
        rails = {n["inputs"][-1] for n in nodes if n["op"] == "make_sweep_rsolid" and n.get("inputs")}
        self.sweep_paths = {n["inputs"][0] for n in nodes if n["op"] == "make_wire_from_edges_rwire"
                            and n["node_id"] in rails and len(n["inputs"]) == 1}
        self.planar_edges = self._planar_edge_groups(nodes)
        from .patterns import circular_copies
        self.circular_groups = circular_copies(nodes, final_ids)
        self.circular_results = {}
        transform_ops = {"make_rotate_rshape", "make_translate_rshape"}
        self.section_intermediates = {k for n in nodes if n["op"] in transform_ops
                                      for k in n.get("inputs", []) if self.remaining[k]==1 and k not in final_ids}
        self.translated_ends = {n["inputs"][1] for n in nodes if n["op"] == "make_loft_rsolid"
                                and len(n.get("inputs", [])) == 2 and self.remaining[n["inputs"][1]] == 1}
        self.remaining.update(final_ids)
        self.grouped_edge_ids = {key for n in nodes if n["op"] in ("make_fillet_rsolid","make_chamfer_rsolid")
                                 for key in n["params"].get("selected_edge_node_ids",[]) if self.remaining[key]==1}
        for node in nodes:
            op = node.get("op", "")
            self.remaining.subtract(node.get("inputs",[]))
            params = node.get("params") or {}
            started = time.perf_counter()
            try:
                result = self._emit(node)
                if op == "add_bspline_rsketch" and result.get("curves"):
                    self.sketch_segments[params["sketch_id"], params["entity_id"]] = result["curves"]
                self.values[node["node_id"]] = result
                row = {"id": node["node_id"], "op": op, "status": "mapped",
                       "seconds": round(time.perf_counter() - started, 6)}
                if getattr(self, "trace_geometry", False) and "edge_trace" in result:
                    row["edge_trace"] = result["edge_trace"]
                if getattr(self,"trace_geometry",False) and op=="make_face_from_sketch_rface":
                    sketch=result["sketch"]
                    sid=params.get("sketch_id") or params["sketch"]["sketch_id"]
                    row["point_drivers"]={pid:{"fixed":pt.isFixed, "constrained":pt.isFullyConstrained,
                                               "world_mm":[x*10 for x in pt.worldGeometry.asArray()],
                                               "located":(sid,pid) in self.located}
                                          for (name,pid),pt in self.entities.items()
                                          if name==sid and (sid,pid) in self.point_nodes and pt.isValid}
                    row["dimensions"]=[d.parameter.expression for d in sketch.sketchDimensions if d.isDriving]
                    row["splines"]=[sketch.sketchCurves.sketchControlPointSplines.count,
                                    sketch.sketchCurves.sketchFixedSplines.count]
                geometry = []
                for body in (self._bodies_from(result) if getattr(self, "trace_geometry", False) else ()):
                    try:
                        bounds = body.boundingBox
                        physical = body.getPhysicalProperties(adsk.fusion.CalculationAccuracy.HighCalculationAccuracy)
                        geometry.append({
                            "name": str(body.name), "volume_mm3": float(physical.volume) * 1000.0,
                            "bounds_mm": [float(bounds.minPoint.x) * 10.0, float(bounds.minPoint.y) * 10.0,
                                          float(bounds.minPoint.z) * 10.0, float(bounds.maxPoint.x) * 10.0,
                                          float(bounds.maxPoint.y) * 10.0, float(bounds.maxPoint.z) * 10.0],
                        })
                    except Exception as error:
                        geometry.append({"error": str(error)})
                if geometry:
                    row["geometry"] = geometry
                self.node_reports.append(row)
                if self.progress_path is not None and (
                        getattr(self,"trace_geometry",False) or len(self.node_reports) % 20 == 1 or "body" in result):
                    _write_json(self.progress_path, {
                        "status": "running", "completed_nodes": len(self.node_reports),
                        "total_nodes": len(nodes), "last_node_id": node.get("node_id"),
                        "last_operation": op,
                    })
            except Exception as error:
                row = {"id": node.get("node_id"), "op": op, "error": str(error), "traceback": traceback.format_exc()}
                self.node_errors.append(row)
                self.node_reports.append({"id": node.get("node_id"), "op": op, "status": "failed", "error": str(error)})
                raise RuntimeError("Fusion mapping failed at {} ({}): {}".format(node.get("node_id"), op, error))
        targets = [body for key in final_ids for body in self._bodies_from(self.values[key])]
        if final_ids and not targets:
            raise RuntimeError("No final body at the requested graph output")
        if targets:
            for body in list(self.component.bRepBodies):
                if body not in targets:
                    self.component.features.removeFeatures.add(body)
        if placement:
            self._apply_placement(placement)
        _recompute(self.design)
        bodies = [self.component.bRepBodies.item(index) for index in range(self.component.bRepBodies.count)]
        if self.progress_path is not None:
            _write_json(self.progress_path, {
                "status": "built", "completed_nodes": len(self.node_reports),
                "total_nodes": len(nodes), "last_node_id": nodes[-1].get("node_id") if nodes else None,
                "last_operation": nodes[-1].get("op") if nodes else None,
            })
        return {
            "ok": True,
            "nodes": len(nodes),
            "mapped_nodes": len(self.node_reports) - len(self.node_errors),
            "body_count": len(bodies),
            "body_valid": [bool(body.isValid) for body in bodies],
            "timeline_count": int(self.design.timeline.count),
            "sketch_count": int(self.component.sketches.count),
            "feature_counts": self._feature_counts(),
            "placement": {self.user_parameters[k]["name"]:axis for k,axis in placement.items()},
            "errors": self.node_errors,
            "node_reports": self.node_reports,
            "constraint_fallbacks": self.constraint_fallbacks,
            "bulk_bindings": self.bulk_bindings,
        }

    def _apply_placement(self, placement):
        offsets=[[] for _ in range(3)]
        for key,axis in placement.items():
            offsets[axis].append("({} - {})".format(self.user_parameters[key]["name"],
                                                   literal(self.expr.nodes[key]["value"])))
        self._offset_bodies(list(self.component.bRepBodies),offsets,"Part position")

    def _offset_bodies(self,bodies,offsets,label):
        values=[adsk.core.ValueInput.createByString(" + ".join(axis) or "0 mm") for axis in offsets]
        moves=self.component.features.moveFeatures
        spec=moves.createInput2(_object_collection(bodies))
        if not spec.defineAsTranslateXYZ(*values,True):
            raise RuntimeError("Fusion rejected the part datum translation")
        feature=moves.add(spec)
        feature.name=label
        return feature

    def _place_spline_tool(self,sketch,body,normal):
        # A fixed NURBS does not follow an in-plane change of the sketch origin.
        sid=self._sketch_id(sketch)
        if sid not in self.closed_spline_sketches or not sketch.sketchCurves.sketchFixedSplines.count:
            return
        origin,refs=self.plane_refs[sid]
        offsets=[[],[],[]]
        for i,ref in enumerate(refs or []):
            if not ref:
                continue
            expr=self.expr.render(ref,origin[i])
            for j in range(3):
                scale=float(i==j)-normal[i]*normal[j]
                if abs(scale)>1e-10:
                    offsets[j].append(f"({scale:.14g} * (({expr}) - ({literal(origin[i])})))")
        if any(offsets):
            self._offset_bodies([body],offsets,sketch.name+" position")

    def _feature_counts(self):
        names = ("extrudeFeatures", "revolveFeatures", "loftFeatures", "sweepFeatures", "filletFeatures",
                 "chamferFeatures", "combineFeatures", "rectangularPatternFeatures", "circularPatternFeatures")
        return {name: int(getattr(self.component.features, name).count) for name in names}

    def _create_user_parameters(self, expression_graph):
        rows = expression_graph.get("nodes", []) if isinstance(expression_graph, dict) else []
        for row in rows:
            if row.get("kind") != "var" or "default" not in row:
                continue
            name = _safe_name("sc_" + row.get("name", row.get("expr_id", "value")))
            unit = "" if row.get("unit") in (None, "1", "") else row["unit"]
            value = adsk.core.ValueInput.createByString(literal(row["default"], unit))
            parameter = self.design.userParameters.add(name, value, unit, str(row.get("comment") or ""))
            self.user_parameters[row["expr_id"]] = {"name": parameter.name, "parameter": parameter, "unit": unit}

    def _parameter_input(self, node, field, value):
        formula = self.expr.render(node.get("param_exprs", {}).get(field), value)
        return adsk.core.ValueInput.createByString(formula) if formula else _value_mm(value)

    def _angle_parameter_input(self, node, field, value):
        formula = self.expr.render(node.get("param_exprs", {}).get(field), value, "deg")
        return adsk.core.ValueInput.createByString(formula or literal(value, "deg"))

    def _link_dimension_parameter(self, node, field, dimension):
        unit = "deg" if node["params"].get("kind") == "angle" else "mm"
        formula = self.expr.render(node.get("param_exprs", {}).get(field), node["params"][field], unit, magnitude=True)
        if formula:
            sid = node["params"].get("sketch_id")
            parameter = dimension.parameter
            if (sid in self.batch_sketches and sid not in self.finished_sketches
                    and node.get("op","").startswith("make_constrain_") and unit=="mm"
                    and math.isclose(parameter.value*10,abs(node["params"][field]),abs_tol=1e-8)):
                # The solved dimension already has the right size. Link its
                # formula together with the others before consuming the profile.
                self.pending_dimensions.setdefault(sid,[]).append((parameter,formula))
            else:
                parameter.expression = formula
        return dimension

    def _create_dimension(self, node, field, create):
        params = node.get("params") or {}
        driving = bool(params.get("driving", True))
        try:
            dimension = create(driving)
        except Exception as error:
            if not driving:
                raise
            dimension = create(False)
            self.constraint_fallbacks.append({
                "node_id": node.get("node_id"),
                "op": node.get("op"),
                "reason": str(error),
                "dimension": "reference",
            })
            return dimension
        return self._link_dimension_parameter(node, field, dimension) if driving else dimension

    def _dimension_point(self, entity):
        if str(getattr(entity, "objectType", "")).endswith("SketchPoint"):
            return entity
        if hasattr(entity, "centerSketchPoint"):
            return entity.centerSketchPoint
        if hasattr(entity, "startSketchPoint"):
            return entity.startSketchPoint
        raise TypeError("cannot dimension entity {}".format(getattr(entity, "objectType", type(entity).__name__)))

    def _sketch_for(self, params):
        sketch_id = params.get("sketch_id") or (params.get("sketch") or {}).get("sketch_id")
        if sketch_id not in self.sketches:
            raise KeyError("sketch not found: {}".format(sketch_id))
        return self.sketches[sketch_id]

    def _point_in_sketch(self, sketch, value, sketch_id=None):
        sketch_id = sketch_id or self._sketch_id(sketch)
        if isinstance(value, dict) and "point_id" in value:
            value = value["point_id"]
        if isinstance(value, str):
            key = (sketch_id, value)
            point = self.entities.get(key)
            if point is None:
                raise KeyError("sketch point not found: {}".format(key))
            return point
        if isinstance(value, dict):
            value = value.get("point", value.get("coordinates", [value.get("x", 0), value.get("y", 0)]))
        if len(value) == 3:
            world = _point_mm(value)
            return sketch.modelToSketchSpace(world)
        frame = self.sketch_frames.get(sketch_id)
        if frame is None:
            return adsk.core.Point3D.create(float(value[0]) / 10.0, float(value[1]) / 10.0, 0.0)
        x, y = float(value[0]), float(value[1])
        origin = frame["origin"]
        x_axis, y_axis = frame["x_axis"], frame["y_axis"]
        return adsk.core.Point3D.create(origin[0] + x * x_axis[0] + y * y_axis[0],
                                        origin[1] + x * x_axis[1] + y * y_axis[1], 0.0)

    def _locate_point(self, sketch, sketch_id, point, source=None, *, supplemental=False, extra_terms=None):
        """Constrain the projected position, including in-plane motion of the source origin."""
        if point.isFixed or point.isFullyConstrained:
            return
        origin, refs = self.plane_refs[sketch_id]
        terms = extra_terms or [[], []]
        for i, ref in enumerate(refs or []):
            if not ref:
                continue
            unit_point = list(origin)
            unit_point[i] += 1
            projected = sketch.modelToSketchSpace(_point_mm(unit_point))
            base = self.sketch_frames[sketch_id]["origin"]
            for j, pos in enumerate((projected.x, projected.y)):
                scale = (pos - base[j])*10
                if abs(scale) > 1e-9:
                    terms[j].append((scale, self.expr.render(ref, origin[i]), origin[i]))
        if source and sketch_id in self.rotations:
            var = self.rotations[sketch_id]
            name = var["name"]
            position = self.solved.get(sketch_id,{}).get(source["params"]["point_id"],{}).get("point")
            coords = []
            for index, field in enumerate(("x","y")):
                value = source["params"][field]
                actual = position[index] if position else value
                rendered = self.expr.render(source.get("param_exprs",{}).get(field),value)
                coords.append(rendered if rendered and math.isclose(value,actual,abs_tol=1e-8) else literal(actual))
            x,y = coords
            projected = (f"(({x}) * cos({name}) - ({y}) * sin({name}))",
                         f"(({x}) * sin({name}) + ({y}) * cos({name}))")
            for j, coord in enumerate((point.geometry.x,point.geometry.y)):
                terms[j].append((1,projected[j],coord*10-self.sketch_frames[sketch_id]["origin"][j]*10))
        elif source:
            for field in ("x","y"):
                ref = source.get("param_exprs",{}).get(field)
                if not ref:
                    continue
                nominal = source["params"][field]
                for j, delta in enumerate(self.sketch_frames[sketch_id][field+"_axis"]):
                    if abs(delta) > 1e-9:
                        terms[j].append((delta * 10, self.expr.render(ref, nominal), nominal))
        if not any(terms) and not supplemental:
            point.isFixed = True
            return
        pos = point.geometry
        orientations = adsk.fusion.DimensionOrientations
        constraints = sketch.geometricConstraints
        for j, direction in enumerate((orientations.HorizontalDimensionOrientation, orientations.VerticalDimensionOrientation)):
            if point.isFullyConstrained or (supplemental and not terms[j]):
                continue
            coord = (pos.x, pos.y)[j] * 10
            shared = None
            if sketch_id in self.coordinate_sketches and terms[j]:
                shared = (sketch_id, j, round(coord,9),
                          tuple((round(k,10),expr) for k,expr,_ in terms[j]))
                previous = self.coordinate_drivers.get(shared)
                if previous is not None:
                    align = constraints.addVerticalPoints if j==0 else constraints.addHorizontalPoints
                    align(previous, point)
                    continue
            if abs(coord) < 1e-8 and not terms[j]:
                align = constraints.addVerticalPoints if j == 0 else constraints.addHorizontalPoints
                kind = "vertical_points" if j == 0 else "horizontal_points"
                self._add_constraint_or_implied(source or {}, kind, [sketch.originPoint, point], {},
                    lambda: align(sketch.originPoint, point))
                continue
            anchor = sketch.originPoint
            if abs(coord) < 1e-8:
                anchor = sketch.sketchPoints.add(_point_mm([-10, -10, 0]))
                anchor.isFixed = True
                coord += 10
            text = adsk.core.Point3D.create(pos.x + 0.2, pos.y + 0.2, 0)
            try:
                dim = sketch.sketchDimensions.addDistanceDimension(anchor, point, direction, text, True)
            except RuntimeError as exc:
                if "OVER_CONSTRAINT" not in str(exc):
                    raise
                self.constraint_fallbacks.append(dict(node_id=(source or {}).get("node_id"),
                    coordinate="xy"[j], reason="Coordinate is already constrained by native sketch relations"))
                continue
            if terms[j]:
                offset = coord - sum(k * value for k, _, value in terms[j])
                parts = [f"({round(k,12)} * ({expr}))" for k,expr,_ in terms[j]]
                if abs(offset) > 1e-9:
                    parts.append(f"({literal(offset)})")
                expression = ("-" if coord < 0 else "") + "(" + " + ".join(parts) + ")"
                parameter = dim.parameter
                if (sketch_id in self.batch_sketches and sketch_id not in self.finished_sketches
                        and sketch.isComputeDeferred and math.isclose(parameter.value * 10, abs(coord), abs_tol=1e-8)):
                    self.pending_dimensions.setdefault(sketch_id, []).append((parameter, expression))
                else:
                    parameter.expression = expression
                if shared:
                    self.coordinate_drivers[shared] = point

    def _bind_dimensions(self, sid):
        bindings = self.pending_dimensions.pop(sid, [])
        if bindings:
            parameters, expressions = zip(*bindings)
            values = [adsk.core.ValueInput.createByString(expr) for expr in expressions]
            if not self.design.modifyParameters(list(parameters), values):
                raise RuntimeError("Fusion rejected dimension expressions for " + sid)
            self.bulk_bindings += len(bindings)

    def _finish_sketch(self, params):
        sketch = self._sketch_for(params)
        sid = params.get("sketch_id") or params["sketch"]["sketch_id"]
        self._bind_dimensions(sid)
        if sketch.isComputeDeferred:
            sketch.isComputeDeferred = False
        if sid not in self.finished_sketches and not sketch.isFullyConstrained:
            for (name, cid), circle_node in self.circle_nodes.items():
                if name != sid or (sid, cid) in self.radius_constraints:
                    continue
                circle = self.entities[sid, cid]
                if circle.isFullyConstrained or circle.isFixed:
                    continue
                radius = circle_node["params"]["radius"]
                if not math.isclose(circle.radius * 10, radius, abs_tol=1e-7):
                    continue
                pos = circle.centerSketchPoint.geometry
                text = adsk.core.Point3D.create(pos.x + circle.radius, pos.y + .2, 0)
                try:
                    dim = sketch.sketchDimensions.addRadialDimension(circle, text)
                except RuntimeError as error:
                    if "OVER_CONSTRAINT" not in str(error):
                        raise
                else:
                    self._link_dimension_parameter(circle_node, "radius", dim)
            for (name, pid), point_node in self.point_nodes.items():
                if name != sid or (sid, pid) in self.located or not point_node.get("param_exprs"):
                    continue
                point = self.entities[sid, pid]
                if point.isValid and not point.isFullyConstrained:
                    self._locate_point(sketch, sid, point, point_node, supplemental=True)
        self.finished_sketches.add(sid)
        return sketch

    def _planar_edge_groups(self, nodes):
        """Build private coplanar wire edges in one editable sketch."""
        by_id = {n["node_id"]: n for n in nodes}
        faces = {key for n in nodes if n["op"] in ("make_face_from_wire_rface", "make_loft_rsolid")
                 for key in n["inputs"]}
        groups = {}
        for wire in nodes:
            wire_id = wire["node_id"]
            if wire["op"] != "make_wire_from_edges_rwire" or wire_id not in faces or len(wire["inputs"]) < 3:
                continue
            edges = [by_id[key] for key in wire["inputs"]]
            if any(self.remaining[e["node_id"]] != 1 or e["op"] not in ("make_line_redge", "make_spline_redge")
                   for e in edges):
                continue
            points = []
            for edge in edges:
                p = edge["params"]
                refs = edge.get("param_exprs", {})
                if edge["op"] == "make_line_redge":
                    points.extend((p[field], refs.get(field)) for field in ("start", "end"))
                else:
                    poles = p.get("control_points", [])
                    if not poles:
                        break
                    points.extend(zip(poles, refs.get("control_points") or [None] * len(poles)))
            else:
                for axis in range(3):
                    position = points[0][0][axis]
                    first = points[0][1]
                    ref = first[axis] if first else None
                    if all(point[axis] == position and (r[axis] if r else None) == ref for point, r in points):
                        groups.update({e["node_id"]: (wire_id, axis, position, ref) for e in edges})
                        break
        return groups

    def _curve_sketch(self, node, points, normal=None):
        group = self.planar_edges.get(node["node_id"])
        if group:
            wire_id, axis, position, ref = group
            if wire_id not in self.wire_sketches:
                formula = self.expr.render(ref, position) if ref else None
                sketch = self.component.sketches.add(self._axis_plane(axis, position, formula))
                sketch.name = wire_id[-80:]
                sketch.isComputeDeferred = True
                self.wire_sketches[wire_id] = sketch
            return self.wire_sketches[wire_id]
        points = [_vec(point) for point in points]
        origin = points[0]
        if normal is None:
            normal = None
            for first_index in range(1, len(points)):
                for second_index in range(first_index + 1, len(points)):
                    a = [points[first_index][i] - origin[i] for i in range(3)]
                    b = [points[second_index][i] - origin[i] for i in range(3)]
                    cross = _cross(a, b)
                    if math.sqrt(_dot(cross, cross)) > 1e-10:
                        normal = _norm(cross)
                        break
                if normal is not None:
                    break
            if normal is None:
                tangent = _norm([points[1][i]-origin[i] for i in range(3)])
                normal = _cross(tangent, [1, 0, 0] if abs(tangent[0]) < .9 else [0, 1, 0])
        normal = _norm(_vec(normal))
        seed = [1.0, 0.0, 0.0] if abs(normal[0]) < 0.9 else [0.0, 1.0, 0.0]
        x_axis = _norm(_cross(seed, normal))
        y_axis = _norm(_cross(normal, x_axis))
        plane = self._create_plane({"origin": origin, "x_axis": x_axis, "y_axis": y_axis})
        sketch = self.component.sketches.add(plane)
        sketch.name = str(node.get("node_id", "Curve"))[-80:]
        return sketch

    def _emit_edge_geometry(self, node):
        p = node.get("params") or {}
        op = node["op"]
        if node.get("resolved_spline"):
            p = node["resolved_spline"]
            op = "make_spline_redge"
        if op == "make_line_redge":
            start_mm, end_mm = _vec(p["start"]), _vec(p["end"])
            direction = [end_mm[i] - start_mm[i] for i in range(3)]
            if math.sqrt(_dot(direction, direction)) <= 1e-12:
                raise ValueError("line edge has coincident endpoints")
            sketch = self._curve_sketch(node, [start_mm, end_mm])
            start = sketch.modelToSketchSpace(_point_mm(start_mm))
            end = sketch.modelToSketchSpace(_point_mm(end_mm))
            curve = sketch.sketchCurves.sketchLines.addByTwoPoints(start, end)
            if node.get("param_exprs"):
                for field, point in (("start",curve.startSketchPoint),("end",curve.endSketchPoint)):
                    world = p[field]
                    refs = node["param_exprs"].get(field)
                    if not refs:
                        point.isFixed=True
                        continue
                    key = node["node_id"]+"_"+field
                    self.plane_refs[key] = world, refs
                    self.sketch_frames[key] = dict(origin=point.geometry.asArray()[:2])
                    self._locate_point(sketch,key,point)
        elif op == "make_spline_redge":
            controls_mm = p.get("control_points") or p.get("controls") or p.get("points") or []
            if len(controls_mm) < 2:
                raise ValueError("spline edge needs at least two control points")
            degree = int(p.get("degree") or min(3, len(controls_mm) - 1))
            knots = list(map(float, p.get("knots") or []))
            multiplicities = p.get("multiplicities") or []
            if multiplicities and knots and len(knots) != len(controls_mm) + degree + 1:
                knots = [float(knot) for knot, count in zip(knots, multiplicities) for _ in range(int(count))]
            weights = list(map(float, p.get("weights") or []))
            periodic = bool(p.get("periodic", False))
            refs=node.get("param_exprs",{}).get("control_points") or []
            if (degree==3 and not weights and not periodic and len(knots)==len(controls_mm)+4
                    and len(refs)==len(controls_mm) and all(r and len(r)==3 for r in refs)
                    and refs[0][2] and self.expr.nodes[refs[0][2]["expr_id"]].get("op") in ("add","sub")
                    and all(pt[2]==controls_mm[0][2] and r[2]==refs[0][2] for pt,r in zip(controls_mm,refs))
                    and knots.count(knots[0])==knots.count(knots[-1])==4):
                z=controls_mm[0][2]
                plane=self._axis_plane(2,z,self.expr.render(refs[0][2],z))
                sketch=self.component.sketches.add(plane)
                sketch.name=node["node_id"][-80:]
                self.plane_refs[sketch.name]=[0,0,z],None
                controls=[sketch.modelToSketchSpace(_point_mm(point)) for point in controls_mm]
                spans=nurbs.planar_segments(self,sketch,controls,knots,refs,controls_mm)
                return {"entity":spans[0],"sketch":sketch,"curves":spans,"spline_data":p,"driven_section":True}
            sketch = self._curve_sketch(node, controls_mm)
            controls = [sketch.modelToSketchSpace(_point_mm(point)) for point in controls_mm]
            if periodic:
                controls, knots, weights = nurbs.closed_period(controls, degree, knots, weights)
                periodic = False
            sections = (nurbs.sweep_segments(controls, degree, knots, weights)
                        if node["node_id"] in self.sweep_paths else [(controls, knots, weights)])
            curves = []
            for poles, sequence, factors in sections:
                geometry = (adsk.core.NurbsCurve3D.createRational(poles, degree, sequence, factors, periodic)
                            if factors else adsk.core.NurbsCurve3D.createNonRational(poles, degree, sequence, periodic))
                curves.append(sketch.sketchCurves.sketchFixedSplines.addByNurbsCurve(geometry))
            return {"entity":curves[0], "curves":curves, "sketch":sketch, "spline_data":p}
        elif op == "make_interpolated_spline_redge":
            points_mm = p.get("points") or p.get("interpolation_points") or p.get("control_points") or []
            if len(points_mm) < 2:
                raise ValueError("interpolated spline edge needs at least two points")
            sketch = self._curve_sketch(node, points_mm)
            fit_points = _object_collection([sketch.modelToSketchSpace(_point_mm(point)) for point in points_mm])
            curve = sketch.sketchCurves.sketchFittedSplines.add(fit_points)
        else:
            raise NotImplementedError(op)
        if curve is None:
            raise RuntimeError("Fusion did not create {}".format(op))
        return {"entity": curve, "curves": [curve], "sketch": sketch, "spline_data":p}

    def _emit_face_from_wires(self, node, inputs):
        p = node.get("params") or {}
        wires = [value for value in inputs if isinstance(value, dict)]
        if len(wires)==1 and wires[0].get("profile") and wires[0]["profile"].profileLoops.count==1:
            profile=wires[0]["profile"]
            return {"profile":profile,"sketch":profile.parentSketch}
        curves = [curve for wire in wires for curve in wire.get("curves", [])]
        if not curves:
            raise RuntimeError("face construction needs planar wire curves")
        if len(wires)==1 and wires[0].get("driven_section"):
            section=wires[0]["driven_section"]
            sketch=section["sketch"]
            first=section["curves"][0].startSketchPoint
            last=section["curves"][-1].endSketchPoint
            lines=wires[0]["closing_lines"]
            if (len(lines)==3 and all(c.objectType.endswith("SketchLine") for c in lines)
                    and all(abs(c.worldGeometry.startPoint.z-last.worldGeometry.z)<1e-7 for c in lines)):
                points=[last]+[sketch.sketchPoints.add(sketch.modelToSketchSpace(c.worldGeometry.endPoint))
                               for c in lines[:2]]+[first]
                constraints=sketch.geometricConstraints
                for a,b in zip(points,points[1:]):
                    line=sketch.sketchCurves.sketchLines.addByTwoPoints(a,b)
                    if abs(a.geometry.x-b.geometry.x)<1e-7:
                        constraints.addVertical(line)
                    elif abs(a.geometry.y-b.geometry.y)<1e-7:
                        constraints.addHorizontal(line)
                back=lines[0].endSketchPoint
                sketch.geometricConstraints.addHorizontalPoints(points[1],sketch.project2([back],True)[0])
                profile=self._profile(sketch,{})
                return {"profile":profile,"sketch":sketch,"curves":list(sketch.sketchCurves)}
        if len(curves)==1 and getattr(curves[0],"parentSketch",None):
            sketch = curves[0].parentSketch
            if sketch.profiles.count==1:
                return {"profile":sketch.profiles.item(0),"sketch":sketch,"curves":curves}
        points = []
        for curve in curves:
            evaluator = curve.evaluator if curve.objectType.endswith("BRepEdge") else curve.worldGeometry.evaluator
            _, lo, hi = evaluator.getParameterExtents()
            for t in (lo, (lo+hi)/2, hi):
                ok, point = evaluator.getPointAtParameter(t)
                if ok:
                    points.append([v*10 for v in point.asArray()])
        sketch = self._curve_sketch(node, points)
        projected = sketch.project2(curves, True)
        if not projected:
            raise RuntimeError("Fusion did not project the closed wire into a sketch")
        if sketch.profiles.count == 0:
            raise RuntimeError("projected wire does not form a closed Fusion sketch profile")
        inner_count = int(p.get("inner_wire_count", 0))
        profile = next((sketch.profiles.item(i) for i in range(sketch.profiles.count)
                        if sketch.profiles.item(i).profileLoops.count >= inner_count + 1), None)
        if profile is None:
            raise RuntimeError("projected wire did not produce the expected profile loops")
        return {"profile": profile, "sketch": sketch, "curves": list(projected)}

    def _set_sketch_frame(self, sketch, sketch_id, plane_spec):
        origin = _vec(plane_spec["origin"])
        x_axis = _norm(_vec(plane_spec["x_axis"]))
        y_raw = _vec(plane_spec["y_axis"])
        normal = _norm(_cross(x_axis, y_raw))
        y_axis = _norm(_cross(normal, x_axis))
        if _dot(y_axis, y_raw) < 0:
            y_axis = [-value for value in y_axis]
        base = sketch.modelToSketchSpace(_point_mm(origin))
        x_point = sketch.modelToSketchSpace(_point_mm([origin[i] + x_axis[i] for i in range(3)]))
        y_point = sketch.modelToSketchSpace(_point_mm([origin[i] + y_axis[i] for i in range(3)]))
        self.sketch_frames[sketch_id] = {
            "origin": [base.x, base.y],
            "x_axis": [x_point.x - base.x, x_point.y - base.y],
            "y_axis": [y_point.x - base.x, y_point.y - base.y],
        }

    def _sketch_id(self, sketch):
        for key, value in self.sketches.items():
            if value == sketch:
                return key
        return None

    def _axis_plane(self, axis, coordinate_mm, formula=None):
        coordinate_cm = float(coordinate_mm) / 10.0
        key = (int(axis), round(coordinate_cm, 9), formula)
        if key in self.axis_planes:
            return self.axis_planes[key]
        roots = (self.component.yZConstructionPlane, self.component.xZConstructionPlane,
                 self.component.xYConstructionPlane)
        if not formula and abs(coordinate_cm) < 1e-10:
            return roots[axis]
        plane_input = self.component.constructionPlanes.createInput()
        offset = adsk.core.ValueInput.createByString(formula) if formula else _value_mm(coordinate_mm)
        plane_input.setByOffset(roots[axis], offset)
        plane = self.component.constructionPlanes.add(plane_input)
        plane.isLightBulbOn = False
        plane.name = "SC datum {} {}".format("XYZ"[axis], round(float(coordinate_mm), 6))
        self.axis_planes[key] = plane
        return plane

    def _add_construction_point(self, point):
        key = tuple(round(float(value), 8) for value in point)
        if key in self.construction_points:
            return self.construction_points[key]
        planes = [self._axis_plane(axis, point[axis]) for axis in range(3)]
        construction_points = self.component.constructionPoints
        point_input = construction_points.createInput()
        if not point_input.setByThreePlanes(*planes):
            raise RuntimeError("Fusion rejected construction point at {}".format(point))
        result = construction_points.add(point_input)
        result.isLightBulbOn = False
        self.construction_points[key] = result
        return result

    def _plane_frame(self, plane_spec):
        if isinstance(plane_spec, str):
            frames = {
                "XY": {"origin": [0, 0, 0], "x_axis": [1, 0, 0], "y_axis": [0, 1, 0]},
                "YZ": {"origin": [0, 0, 0], "x_axis": [0, 1, 0], "y_axis": [0, 0, 1]},
                "XZ": {"origin": [0, 0, 0], "x_axis": [1, 0, 0], "y_axis": [0, 0, 1]},
            }
            try:
                return frames[plane_spec.upper()]
            except KeyError as error:
                raise ValueError("unsupported Fusion sketch plane {!r}".format(plane_spec)) from error
        return plane_spec

    def _create_plane(self, plane_spec, origin_refs=None):
        if isinstance(plane_spec, str):
            roots = {
                "XY": self.component.xYConstructionPlane,
                "YZ": self.component.yZConstructionPlane,
                "XZ": self.component.xZConstructionPlane,
            }
            try:
                return roots[plane_spec.upper()]
            except KeyError as error:
                raise ValueError("unsupported Fusion sketch plane {!r}".format(plane_spec)) from error
        plane_spec = self._plane_frame(plane_spec)
        origin = _vec(plane_spec["origin"])
        x_axis = _norm(_vec(plane_spec["x_axis"]))
        y_axis_raw = _vec(plane_spec["y_axis"])
        normal = _norm(_cross(x_axis, y_axis_raw))
        axis = max(range(3), key=lambda i: abs(normal[i]))
        if abs(normal[axis]) > 1 - 1e-13:
            formula = self.expr.render(origin_refs[axis], origin[axis]) if origin_refs else None
            return self._axis_plane(axis, origin[axis], formula)
        if origin_refs and any(ref and abs(c)>1e-10 for ref,c in zip(origin_refs,normal)):
            # The normal component moves the plane. In-plane motion is handled by the sketch.
            base = self._create_plane(dict(origin=[0,0,0], x_axis=x_axis, y_axis=y_axis_raw))
            terms = []
            for c,ref,value in zip(base.geometry.normal.asArray(),origin_refs,origin):
                if abs(c)>1e-10:
                    expr = self.expr.render(ref,value) if ref else literal(value)
                    terms.append(f"({c:.15g} * ({expr}))")
            offset = self.component.constructionPlanes.createInput()
            offset.setByOffset(base, adsk.core.ValueInput.createByString(" + ".join(terms)))
            plane = self.component.constructionPlanes.add(offset)
            plane.isLightBulbOn = False
            return plane
        y_axis = _norm(_cross(normal, x_axis))
        if _dot(y_axis, y_axis_raw) < 0:
            normal = [-value for value in normal]
            y_axis = [-value for value in y_axis]
        p0 = origin
        p1 = [origin[i] + x_axis[i] for i in range(3)]
        p2 = [origin[i] + y_axis[i] for i in range(3)]
        key = tuple(origin + x_axis + y_axis)
        if key in self.fixed_planes:
            return self.fixed_planes[key]
        cp0, cp1, cp2 = (self._add_construction_point(point) for point in (p0, p1, p2))
        plane_input = self.component.constructionPlanes.createInput()
        if not plane_input.setByThreePoints(cp0, cp1, cp2):
            raise RuntimeError("Fusion rejected the three-point construction plane")
        plane = self.component.constructionPlanes.add(plane_input)
        plane.isLightBulbOn = False
        self.fixed_planes[key] = plane
        return plane

    def _profile(self, sketch, params):
        profiles = sketch.profiles
        if profiles.count == 0 and params.get("inner_profiles"):
            sketch.parentComponent.parentDesign.computeAll()
            profiles = sketch.profiles
        if profiles.count == 0:
            if getattr(self, "trace_geometry", False):
                boundary = []
                for curve in sketch.sketchCurves:
                    if curve.isConstruction or not hasattr(curve, "startSketchPoint"):
                        continue
                    endpoints = [point.geometry.asArray() if point else None
                                 for point in (curve.startSketchPoint, curve.endSketchPoint)]
                    endpoint_tokens = [str(point.entityToken) if point else None
                                       for point in (curve.startSketchPoint, curve.endSketchPoint)]
                    samples = []
                    geometry = getattr(curve, "geometry", None)
                    evaluator = getattr(geometry, "evaluator", None)
                    if evaluator:
                        ok, low, high = evaluator.getParameterExtents()
                        if ok:
                            ok, values = evaluator.getStrokes(low, high, 1e-4)
                            if ok:
                                samples = [point.asArray() for point in values]
                    boundary.append((curve.objectType.split("::")[-1], endpoints,
                                     endpoint_tokens, samples))
                self.node_reports.append(dict(id=sketch.name, op="open_profile", boundary_cm=boundary,
                                              message=sketch.errorOrWarningMessage,
                                              circles=sketch.sketchCurves.sketchCircles.count))
            raise RuntimeError("sketch has no closed profile")
        expected = params.get("profile") or params.get("profile_id")
        loops = (params.get("promotion_map") or {}).get("loops", [])
        wanted = set()
        for loop in loops:
            if loop.get("profile") == expected or loop.get("profile_id") == expected:
                wanted.update(edge.get("entity_id") for edge in loop.get("edges", []))
        if expected and (self._sketch_id(sketch), expected) in self.entities:
            entity = self.entities[(self._sketch_id(sketch), expected)]
            wanted.add(expected)
        if wanted:
            token_to_id = self.entity_names
            scored = []
            for index in range(profiles.count):
                profile = profiles.item(index)
                found = set()
                for loop_index in range(profile.profileLoops.count):
                    loop = profile.profileLoops.item(loop_index)
                    for curve_index in range(loop.profileCurves.count):
                        curve = loop.profileCurves.item(curve_index)
                        entity = getattr(curve, "sketchEntity", None)
                        if entity is None:
                            entity = getattr(curve, "entity", None)
                        if entity is not None:
                            found.update(token_to_id.get(str(entity.entityToken), ()))
                scored.append((len(wanted.intersection(found)), index, profile))
            score, _, selected = max(scored, default=(0, 0, profiles.item(0)))
            if score:
                return selected
        return profiles.item(0)

    def _remember(self, sketch_id, entity_id, entity):
        if entity_id is not None:
            key = (sketch_id, str(entity_id))
            self.entities[key] = entity
            try:
                token = str(entity.entityToken)
                self.entity_names.setdefault(token, set()).add(str(entity_id))
            except Exception:
                pass
        return entity

    def _input_results(self, node):
        return [self.values.get(item) for item in node.get("inputs", []) if isinstance(item, str)]

    def _body_from(self, value):
        if isinstance(value, dict):
            return value.get("body") or value.get("feature_body")
        return value

    def _bodies_from(self, value):
        if isinstance(value, dict) and value.get("bodies"):
            return list(value["bodies"])
        body = self._body_from(value)
        return [body] if body is not None else []

    def _emit(self, node):
        op = node.get("op", "")
        p = node.get("params") or {}
        inputs = self._input_results(node)
        if op in native.CURVES:
            return native.analytic_curve(self,node)
        if op in nurbs.EDIT_CURVES:
            return nurbs.curve_edit(self,node,inputs)
        if op in surfaces.NET_OPS:
            return surfaces.planar_net(self,node,inputs)
        if op=="convert_to_bspline_rface" and inputs[0].get("profile"):
            return dict(inputs[0],mapping_note="Planar region retained; no independent spline surface definition")
        if op=="make_cylindrical_surface_rface":
            return {"cylinder":p,"source":node}
        if op=="sew_faces_rshell" and any("cylinder" in v for v in inputs):
            return {"capped":inputs}
        if op == "sew_faces_rshell":
            return surfaces.stitch_profiles(self, node, inputs)
        if op == "make_solid_from_shell_rsolid" and "shell" in inputs[0]:
            shell = inputs[0]["shell"]
            if not shell.isSolid or shell.lumps.count != 1:
                raise ValueError("Stitched shell does not enclose one solid")
            return {"body": shell, "feature": inputs[0]["feature"]}
        if op=="make_solid_from_shell_rsolid" and inputs[0].get("capped"):
            return surfaces.capped_cylinder(self,node,inputs[0]["capped"])
        if op=="make_sweep_multisection_rsolid":
            profiles, path = inputs[:-1], inputs[-1].get("curves",[])
            if len(path)!=1 or not path[0].objectType.endswith("SketchLine") or p.get("binormal"):
                raise NotImplementedError("Multi-section sweep requires a straight guide without twist")
            return self._emit_form_feature(dict(node,op="make_loft_rsolid"),profiles)
        if op in {"make_gordon_surface_rface","make_ruled_surface_rface"}:
            return surfaces.section_patch(self,node,inputs)
        if op == "make_surface_patch_rface" and p["boundary_count"]==1 and not p.get("points") and not p["hole_count"]:
            return self._emit_face_from_wires(node,inputs)
        if op=="trim_surface_rface" and not p["hole_count"] and len(inputs)==2:
            return self._emit_face_from_wires(node,[inputs[1]])
        if op=="make_loft_rshell":
            if len(inputs) == 2 and p.get("ruled") and inputs[1].get("sheet_translation"):
                sides = list(surfaces.ruled_sides(self, node, inputs[0]["curves"], inputs[1]["curves"],
                                                   inputs[1]["sheet_translation"]))
                return dict(sections=inputs, sheets=[s["sheet"] for s in sides])
            sections = []
            for value in inputs:
                if value.get("profile"):
                    sections.append(value["profile"])
                elif value.get("curves"):
                    curves = value["curves"]
                    if all(str(getattr(curve, "objectType", "")).endswith("BRepEdge")
                           for curve in curves):
                        profile = self.component.createBRepEdgeProfile(_object_collection(curves), True)
                        sections.append(profile)
                    else:
                        sections.append(self._emit_face_from_wires(node, [value])["profile"])
                elif value.get("entity"):
                    sections.append(value["entity"])
            if len(sections) != len(inputs) or len(sections) < 2:
                raise ValueError("Surface loft requires every native section")
            feature_input = self.component.features.loftFeatures.createInput(
                adsk.fusion.FeatureOperations.NewBodyFeatureOperation)
            feature_input.isSolid = False
            feature_input.isTangentEdgesMerged = False
            for section in sections:
                feature_input.loftSections.add(section)
            feature = self.component.features.loftFeatures.add(feature_input)
            if feature.bodies.count != 1 or feature.bodies.item(0).isSolid:
                raise ValueError("Surface loft did not return one open native sheet")
            body = feature.bodies.item(0)
            self.bodies[node["node_id"]] = [body]
            return dict(sections=inputs, body=body, bodies=[body], sheet=body, feature=feature)
        if op=="fill_holes_rshell" and inputs[0].get("sections"):
            return {"closed_sections":inputs[0]["sections"]}
        if op=="make_solid_from_shell_rsolid" and inputs[0].get("closed_sections"):
            return self._emit_form_feature(dict(node,op="make_loft_rsolid"),inputs[0]["closed_sections"])
        if op in native.MODIFIERS:
            return native.modifier(self,node,inputs)
        if op=="make_point_rvertex":
            return {"entity":self._add_construction_point([p["x"],p["y"],p["z"]])}
        if op in {"make_2d_cut_rface","make_2d_union_rface","make_2d_intersect_rface"}:
            return {"planar_boolean":op.replace("_2d_","_").replace("_rface","_rsolid"),"profiles":inputs}
        if op in {"project_rsketch","trim_rsketch","extend_rsketch","fillet_corner_rsketch","chamfer_corner_rsketch"}:
            return native.edit_sketch(self,node,inputs)
        if op in {"convert_spline_to_anchors_rsketch","insert_spline_anchor_rsketch","remove_spline_anchor_rsketch"}:
            return {"sketch":self._sketch_for(p),"entity":self.entities[p["sketch_id"],p["spline"]],
                    "mapping_note":"Anchor operations are folded into the solved spline definition"}
        if op == "make_part_rpart":
            bodies = self._resolve_bodies(node,inputs)
            if not bodies:
                raise ValueError("No body in part definition")
            self.bodies[node["node_id"]] = bodies
            return {"body":bodies[0],"bodies":bodies}
        if op in {"make_edge_connector_rconnector","make_face_connector_rconnector","make_vertex_connector_rconnector"}:
            entity = inputs[0]["entities"][0]
            entity.attributes.add("SimpleCADAPI","connector",node["node_id"])
            return {"anchor":entity}
        if op == "make_add_connector_rpart":
            inputs[1]["anchor"].attributes.add("SimpleCADAPI","connectorId",p["connector_id"])
            return inputs[0]
        if op == "make_sketch_rsketch":
            plane_spec = p["plane"]
            refs = (node.get("param_exprs", {}).get("plane") or {}).get("origin")
            rotation = (node.get("param_exprs", {}).get("plane") or {}).get("xy_angle")
            if rotation:
                self.rotations[p["sketch_id"]] = self.user_parameters[rotation["expr_id"]]
            self.plane_refs[p["sketch_id"]] = (self._plane_frame(plane_spec)["origin"], refs)
            plane = next((v["plane"] for v in inputs if v.get("plane")),None)
            if not plane:
                plane = self._create_plane(plane_spec, refs)
            sketch = self.component.sketches.add(plane)
            sketch.name = str(p.get("name") or p.get("sketch_id") or "Sketch")
            self.sketches[p["sketch_id"]] = sketch
            self.planes[p["sketch_id"]] = plane
            self._set_sketch_frame(sketch, p["sketch_id"], self._plane_frame(plane_spec))
            if p["sketch_id"] in self.new_profiles:
                sketch.isComputeDeferred = True
            return {"sketch": sketch, "plane": plane}
        if op in {"add_point_rsketch", "add_line_rsketch", "add_circle_rsketch", "add_arc_rsketch", "add_ellipse_rsketch", "add_bspline_rsketch"}:
            return self._emit_sketch_geometry(node)
        if op in {"make_line_redge", "make_spline_redge", "make_interpolated_spline_redge"}:
            return self._emit_edge_geometry(node)
        if op == "make_helix_redge":
            return self._emit_helix(node)
        if op.startswith("make_constrain_") and op.endswith("_rsketch"):
            return self._emit_constraint(node)
        if op == "make_face_from_sketch_rface":
            sketch = self._finish_sketch(p)
            return {"profile": self._profile(sketch, p), "sketch": sketch, "profile_params": p}
        if op in {"make_face_from_wire_rface", "make_face_from_wires_rface"}:
            return self._emit_face_from_wires(node, inputs)
        if op == "make_wire_from_sketch_rwire":
            sketch = self._finish_sketch(p)
            edges = (p.get("promotion_map") or {}).get("edges",[])
            sid = p.get("sketch_id") or p["sketch"]["sketch_id"]
            curves = ([c for e in edges for c in self.sketch_segments.get(
                          (sid, e["entity_id"]), [self.entities[sid,e["entity_id"]]])] if edges else
                      [c for c in sketch.sketchCurves if not c.isConstruction])
            requested = p.get("profile") or p.get("profile_id")
            loops = (p.get("promotion_map") or {}).get("loops", [])
            has_requested_loop = not requested or any(
                loop.get("profile") == requested or loop.get("profile_id") == requested for loop in loops)
            profile = self._profile(sketch, p) if sketch.profiles.count and has_requested_loop else None
            path = adsk.fusion.Path.create(_object_collection(curves), adsk.fusion.ChainedCurveOptions.noChainedCurves) if curves else None
            if path is not None and path.count != len(curves):
                # A native closed profile can retain the full loop even when
                # Path stops early at the junction of two reversed arcs.
                boundary = ([c.sketchEntity for c in profile.profileLoops.item(0).profileCurves]
                            if profile and profile.profileLoops.count == 1 else [])
                if len(boundary) != len(curves) or any(c not in boundary for c in curves):
                    raise ValueError(f"Fusion path retained {path.count}/{len(curves)} recorded sketch edges")
                path = None
            return {"profile": profile, "sketch": sketch, "curves": curves, "path": path}
        if op == "make_wire_from_edges_rwire":
            shared = self.wire_sketches.get(node["node_id"])
            if shared:
                shared.isComputeDeferred = False
            curves = [curve for value in inputs if isinstance(value, dict) and value.get("entity") is not None
                      for curve in (value.get("curves") or [value["entity"]])]
            if not curves:
                raise RuntimeError("wire input contains no Fusion sketch curves or BRep edges")
            path_input = curves[0] if len(curves) == 1 else _object_collection(curves)
            path = adsk.fusion.Path.create(path_input, adsk.fusion.ChainedCurveOptions.noChainedCurves)
            if path is None:
                raise RuntimeError("Fusion could not create a connected path from {} curve(s)".format(len(curves)))
            result = {"path": path, "curves": curves}
            if shared and shared.profiles.count == 1:
                result.update(profile=shared.profiles.item(0), sketch=shared)
            profile = inputs[0].get("source_profile")
            if profile and all(v.get("source_profile") == profile for v in inputs):
                boundary = [c.sketchEntity for loop in profile.profileLoops for c in loop.profileCurves]
                if len(curves) == len(boundary) and all(c in curves for c in boundary):
                    result.update(profile=profile, sketch=profile.parentSketch)
            if inputs[0].get("driven_section"):
                result.update(driven_section=inputs[0],closing_lines=curves[len(inputs[0]["curves"]):])
            if len(inputs)==1 and inputs[0].get("helix_guide"):
                result["helix_guide"] = inputs[0]["helix_guide"]
                result["helix_start"] = inputs[0]["helix_start"]
                result["helix_end"] = inputs[0]["helix_end"]
            if len(curves)==1 and getattr(curves[0],"parentSketch",None):
                sketch=curves[0].parentSketch
                if sketch.profiles.count==1:
                    result.update(profile=sketch.profiles.item(0),sketch=sketch)
            return result
        if op.startswith("make_select_r"):
            return self._emit_selection(node, inputs)
        if (op == "make_translate_rshape" and len(inputs)==1 and inputs[0].get("profile")
                and node["node_id"] in self.translated_ends and not inputs[0].get("section_transforms")):
            return {"translated_profile":inputs[0]["profile"], "translation":node}
        if op == "make_loft_rsolid" and any("translated_profile" in v for v in inputs):
            if (len(inputs)!=2 or not inputs[0].get("profile")
                    or inputs[0]["profile"] != inputs[1].get("translated_profile")):
                raise NotImplementedError("A translated section must match the loft's starting profile")
            move = inputs[1]["translation"]
            vector = move["params"]["vector"]
            axes = [i for i,value in enumerate(vector) if value]
            if len(axes) != 1:
                raise NotImplementedError("Translated loft requires a single-axis displacement")
            axis = axes[0]
            profile = inputs[0]["profile"]
            normal = profile.parentSketch.transform
            start, end = _point_mm([0,0,0]), _point_mm(vector)
            start.transformBy(normal)
            end.transformBy(normal)
            if math.hypot(end.x-start.x, end.y-start.y) > 1e-7:
                raise NotImplementedError("Loft translation must be normal to the profile")
            ref = move.get("param_exprs",{}).get("vector",[None]*3)[axis]
            formula = self.expr.render(ref,vector[axis],magnitude=True)
            prism = dict(node,op="make_extrude_rsolid",params=dict(direction=vector,distance=abs(vector[axis])),
                         distance_formula=formula)
            return self._emit_extrude(prism,[inputs[0]])
        if op in {"make_extrude_rsolid","make_extrude_taper_rsolid","make_extrude_until_rsolid"}:
            if inputs and inputs[0].get("planar_boolean"):
                planar = inputs[0]
                child_ids = []
                for index,profile in enumerate(planar["profiles"]):
                    key = node["node_id"]+"_"+str(index)
                    self.values[key] = self._emit_extrude(dict(node,node_id=key),[profile])
                    child_ids.append(key)
                combine = dict(node,op=planar["planar_boolean"],inputs=child_ids,params={})
                return self._emit_combine(combine,self._input_results(combine))
            return self._emit_extrude(node, inputs)
        if op in {"make_box_rsolid", "make_cylinder_rsolid"}:
            return self._emit_primitive_extrusion(node)
        if op == "make_cone_rsolid":
            return self._emit_cone(node)
        if op == "make_sphere_rsolid":
            return self._emit_sphere(node)
        if op in {"make_cut_rsolid", "make_union_rsolid", "make_intersect_rsolid"}:
            return self._emit_combine(node, inputs)
        if op in {"make_cut_rsolid_list","make_boolean_rsolidlist"}:
            alias = {"cut":"make_cut_rsolid","union":"make_union_rsolid","intersect":"make_intersect_rsolid"}
            return self._emit_combine(dict(node,op=alias[p.get("operation","cut")]), inputs)
        if op == "make_twisted_sweep_rsolid":
            return self._emit_twisted_sweep(node, inputs)
        if op in {"make_revolve_rsolid", "make_loft_rsolid", "make_sweep_rsolid"}:
            return self._emit_form_feature(node, inputs)
        if op in {"make_fillet_rsolid", "make_chamfer_rsolid"}:
            return self._emit_edge_feature(node, inputs)
        if op in {"make_translate_rshape", "make_rotate_rshape", "make_mirror_rshape"}:
            return self._emit_transform(node, inputs)
        if op in {"make_linear_pattern_rsolidlist", "make_radial_pattern_rsolidlist"}:
            return self._emit_pattern(node, inputs)
        if op in {"apply_tag_rselection", "resolve_rselection"}:
            return self._emit_tag(node, inputs)
        # Non-solid references that don't alter B-Rep are carried to downstream
        # feature handlers, which resolve them from graph node IDs.
        if op.startswith("make_workplane") and op.endswith("_rworkplane"):
            return self._emit_workplane(node, inputs)
        raise NotImplementedError("No Fusion graph handler for {}".format(op))

    def _emit_sketch_geometry(self, node):
        p = node.get("params") or {}
        sketch = self._sketch_for(p)
        sketch_id = p["sketch_id"]
        op = node["op"]
        curves = sketch.sketchCurves
        entity_id = p.get("entity_id", p.get("point_id"))
        solved = self.solved.get(sketch_id, {}).get(entity_id, {})
        if op == "add_point_rsketch":
            self.point_nodes[sketch_id, entity_id] = node
            point = sketch.sketchPoints.add(self._point_in_sketch(sketch, solved.get("point", [p["x"], p["y"]]), sketch_id))
            if sketch_id in self.rotations or sketch_id in self.coordinate_sketches:
                self._locate_point(sketch, sketch_id, point,node)
                self.located.add((sketch_id,entity_id))
            return {"entity": self._remember(sketch_id, entity_id, point), "sketch": sketch}
        if op == "add_line_rsketch":
            start = self._point_in_sketch(sketch, p["start"], sketch_id)
            end = self._point_in_sketch(sketch, p["end"], sketch_id)
            line = curves.sketchLines.addByTwoPoints(start, end)
            if p.get("construction") or (sketch_id, entity_id) in self.guide_curves:
                line.isConstruction = True
            return {"entity": self._remember(sketch_id, entity_id, line), "sketch": sketch}
        if op == "add_circle_rsketch":
            if node.get("param_exprs", {}).get("radius"):
                self.circle_nodes[sketch_id, entity_id] = node
            center = self._point_in_sketch(sketch, p["center"], sketch_id)
            circle = curves.sketchCircles.addByCenterRadius(center, float(solved.get("radius",p["radius"])) / 10.0)
            if p.get("construction") or (sketch_id, entity_id) in self.guide_curves:
                circle.isConstruction = True
            return {"entity": self._remember(sketch_id, entity_id, circle), "sketch": sketch}
        if op == "add_arc_rsketch":
            start_entity = self._point_in_sketch(sketch, p.get("start", p.get("start_point")), sketch_id)
            end_entity = self._point_in_sketch(sketch, p.get("end", p.get("end_point")), sketch_id)
            center_entity = self._point_in_sketch(sketch, p.get("center", p.get("center_point")), sketch_id)
            start = start_entity.geometry if hasattr(start_entity, "geometry") else start_entity
            end = end_entity.geometry if hasattr(end_entity, "geometry") else end_entity
            center = center_entity.geometry if hasattr(center_entity, "geometry") else center_entity
            sx, sy, ex, ey, cx, cy = start.x, start.y, end.x, end.y, center.x, center.y
            a0, a1 = math.atan2(sy - cy, sx - cx), math.atan2(ey - cy, ex - cx)
            sweep = (a1 - a0) % (2 * math.pi)
            u, v = (self.sketch_frames[sketch_id][axis] for axis in ("x_axis", "y_axis"))
            reflected = u[0]*v[1] < u[1]*v[0]
            if "sweep" in solved:
                sweep = float(solved["sweep"]) * (-1 if reflected else 1)
            elif bool(p.get("clockwise") or p.get("is_clockwise")) != reflected:
                sweep = sweep - 2 * math.pi
            mid = adsk.core.Point3D.create(cx + math.cos(a0 + sweep / 2) * math.hypot(sx - cx, sy - cy),
                                           cy + math.sin(a0 + sweep / 2) * math.hypot(sx - cx, sy - cy), 0)
            if abs(sweep) < .02:
                # With a very small sagitta Fusion treats the three points as collinear.
                arc = curves.sketchArcs.addByCenterStartSweep(center_entity, start_entity, sweep)
                if hasattr(end_entity, "geometry"):
                    opposite = min((arc.startSketchPoint, arc.endSketchPoint),
                                   key=lambda pt: pt.geometry.distanceTo(end))
                    if opposite != end_entity:
                        self._add_constraint_or_implied(node, "coincident", [opposite, end_entity], p,
                            lambda: sketch.geometricConstraints.addCoincident(opposite, end_entity))
            else:
                arc = curves.sketchArcs.addByThreePoints(start_entity, mid, end_entity)
                # Three-point arcs retain the end points but lose the source centre reference.
                if ((sketch_id,entity_id) in self.radius_constraints and hasattr(center_entity,"geometry")
                        and not (arc.startSketchPoint.isFullyConstrained and arc.endSketchPoint.isFullyConstrained)
                        and arc.centerSketchPoint!=center_entity
                        and arc.centerSketchPoint.geometry.distanceTo(center)<1e-7):
                    self._add_constraint_or_implied(node, "coincident", [arc.centerSketchPoint, center_entity], p,
                        lambda: sketch.geometricConstraints.addCoincident(arc.centerSketchPoint, center_entity))
            if p.get("construction") or (sketch_id, entity_id) in self.guide_curves:
                arc.isConstruction = True
            self.arc_ends[sketch_id, entity_id] = {"start": start_entity, "end": end_entity}
            return {"entity": self._remember(sketch_id, entity_id, arc), "sketch": sketch}
        if op == "add_ellipse_rsketch":
            center = self._point_in_sketch(sketch, p["center"], sketch_id)
            major = self._point_in_sketch(sketch, p["major_point"], sketch_id)
            minor = self._point_in_sketch(sketch, p["minor_point"], sketch_id)
            ellipse = curves.sketchEllipses.add(center, getattr(major,"geometry",major), getattr(minor,"geometry",minor))
            return {"entity": self._remember(sketch_id, entity_id, ellipse), "sketch": sketch}
        if op == "add_bspline_rsketch":
            # Constrain independent points before connecting a long spline chain.
            if sketch_id in self.point_dimensions:
                for dim in self.point_dimensions.pop(sketch_id):
                    if all((sketch_id, name) in self.point_nodes for name in dim["params"]["targets"]):
                        self.early_dimensions[dim["node_id"]] = self._emit_constraint(dim)
                self._bind_dimensions(sketch_id)
            if solved.get("control_points"):
                p = dict(p,**solved)
            elif (sketch_id,entity_id) in self.anchor_edits:
                raise ValueError("Edited spline is missing the solved control points")
            controls = [self._point_in_sketch(sketch, point, sketch_id) for point in p.get("control_points", [])]
            controls = [getattr(pt, "geometry", pt) for pt in controls]
            degree = int(p.get("degree", 3))
            knots = list(map(float, p.get("knots") or []))
            multiplicities = p.get("multiplicities")
            if multiplicities and knots and len(knots) != len(controls) + degree + 1:
                expanded = []
                for knot, count in zip(knots, multiplicities):
                    expanded.extend([float(knot)] * int(count))
                knots = expanded
            weights = list(map(float, p.get("weights") or []))
            periodic = bool(p.get("periodic", False))
            endpoints = [(sketch_id,p.get(k)) for k in ("start","end")]
            repeated = (not periodic and not weights and degree > 2 and len(controls) >= degree+1
                        and (controls[0].distanceTo(controls[1]) < 1e-12
                             or controls[-1].distanceTo(controls[-2]) < 1e-12))
            point_refs=node["params"].get("control_points",[])
            if (node.get("pole_formulas") and degree in (2,3,5) and not weights and not periodic
                    and len(knots)==len(controls)+degree+1
                    and not repeated and nurbs.stable_end_spans(knots)
                    and knots.count(knots[0])==knots.count(knots[-1])==degree+1
                    and all(key in self.point_nodes for key in endpoints)
                    and all(a.distanceTo(self._point_in_sketch(sketch,b,sketch_id))<1e-7
                            for a,b in zip(controls,point_refs))):
                spans=nurbs.driven_spans(self,sketch,sketch_id,controls,knots,degree,
                                         node["pole_formulas"],*(self.entities[key] for key in endpoints))
                self.spline_points[sketch_id,entity_id]=endpoints
                return {"entity":self._remember(sketch_id,entity_id,spans[0]),"curves":spans,"sketch":sketch}
            if node.get("scaled_by") and all(key in self.point_nodes for key in endpoints):
                key=node["scaled_by"]
                datum=self.expr.nodes[key]["default"]
                middle=(sketch_id,entity_id+"_control")
                self.entities[middle]=sketch.sketchPoints.add(controls[1])
                refs={}
                for field,value in zip(("x","y"),point_refs[1]):
                    factor=middle[1]+field+"_ratio"
                    product=middle[1]+field+"_value"
                    self.expr.nodes[factor]=dict(kind="const",value=value/datum)
                    self.expr.nodes[product]=dict(kind="expr",op="mul",args=[key,factor])
                    refs[field]=dict(expr_id=product)
                self.point_nodes[middle]=dict(params=dict(zip(("x","y"),point_refs[1])),param_exprs=refs)
                point_refs=[dict(point_id=k[1]) for k in (endpoints[0],middle,endpoints[1])]
            if (degree==2 and len(controls)==len(weights)==len(point_refs)==3 and min(weights)>0
                    and not periodic and len(set(knots))==2
                    and all(isinstance(pt,dict) and (sketch_id,pt.get("point_id")) in self.point_nodes for pt in point_refs)):
                keys=[(sketch_id,pt["point_id"]) for pt in point_refs]
                a,apex,b=[self.entities[k] for k in keys]
                # A rational quadratic's tangent intersection is the conic apex.
                rho=weights[1]/(weights[1]+math.sqrt(weights[0]*weights[2]))
                conic=curves.sketchConicCurves.add(a,b,apex,rho)
                self.spline_points[sketch_id,entity_id]=keys
                return {"entity":self._remember(sketch_id,entity_id,conic),"curves":[conic],"sketch":sketch}
            if (degree in (2,3,5) and len(controls)==degree+1 and not weights and not periodic
                    and len(set(knots))<=2 and len(point_refs)==len(controls)
                    and all(isinstance(pt,dict) and (sketch_id,pt.get("point_id")) in self.point_nodes for pt in point_refs)):
                keys=[(sketch_id,pt["point_id"]) for pt in point_refs]
                native=[self.entities[k] for k in keys]
                if (all(a.geometry.distanceTo(b)<1e-5 for a,b in zip(native,controls))
                        and (degree!=2 or min(controls[1].distanceTo(p) for p in (controls[0],controls[-1]))>1e-4)):
                    if degree==2:
                        native=nurbs.quadratic_as_cubic(self,sketch,sketch_id,keys,native)
                        degree=3
                    degree_type=(adsk.fusion.SplineDegrees.SplineDegreeThree if degree==3
                                 else adsk.fusion.SplineDegrees.SplineDegreeFive)
                    spline=nurbs.linked_spline(sketch,native,degree_type)
                    self.spline_points[sketch_id,entity_id]=keys
                    return {"entity":self._remember(sketch_id,entity_id,spline),"curves":[spline],"sketch":sketch}
            if (degree in (3,5) and not weights and not periodic and len(knots)==len(controls)+degree+1
                    and knots.count(knots[0])==knots.count(knots[-1])==degree+1
                    and max(Counter(knots[degree+1:-degree-1]).values(),default=0)<=degree
                    and not repeated and nurbs.stable_end_spans(knots)
                    and endpoints[0]!=endpoints[1] and all(key in self.point_nodes for key in endpoints)
                    and any(self.point_nodes[key].get("param_exprs") and key not in self.located for key in endpoints)):
                spans=nurbs.editable_ends(sketch,controls,knots,degree,*(self.entities[key] for key in endpoints))
                self.spline_points[sketch_id,entity_id] = endpoints
                return {"entity": self._remember(sketch_id,entity_id,spans[0]), "curves":spans,"sketch":sketch}
            # Fusion's control-point spline API only accepts degree 3 or 5 and
            # generates its own knots. Keep explicit source NURBS data exact in
            # a native fixed spline, which remains replaceable through the API.
            if weights or knots or degree not in (3, 5) or periodic:
                if periodic:
                    controls, knots, weights = nurbs.closed_period(controls, degree, knots, weights)
                    periodic = False
                elif not knots:
                    end = len(controls) - degree
                    knots = [0.] * degree + list(range(end + 1)) + [float(end)] * degree
                if repeated and knots.count(knots[0]) == knots.count(knots[-1]) == degree + 1:
                    for end, near, inner in ((0,1,2), (-1,-2,-3)):
                        if controls[end].distanceTo(controls[near]) > 1e-12:
                            continue
                        tangent = controls[end].vectorTo(controls[inner])
                        if not tangent.normalize():
                            continue
                        # A repeated end pole makes the derivative zero. Keep
                        # the endpoint fixed and perturb just one pole by 10 nm.
                        tangent.scaleBy(1e-6)
                        controls[near] = controls[end].copy()
                        controls[near].translateBy(tangent)
                        self.constraint_fallbacks.append(dict(node_id=node["node_id"], op=op,
                            reason="Repeated spline end pole", pole=near, displacement_mm=1e-5))
                curve = (adsk.core.NurbsCurve3D.createRational(controls, degree, knots, weights, periodic)
                         if weights else adsk.core.NurbsCurve3D.createNonRational(controls, degree, knots, periodic))
                spline = curves.sketchFixedSplines.addByNurbsCurve(curve)
            else:
                spline_degree = (adsk.fusion.SplineDegrees.SplineDegreeThree if degree == 3
                                 else adsk.fusion.SplineDegrees.SplineDegreeFive)
                spline = curves.sketchControlPointSplines.add(controls, spline_degree)
            # A SimpleCADAPI spline may explicitly share endpoint identifiers
            # with adjacent sketch edges. Fixed NURBS splines create their own
            # endpoint objects in Fusion, so bind those endpoints to the
            # recorded sketch points to recover the intended closed profile.
            for endpoint_key in ("start","end"):
                target_id = p.get(endpoint_key)
                target = self.entities.get((sketch_id, str(target_id))) if target_id else None
                if target is None or p.get("start")==p.get("end") or controls[0].distanceTo(controls[-1])<1e-9:
                    continue
                endpoint = getattr(spline,endpoint_key+"SketchPoint")
                if endpoint is not None and endpoint != target:
                    try:
                        sketch.geometricConstraints.addCoincident(endpoint, target)
                    except Exception:
                        pass
            return {"entity": self._remember(sketch_id, entity_id, spline), "sketch": sketch}
        raise NotImplementedError(op)

    def _constraint_targets(self, sketch, params):
        sketch_id = params.get("sketch_id") or self._sketch_id(sketch)
        resolved = []
        for target in params.get("targets", []):
            key = str(target)
            entity = self.entities.get((sketch_id, key))
            if entity is None and "." in key:
                entity_id, subentity = key.rsplit(".", 1)
                parent = self.entities.get((sketch_id, entity_id))
                endpoint = {"start": "startSketchPoint", "end": "endSketchPoint"}.get(subentity)
                if parent is not None and endpoint:
                    entity = getattr(parent, endpoint, None)
            resolved.append(entity)
        return resolved

    def _constraint_already_satisfied(self, kind, targets, params):
        tolerance = 1e-8

        def point(entity):
            value = entity.geometry if hasattr(entity, "geometry") else entity
            return float(value.x), float(value.y)

        def endpoints(entity):
            return point(entity.startSketchPoint), point(entity.endSketchPoint)

        def vector(entity):
            a, b = endpoints(entity)
            return b[0] - a[0], b[1] - a[1]

        def length(entity):
            dx, dy = vector(entity)
            return math.hypot(dx, dy)

        if kind == "horizontal":
            a, b = endpoints(targets[0])
            return abs(a[1] - b[1]) <= tolerance
        if kind == "vertical":
            a, b = endpoints(targets[0])
            return abs(a[0] - b[0]) <= tolerance
        if kind == "point_on":
            value = point(targets[0])
            curve = targets[1]
            if not hasattr(curve, "startSketchPoint"):
                return False
            a, b = endpoints(curve)
            dx, dy = b[0] - a[0], b[1] - a[1]
            px, py = value[0] - a[0], value[1] - a[1]
            cross = px * dy - py * dx
            dot = px * dx + py * dy
            return (abs(cross) <= tolerance * max(1.0, math.hypot(dx, dy))
                    and -tolerance <= dot <= dx * dx + dy * dy + tolerance)
        if kind in {"horizontal_points", "vertical_points", "coincident"}:
            a, b = point(targets[0]), point(targets[1])
            if kind == "horizontal_points":
                return abs(a[1] - b[1]) <= tolerance
            if kind == "vertical_points":
                return abs(a[0] - b[0]) <= tolerance
            if kind == "coincident":
                return math.dist(a, b) <= tolerance
            curve = targets[1]
            if hasattr(curve, "startSketchPoint"):
                c, d = endpoints(curve)
                cross = (b[0] - a[0]) * (d[1] - c[1]) - (b[1] - a[1]) * (d[0] - c[0])
                return abs(cross) <= tolerance * max(1.0, math.dist(c, d))
            return False
        if kind == "parallel" or kind == "perpendicular":
            a, b = vector(targets[0]), vector(targets[1])
            product = a[0] * b[0] + a[1] * b[1]
            cross = a[0] * b[1] - a[1] * b[0]
            scale = max(1.0, math.hypot(*a) * math.hypot(*b))
            return abs(cross if kind == "parallel" else product) <= tolerance * scale
        if kind == "equal_length":
            return abs(length(targets[0]) - length(targets[1])) <= tolerance
        if kind == "equal_radius":
            a = float(targets[0].geometry.radius)
            b = float(targets[1].geometry.radius)
            return abs(a - b) <= tolerance
        if kind == "concentric":
            return math.dist(point(targets[0].centerSketchPoint), point(targets[1].centerSketchPoint)) <= tolerance
        if kind == "midpoint":
            value, (a, b) = point(targets[0]), endpoints(targets[1])
            return math.dist(value, ((a[0] + b[0]) / 2.0, (a[1] + b[1]) / 2.0)) <= tolerance
        if kind == "symmetric" and len(targets) >= 3:
            a, b = point(targets[0]), point(targets[1])
            axis_a, axis_b = endpoints(targets[2])
            dx, dy = axis_b[0] - axis_a[0], axis_b[1] - axis_a[1]
            norm2 = dx * dx + dy * dy
            if norm2 <= tolerance * tolerance:
                return False
            projection = ((a[0] - axis_a[0]) * dx + (a[1] - axis_a[1]) * dy) / norm2
            reflected = (2.0 * (axis_a[0] + projection * dx) - a[0],
                         2.0 * (axis_a[1] + projection * dy) - a[1])
            return math.dist(reflected, b) <= tolerance
        if kind == "tangent":
            first, second = targets[:2]
            def end_tangent(entity):
                if entity.objectType.endswith("Spline"):
                    ev = entity.geometry.evaluator
                    ok, low, high = ev.getParameterExtents()
                    if ok:
                        for name, t in (("start", low), ("end", high)):
                            on_curve, pt = ev.getPointAtParameter(t)
                            valid, tangent = ev.getTangent(t)
                            if on_curve and valid:
                                yield name, (pt.x, pt.y), (tangent.x, tangent.y)
                    return
                candidates = [("start", point(entity.startSketchPoint)), ("end", point(entity.endSketchPoint))]
                center = getattr(entity, "centerSketchPoint", None)
                if center is not None:
                    cx, cy = point(center)
                    for name, (x, y) in candidates:
                        tangent = (-(y - cy), x - cx)
                        yield name, (x, y), tangent
                else:
                    dx, dy = vector(entity)
                    for name, (x, y) in candidates:
                        yield name, (x, y), (dx, dy)

            # Fusion may reverse arcs, so test the common endpoint geometrically.
            first_ends = list(end_tangent(first))
            second_ends = list(end_tangent(second))
            for _, a, ta in first_ends:
                for _, b, tb in second_ends:
                    if math.dist(a, b) > tolerance:
                        continue
                    cross = ta[0] * tb[1] - ta[1] * tb[0]
                    if abs(cross) <= tolerance * max(1.0, math.hypot(*ta) * math.hypot(*tb)):
                        return True
            return False
        return False

    def _add_constraint_or_implied(self, node, kind, targets, params, create):
        try:
            result = create()
        except RuntimeError:
            if not self._constraint_already_satisfied(kind, targets, params):
                raise
            result = targets[0]
            self.constraint_fallbacks.append({
                "node_id": node.get("node_id"), "op": node.get("op"),
                "reason": "Fusion rejected a redundant relation that is already satisfied by the current sketch geometry.",
                "relation": "implied_by_geometry",
            })
        return result

    def _guide(self, sketch, sid, axis):
        key = (sid, axis)
        if key not in self.guides:
            u = self.sketch_frames[sid][axis+"_axis"]
            line = sketch.sketchCurves.sketchLines.addByTwoPoints(adsk.core.Point3D.create(0,0,0),
                adsk.core.Point3D.create(u[0]*10,u[1]*10,0))
            line.isConstruction = True
            line.isFixed = True
            self.guides[key] = line
        return self.guides[key]

    def _project_dimension(self, sketch, sid, axis, a, b, node):
        u = self.sketch_frames[sid][axis+"_axis"]
        d = (b.geometry.x-a.geometry.x)*u[0]*10 + (b.geometry.y-a.geometry.y)*u[1]*10
        guide = self._guide(sketch,sid,axis)
        if abs(d) < 1e-9:
            perp = sketch.sketchCurves.sketchLines.addByTwoPoints(a,b)
            perp.isConstruction = True
            return self._add_constraint_or_implied(node, "perpendicular", [perp, guide], node["params"],
                lambda: sketch.geometricConstraints.addPerpendicular(perp, guide))
        tip = adsk.core.Point3D.create(a.geometry.x + d*u[0]*10, a.geometry.y + d*u[1]*10,0)
        if tip.distanceTo(b.geometry)<1e-8:
            dim_end = b
        else:
            projected = sketch.sketchCurves.sketchLines.addByTwoPoints(a,tip)
            projected.isConstruction = True
            dim_end = projected.endSketchPoint
            cross = sketch.sketchCurves.sketchLines.addByTwoPoints(dim_end,b)
            cross.isConstruction = True
            sketch.geometricConstraints.addParallel(projected, guide)
            sketch.geometricConstraints.addPerpendicular(cross, guide)
        return self._emit_dimension(sketch,"distance",[a,dim_end],node["params"],node)

    def _emit_constraint(self, node):
        if node["node_id"] in self.early_dimensions:
            return self.early_dimensions.pop(node["node_id"])
        p = node.get("params") or {}
        sketch = self._sketch_for(p)
        targets = self._constraint_targets(sketch, p)
        if any(target is None for target in targets):
            raise KeyError("constraint target not found: {}".format(p.get("targets")))
        kind = p.get("kind") or node["op"].removeprefix("make_constrain_").removesuffix("_rsketch")
        kind = {"points_horizontal":"horizontal_points","points_vertical":"vertical_points","mirror":"symmetric"}.get(kind,kind)
        u = self.sketch_frames[p["sketch_id"]]["x_axis"]
        if abs(u[0]) < 1e-9:
            kind = {"horizontal":"vertical","vertical":"horizontal",
                    "horizontal_points":"vertical_points","vertical_points":"horizontal_points",
                    "distance_x":"distance_y","distance_y":"distance_x"}.get(kind,kind)
        constraints = sketch.geometricConstraints
        oblique = min(abs(u[0]),abs(u[1])) > 1e-9
        if p["sketch_id"] in self.rotations and all(t.isFullyConstrained for t in targets):
            self.constraint_fallbacks.append(dict(node_id=node["node_id"],op=node["op"],
                                                  reason="XY coordinates driven by the source rotation formula"))
            return {"constraint":targets[0],"sketch":sketch}
        if oblique and kind in {"horizontal","vertical"}:
            guide = self._guide(sketch,p["sketch_id"],"x" if kind=="horizontal" else "y")
            result = self._add_constraint_or_implied(node, "parallel", [targets[0],guide],p,
                lambda: constraints.addParallel(targets[0],guide))
        elif oblique and kind in {"distance_x","distance_y"}:
            a,b = [self._dimension_point(t) for t in targets[:2]]
            result = self._project_dimension(sketch,p["sketch_id"],kind[-1],a,b,node)
        elif kind == "fix":
            target = targets[0]
            source = self.point_nodes.get((p["sketch_id"], p["targets"][0]))
            ends = self.spline_points.get((p["sketch_id"],p["targets"][0]))
            if ends:
                for key in ends:
                    if key not in self.located:
                        self._locate_point(sketch,key[0],self.entities[key],self.point_nodes[key])
                        self.located.add(key)
            elif source and (p["sketch_id"],p["targets"][0]) in self.located:
                return {"constraint":target,"sketch":sketch}
            elif source:
                self.located.add((p["sketch_id"],p["targets"][0]))
                self._locate_point(sketch, p["sketch_id"], target, source)
            elif not target.objectType.endswith("SketchFixedSpline") and not target.isFixed:
                target.isFixed = True
            result = target
        elif kind=="collinear":
            result = constraints.addCollinear(*targets)
        elif kind=="normal":
            line, circle = targets
            result = constraints.addCoincident(circle.centerSketchPoint, line)
        elif kind=="midpoint_points":
            mid, a, b = targets
            line=next((line for line in sketch.sketchCurves.sketchLines
                       if (line.startSketchPoint==a and line.endSketchPoint==b)
                       or (line.startSketchPoint==b and line.endSketchPoint==a)),None)
            if line is None:
                line=sketch.sketchCurves.sketchLines.addByTwoPoints(a,b)
                line.isConstruction=True
            result=constraints.addMidPoint(mid,line)
        elif kind=="line_distance":
            result=self._create_dimension(node,"value",lambda driving:sketch.sketchDimensions.addOffsetDimension(
                targets[0],targets[1],adsk.core.Point3D.create(0.2,0.2,0),driving))
        elif kind == "horizontal":
            result = self._add_constraint_or_implied(node, kind, targets, p,
                                                      lambda: constraints.addHorizontal(targets[0]))
        elif kind == "vertical":
            result = self._add_constraint_or_implied(node, kind, targets, p,
                                                      lambda: constraints.addVertical(targets[0]))
        elif kind == "horizontal_points":
            result = self._add_constraint_or_implied(node, kind, targets, p,
                lambda: constraints.addHorizontalPoints(targets[0], targets[1]))
        elif kind == "vertical_points":
            result = self._add_constraint_or_implied(node, kind, targets, p,
                lambda: constraints.addVerticalPoints(targets[0], targets[1]))
        elif kind == "parallel":
            result = self._add_constraint_or_implied(node, kind, targets, p,
                lambda: constraints.addParallel(targets[0], targets[1]))
        elif kind == "perpendicular":
            result = self._add_constraint_or_implied(node, kind, targets, p,
                lambda: constraints.addPerpendicular(targets[0], targets[1]))
        elif kind == "tangent":
            for index, key in enumerate(("at_a", "at_b")):
                ends = self.arc_ends.get((p["sketch_id"], p["targets"][index]), {})
                point = ends.get((p.get("metadata") or {}).get(key))
                arc, line = targets[index], targets[1-index]
                if not point or not line.objectType.endswith("SketchLine"):
                    continue
                if min(point.geometry.distanceTo(q.geometry) for q in
                       (line.startSketchPoint, line.endSketchPoint)) < 1e-7:
                    continue
                # Endpoint tangency specifies direction without closing the gap.
                radius = sketch.sketchCurves.sketchLines.addByTwoPoints(arc.centerSketchPoint, point)
                radius.isConstruction = True
                result = self._add_constraint_or_implied(node, "perpendicular", [radius,line], p,
                    lambda: constraints.addPerpendicular(radius, line))
                break
            else:
                result = self._add_constraint_or_implied(node, kind, targets, p,
                    lambda: constraints.addTangent(targets[0], targets[1]))
        elif kind == "equal_length" or kind == "equal_radius":
            result = self._add_constraint_or_implied(node, kind, targets, p,
                lambda: constraints.addEqual(targets[0], targets[1]))
        elif kind == "concentric":
            result = self._add_constraint_or_implied(node, kind, targets, p,
                lambda: constraints.addConcentric(targets[0], targets[1]))
        elif kind == "midpoint":
            result = self._add_constraint_or_implied(node, kind, targets, p,
                lambda: constraints.addMidPoint(targets[0], targets[1]))
        elif kind == "symmetric":
            axis = targets[2] if len(targets) > 2 else self.entities.get(
                (p.get("sketch_id"), str(p.get("axis"))))
            symmetric_targets = [targets[0], targets[1], axis]
            result = self._add_constraint_or_implied(node, kind, symmetric_targets, p,
                lambda: constraints.addSymmetry(*symmetric_targets))
        elif kind in {"coincident", "point_on"}:
            # In Fusion, addCoincident(point, curve) places the point on that
            # curve. SimpleCADAPI's point_on relation uses this same native API.
            result = self._add_constraint_or_implied(node, kind, targets, p,
                lambda: constraints.addCoincident(targets[0], targets[1]))
        elif kind in {"length", "distance", "distance_x", "distance_y", "radius", "diameter", "major_radius", "minor_radius", "angle"}:
            result = self._emit_dimension(sketch, kind, targets, p, node)
            if kind in {"radius","diameter"}:
                # A free centre does not imply a free radius. Respect explicit reference dimensions too.
                self.circle_nodes.pop((p["sketch_id"],p["targets"][0]),None)
        else:
            raise NotImplementedError("Fusion sketch constraint {}".format(kind))
        if result is None:
            raise RuntimeError("Fusion constraint API returned no constraint")
        return {"constraint": result, "sketch": sketch}

    def _emit_dimension(self, sketch, kind, targets, params, node):
        dims = sketch.sketchDimensions
        value = float(params.get("value", 0.0))
        text_point = adsk.core.Point3D.create(0.2, 0.2, 0.0)
        if kind == "length":
            line = targets[0]
            p1, p2 = line.startSketchPoint.geometry, line.endSketchPoint.geometry
            pos = adsk.core.Point3D.create((p1.x + p2.x) / 2, (p1.y + p2.y) / 2 + 0.1, 0)
            return self._create_dimension(node, "value", lambda driving: dims.addDistanceDimension(
                line.startSketchPoint, line.endSketchPoint,
                adsk.fusion.DimensionOrientations.AlignedDimensionOrientation, pos, driving))
        if kind in {"distance", "distance_x", "distance_y"}:
            a, b = (self._dimension_point(target) for target in targets[:2])
            pa, pb = a.geometry, b.geometry
            orientation = adsk.fusion.DimensionOrientations.AlignedDimensionOrientation
            if kind == "distance_x":
                orientation = adsk.fusion.DimensionOrientations.HorizontalDimensionOrientation
            elif kind == "distance_y":
                orientation = adsk.fusion.DimensionOrientations.VerticalDimensionOrientation
            pos = adsk.core.Point3D.create((pa.x + pb.x) / 2, (pa.y + pb.y) / 2 + 0.1, 0)
            return self._create_dimension(node, "value", lambda driving: dims.addDistanceDimension(a, b, orientation, pos, driving))
        if kind == "radius":
            center = targets[0].centerSketchPoint.geometry
            radius = float(targets[0].geometry.radius)
            text_point = adsk.core.Point3D.create(center.x + radius * 1.5, center.y + radius * 1.5, 0.0)
            return self._create_dimension(node, "value", lambda driving: dims.addRadialDimension(targets[0], text_point, driving))
        if kind == "diameter":
            center = targets[0].centerSketchPoint.geometry
            radius = float(targets[0].geometry.radius)
            text_point = adsk.core.Point3D.create(center.x + radius * 1.5, center.y + radius * 1.5, 0.0)
            return self._create_dimension(node, "value", lambda driving: dims.addDiameterDimension(targets[0], text_point, driving))
        if kind in {"major_radius", "minor_radius"}:
            center = targets[0].centerSketchPoint.geometry
            text_point = adsk.core.Point3D.create(center.x + 1.0, center.y + 1.0, 0.0)
            if kind == "major_radius":
                return self._create_dimension(node, "value", lambda driving: dims.addEllipseMajorRadiusDimension(targets[0], text_point, driving))
            return self._create_dimension(node, "value", lambda driving: dims.addEllipseMinorRadiusDimension(targets[0], text_point, driving))
        if kind == "angle":
            a, b = targets[:2]
            xy = _angle_label(a.startSketchPoint.geometry, a.endSketchPoint.geometry,
                              b.startSketchPoint.geometry, b.endSketchPoint.geometry, value)
            text_point = adsk.core.Point3D.create(*xy, 0)
            return self._create_dimension(node, "value", lambda driving: dims.addAngularDimension(targets[0], targets[1], text_point, driving))
        raise NotImplementedError(kind)

    def _parallel_sweep(self, node, profile, start, direction):
        p = node["params"]
        end = [x+d*p["distance"] for x,d in zip(start,direction)]
        rail = self._curve_sketch(node,[start,end])
        a,b = [rail.modelToSketchSpace(_point_mm(pt)) for pt in (start,end)]
        line = rail.sketchCurves.sketchLines.addByTwoPoints(a,b)
        line.startSketchPoint.isFixed = True
        dim = rail.sketchDimensions.addDistanceDimension(
            line.startSketchPoint, line.endSketchPoint,
            adsk.fusion.DimensionOrientations.AlignedDimensionOrientation,
            adsk.core.Point3D.create(b.x+.2,b.y+.2,0))
        self._link_dimension_parameter(node,"distance",dim)
        path = adsk.fusion.Path.create(line,adsk.fusion.ChainedCurveOptions.noChainedCurves)
        sweeps = self.component.features.sweepFeatures
        spec = sweeps.createInput(profile,path,adsk.fusion.FeatureOperations.NewBodyFeatureOperation)
        spec.orientation = adsk.fusion.SweepOrientationTypes.ParallelOrientationType
        feature = sweeps.add(spec)
        feature.name = node["node_id"][-80:]
        body = feature.bodies.item(0)
        self.bodies[node["node_id"]] = body
        return {"feature":feature, "body":body, "rail":line}

    def _emit_extrude(self, node, inputs):
        p = node.get("params") or {}
        source_face = next((v for v in inputs if v.get("kind") == "face"), None)
        if len(inputs) == 1 and inputs[0].get("sheet"):
            sheet = inputs[0]["sheet"]
            if sheet.faces.count == 1:
                source_face = dict(entities=[sheet.faces.item(0)])
        face = None
        if source_face and node["op"] == "make_extrude_rsolid":
            face, = source_face["entities"]
            direction, distance = _norm(_vec(p["direction"])), p["distance"]
            if inputs[0].get("sheet") and not face.geometry.objectType.endswith("Plane"):
                return surfaces.extrude_sheet(self, node, inputs[0]["sheet"], direction)
            if not face.geometry.objectType.endswith("Plane") or abs(_dot(face.geometry.normal.asArray(),direction)) < 1-1e-9:
                return self._parallel_sweep(node, face, [10*x for x in face.pointOnFace.asArray()], direction)
        elif not inputs and node["node_id"] in self.press_tools:
            parent, tool = self.press_tools[node["node_id"]]
            body = self._body_from(self.values[parent])
            direction = _norm(_vec(p["direction"]))
            distance = p["distance"]
            lo, hi = tool["bbox"]["min"], tool["bbox"]["max"]
            # Project the swept AABB back onto the original planar cross section.
            minimum = [a-min(0,d*distance) for a,d in zip(lo,direction)]
            maximum = [b-max(0,d*distance) for b,d in zip(hi,direction)]
            selector = dict(kind="face",geom_type="PLANE",mode="geo_exact",area=tool["volume"]/abs(distance),
                            bbox=dict(min=minimum,max=maximum))
            face, = self._select_geometry(body.faces,selector,"face",node["node_id"])
        if face is not None:
            features = self.component.features.extrudeFeatures
            extent = features.createInput(face,adsk.fusion.FeatureOperations.NewBodyFeatureOperation)
            ok, normal = face.evaluator.getNormalAtPoint(face.pointOnFace)
            if not ok:
                raise ValueError("Cannot determine the selected face orientation")
            side = (adsk.fusion.ExtentDirections.PositiveExtentDirection
                    if _dot(normal.asArray(),direction)>0 else adsk.fusion.ExtentDirections.NegativeExtentDirection)
            amount = adsk.fusion.DistanceExtentDefinition.create(self._parameter_input(node,"distance",distance))
            extent.setOneSideExtent(amount,side)
            feature = features.add(extent)
            result = feature.bodies.item(0)
            self.bodies[node["node_id"]] = result
            return {"body":result, "feature":feature}
        section = next((v for v in inputs if isinstance(v, dict) and v.get("profile")), None)
        if section and section.get("profile_params"):
            # Another profile may have been drawn on this sketch since promotion.
            section["profile"] = self._profile(section["sketch"], section["profile_params"])
        profile = section["profile"] if section else None
        if profile is None:
            profile = self._profile_for_node_input(node)
        if profile is None:
            raise RuntimeError("extrude input is not a profile")
        direction = _norm(_vec(p.get("direction", p.get("vector", [0, 0, 1]))))
        sketch = getattr(profile, "parentSketch", None)
        if sketch is None:
            for candidate in self.sketches.values():
                if candidate.profiles.count and any(candidate.profiles.item(i) == profile for i in range(candidate.profiles.count)):
                    sketch = candidate
                    break
        if sketch is None:
            raise RuntimeError("could not find profile sketch for extrusion")
        plane_origin = sketch.sketchToModelSpace(adsk.core.Point3D.create(0.0, 0.0, 0.0))
        plane_z = sketch.sketchToModelSpace(adsk.core.Point3D.create(0.0, 0.0, 1.0))
        normal = _norm([plane_z.x - plane_origin.x, plane_z.y - plane_origin.y, plane_z.z - plane_origin.z])
        if node["op"]=="make_extrude_rsolid" and abs(_dot(direction,normal)) < 1-1e-10:
            # Fusion's extrude is normal to its sketch. A parallel sweep is the
            # exact prism for the oblique vector used by the source operation.
            center = profile.areaProperties().centroid
            start = [v*10 for v in sketch.sketchToModelSpace(center).asArray()]
            return self._parallel_sweep(node, profile, start, direction)
        operation = adsk.fusion.FeatureOperations.NewBodyFeatureOperation
        extents = self.component.features.extrudeFeatures
        feature_input = extents.createInput(profile, operation)
        taper = None
        if node["op"] == "make_extrude_taper_rsolid":
            extent = adsk.fusion.DistanceExtentDefinition.create(_value_mm(math.hypot(*p["vector"])))
            expr = self.expr.render(node.get("param_exprs",{}).get("taper"),p["taper"],"deg") or literal(p["taper"],"deg")
            taper = adsk.core.ValueInput.createByString(f"-({expr})")
        elif node["op"] == "make_extrude_until_rsolid":
            targets = self._resolve_bodies(node,inputs)
            if len(targets)!=1 or p.get("until")!="NEXT":
                raise NotImplementedError("Extrude to object needs a single NEXT target")
            extent = adsk.fusion.ToEntityExtentDefinition.create(targets[0],False)
        else:
            size = (adsk.core.ValueInput.createByString(node["distance_formula"]) if node.get("distance_formula")
                    else self._parameter_input(node, "distance", p["distance"]))
            extent = adsk.fusion.DistanceExtentDefinition.create(size)
        extent_direction = (adsk.fusion.ExtentDirections.PositiveExtentDirection
                            if _dot(direction, normal) >= 0
                            else adsk.fusion.ExtentDirections.NegativeExtentDirection)
        feature_input.setOneSideExtent(extent, extent_direction, taper)
        feature = extents.add(feature_input)
        body = feature.bodies.item(0)
        feature.name = str(node.get("node_id", "Extrude"))[-80:]
        body.name = str(node.get("node_id", "Extrude"))[-80:]
        if self.closed_spline_sketches and hasattr(profile,"parentSketch"):
            self._place_spline_tool(profile.parentSketch,body,normal)
        self.bodies[node["node_id"]] = body
        return {"feature": feature, "body": body}

    def _profile_for_node_input(self, node):
        for node_id in node.get("inputs", []):
            value = self.values.get(node_id)
            if isinstance(value, dict) and value.get("profile"):
                return value["profile"]
        return None

    def _emit_primitive_extrusion(self, node):
        p = node.get("params") or {}
        name = str(node.get("node_id", "primitive"))[-40:]
        axis = _norm(_vec(p.get("axis", [0, 0, 1])))
        reference = [1, 0, 0] if abs(axis[0]) < 0.9 else [0, 1, 0]
        projection = _dot(reference, axis)
        x_axis = _norm([reference[index] - projection * axis[index] for index in range(3)])
        y_axis = _norm(_cross(axis, x_axis))
        origin = p.get("bottom_face_center", [0, 0, 0])
        sketch_id = "primitive_{}".format(node["node_id"])
        refs = node.get("param_exprs",{}).get("bottom_face_center")
        self.plane_refs[sketch_id] = origin, refs
        plane = self._create_plane({"origin": origin, "x_axis": x_axis, "y_axis": y_axis}, refs)
        sketch = self.component.sketches.add(plane)
        sketch.name = name + " profile"
        self.sketches[sketch_id] = sketch
        self._set_sketch_frame(sketch, sketch_id, {"origin": origin, "x_axis": x_axis, "y_axis": y_axis})
        if node["op"] == "make_box_rsolid":
            half_w, half_h = float(p["width"]) / 20.0, float(p["height"]) / 20.0
            lines = sketch.sketchCurves.sketchLines
            center = self._point_in_sketch(sketch, [0.0, 0.0], sketch_id)
            first = self._point_in_sketch(sketch, [-half_w*10, -half_h*10], sketch_id)
            last = self._point_in_sketch(sketch, [half_w*10, half_h*10], sketch_id)
            # Share the corner points explicitly so a width edit cannot shear the cutter.
            corners = [sketch.sketchPoints.add(pt) for pt in (
                first, adsk.core.Point3D.create(last.x, first.y, 0),
                last, adsk.core.Point3D.create(first.x, last.y, 0))]
            constraints = sketch.geometricConstraints
            for index, a in enumerate(corners):
                side = lines.addByTwoPoints(a, corners[(index + 1) % 4])
                if index % 2:
                    constraints.addVertical(side)
                else:
                    constraints.addHorizontal(side)
            diagonal = lines.addByTwoPoints(corners[0], corners[2])
            diagonal.isConstruction = True
            mid = sketch.sketchPoints.add(center)
            self._locate_point(sketch, sketch_id, mid)
            constraints.addMidPoint(mid, diagonal)
            for i, field in enumerate(("width", "height")):
                a, b = corners[i], corners[i + 1]
                dim = sketch.sketchDimensions.addDistanceDimension(a, b, adsk.fusion.DimensionOrientations.AlignedDimensionOrientation,
                    adsk.core.Point3D.create(center.x+half_w+0.2, center.y+half_h+0.2, 0))
                self._link_dimension_parameter(node, field, dim)
            distance = p["depth"]
        else:
            center = self._point_in_sketch(sketch, [0.0, 0.0], sketch_id)
            circle = sketch.sketchCurves.sketchCircles.addByCenterRadius(center, float(p["radius"]) / 10.0)
            self._locate_point(sketch, sketch_id, circle.centerSketchPoint)
            text = adsk.core.Point3D.create(center.x + float(p["radius"])*0.15, center.y+0.2, 0)
            self._link_dimension_parameter(node, "radius", sketch.sketchDimensions.addRadialDimension(circle, text))
            distance = p["height"]
        if sketch.profiles.count != 1:
            raise RuntimeError("primitive sketch did not create exactly one profile")
        extents = self.component.features.extrudeFeatures
        feature_input = extents.createInput(sketch.profiles.item(0), adsk.fusion.FeatureOperations.NewBodyFeatureOperation)
        field = "depth" if node["op"] == "make_box_rsolid" else "height"
        plane_origin = sketch.sketchToModelSpace(adsk.core.Point3D.create(0, 0, 0))
        plane_normal_point = sketch.sketchToModelSpace(adsk.core.Point3D.create(0, 0, 1))
        normal = _norm([plane_normal_point.x - plane_origin.x,
                        plane_normal_point.y - plane_origin.y,
                        plane_normal_point.z - plane_origin.z])
        direction = _norm(_vec(p.get("axis", [0, 0, 1]))) if node["op"] == "make_cylinder_rsolid" else [0, 0, 1]
        extent = adsk.fusion.DistanceExtentDefinition.create(self._parameter_input(node, field, distance))
        extent_direction = (adsk.fusion.ExtentDirections.PositiveExtentDirection
                            if _dot(direction, normal) >= 0
                            else adsk.fusion.ExtentDirections.NegativeExtentDirection)
        feature_input.setOneSideExtent(extent, extent_direction)
        feature = extents.add(feature_input)
        body = feature.bodies.item(0)
        feature.name = name
        body.name = name
        self.bodies[node["node_id"]] = body
        return {"feature": feature, "body": body}

    def _emit_cone(self, node):
        p = node.get("params") or {}
        axis = _norm(_vec(p.get("axis", [0, 0, 1])))
        center = p.get("bottom_face_center", [0, 0, 0])
        reference = [1, 0, 0] if abs(axis[0]) < 0.9 else [0, 1, 0]
        x = _norm(_cross(axis, reference))
        y = _norm(_cross(axis, x))
        sketch_id = "cone_{}".format(node["node_id"])
        spec = {"origin": center, "x_axis": x, "y_axis": axis}
        refs = node.get("param_exprs",{}).get("bottom_face_center")
        plane = self._create_plane(spec,refs)
        sketch = self.component.sketches.add(plane)
        self.sketches[sketch_id] = sketch
        self._set_sketch_frame(sketch,sketch_id,spec)
        self.plane_refs[sketch_id] = center,refs
        h = float(p["height"]) / 10.0
        r0, r1 = float(p["bottom_radius"]) / 10.0, float(p["top_radius"]) / 10.0
        lines = sketch.sketchCurves.sketchLines
        points_model = [
            center,
            [center[i] + x[i] * float(p["bottom_radius"]) for i in range(3)],
            [center[i] + axis[i] * float(p["height"]) + x[i] * float(p["top_radius"]) for i in range(3)],
            [center[i] + axis[i] * float(p["height"]) for i in range(3)],
        ]
        points = [sketch.modelToSketchSpace(_point_mm(point)) for point in points_model]
        corners = [sketch.sketchPoints.add(pt) for pt in points]
        if not r0:
            corners[1] = corners[0]
        if not r1:
            corners[2] = corners[3]
        segments = [lines.addByTwoPoints(corners[i], corners[(i+1)%4])
                    if corners[i] != corners[(i+1)%4] else None for i in range(4)]
        if node.get("param_exprs"):
            self._locate_point(sketch,sketch_id,corners[0])
            constraints = sketch.geometricConstraints
            dims = sketch.sketchDimensions
            along = adsk.fusion.DimensionOrientations.AlignedDimensionOrientation
            for index, field in ((3, "height"), (0, "bottom_radius"), (2, "top_radius")):
                segment = segments[index]
                if segment is None:
                    continue
                a, b = corners[index], corners[(index + 1) % 4]
                if abs(a.geometry.x - b.geometry.x) < 1e-9:
                    constraints.addVertical(segment)
                elif abs(a.geometry.y - b.geometry.y) < 1e-9:
                    constraints.addHorizontal(segment)
                elif index != 3:
                    constraints.addPerpendicular(segments[3], segment)
                text = adsk.core.Point3D.create(a.geometry.x + .2, a.geometry.y + .2, 0)
                dim = dims.addDistanceDimension(a, b, along, text, True)
                self._link_dimension_parameter(node, field, dim)
        profile = self._profile(sketch, {})
        rev_input = self.component.features.revolveFeatures.createInput(profile, segments[3], adsk.fusion.FeatureOperations.NewBodyFeatureOperation)
        rev_input.setAngleExtent(False, adsk.core.ValueInput.createByString("360 deg"))
        feature = self.component.features.revolveFeatures.add(rev_input)
        body = feature.bodies.item(0)
        self.bodies[node["node_id"]] = body
        body.name = str(node.get("node_id", "Combine"))[-80:]
        return {"feature": feature, "body": body}

    def _emit_sphere(self, node):
        p = node.get("params") or {}
        radius = float(p["radius"]) / 10.0
        center = p.get("center", [0, 0, 0])
        sketch_id = "sphere_{}".format(node["node_id"])
        spec = {"origin": center, "x_axis": [1, 0, 0], "y_axis": [0, 0, 1]}
        refs = node.get("param_exprs",{}).get("center")
        plane = self._create_plane(spec, refs)
        sketch = self.component.sketches.add(plane)
        self.sketches[sketch_id] = sketch
        self._set_sketch_frame(sketch, sketch_id, spec)
        self.plane_refs[sketch_id] = center, refs
        arcs = sketch.sketchCurves.sketchArcs
        axis = _norm(_vec(p.get("axis", [0, 0, 1])))
        radial = [1.0, 0.0, 0.0] if abs(axis[0]) < 0.9 else [0.0, 1.0, 0.0]
        if abs(_dot(axis, radial)) > 1e-8:
            radial = _norm(_cross(axis, radial))
        start_model = [center[i] - axis[i] * radius * 10.0 for i in range(3)]
        mid_model = [center[i] + radial[i] * radius * 10.0 for i in range(3)]
        end_model = [center[i] + axis[i] * radius * 10.0 for i in range(3)]
        start = sketch.modelToSketchSpace(_point_mm(start_model))
        mid = sketch.modelToSketchSpace(_point_mm(mid_model))
        end = sketch.modelToSketchSpace(_point_mm(end_model))
        arc = arcs.addByThreePoints(start, mid, end)
        line = sketch.sketchCurves.sketchLines.addByTwoPoints(arc.endSketchPoint, arc.startSketchPoint)
        self._locate_point(sketch, sketch_id, arc.centerSketchPoint)
        sketch.geometricConstraints.addCoincident(arc.centerSketchPoint, line)
        if abs(end.x - start.x) < 1e-9:
            sketch.geometricConstraints.addVertical(line)
        elif abs(end.y - start.y) < 1e-9:
            sketch.geometricConstraints.addHorizontal(line)
        self._link_dimension_parameter(node, "radius", sketch.sketchDimensions.addRadialDimension(arc, mid))
        profile = self._profile(sketch, {})
        rev_input = self.component.features.revolveFeatures.createInput(profile, line, adsk.fusion.FeatureOperations.NewBodyFeatureOperation)
        rev_input.setAngleExtent(False, adsk.core.ValueInput.createByString("360 deg"))
        feature = self.component.features.revolveFeatures.add(rev_input)
        body = feature.bodies.item(0)
        self.bodies[node["node_id"]] = body
        body.name = str(node.get("node_id", "Sphere"))[-80:]
        return {"feature": feature, "body": body}

    @staticmethod
    def _helix_edge(ribbon, start, end):
        # A radial edge may be longer than a short turn, even after a rigid move.
        def endpoint_error(candidate):
            a, b = candidate.startVertex.geometry, candidate.endVertex.geometry
            return min(a.distanceTo(start)+b.distanceTo(end), a.distanceTo(end)+b.distanceTo(start))

        edge = min(ribbon.edges, key=endpoint_error)
        if endpoint_error(edge) > 1e-4:
            raise ValueError(f"Missing native helix between {start.asArray()} and {end.asArray()}")
        return edge

    def _emit_helix(self, node):
        """Use the helical edge of a parametric twisted ribbon as a native sweep rail."""
        p = node.get("params") or {}
        pitch = float(p["pitch"])
        height = float(p["height"])
        radius = float(p["radius"])
        if pitch <= 0 or height <= 0 or radius <= 0:
            raise ValueError("helix pitch, height, and radius must be positive")
        axis = _norm(_vec(p.get("dir", [0, 0, 1])))
        center = _vec(p.get("center", [0, 0, 0]))
        # Match the source kernel's gp_Ax2(P, direction) default X direction.
        # The selected component is kept zero to avoid an unstable cross-axis
        # choice when the direction is close to a coordinate axis.
        a, b, c = axis
        aa, bb, cc = abs(a), abs(b), abs(c)
        if bb <= aa and bb <= cc:
            x_raw = [-c, 0.0, a] if aa > cc else [c, 0.0, -a]
        elif aa <= bb and aa <= cc:
            x_raw = [0.0, -c, b] if bb > cc else [0.0, c, -b]
        else:
            x_raw = [-b, a, 0.0] if aa > bb else [b, -a, 0.0]
        x_axis = _norm(x_raw)
        y_axis = _norm(_cross(axis, x_axis))
        turns = height / pitch
        handedness = str(p.get("handedness", "Right"))
        if handedness not in {"Right", "Left"}:
            raise ValueError("helix handedness must be Right or Left")
        direction = 1.0 if handedness == "Right" else -1.0
        refs = node.get("param_exprs", {})
        def driving_line(vector, transverse, field):
            spec = {"origin": center, "x_axis": vector, "y_axis": transverse}
            plane = self._create_plane(spec, refs.get("center"))
            sketch = self.component.sketches.add(plane)
            sketch.name = "Helix " + field
            key = node["node_id"] + field
            self._set_sketch_frame(sketch, key, spec)
            self.plane_refs[key] = center, refs.get("center")
            first = sketch.modelToSketchSpace(_point_mm(center))
            last = sketch.modelToSketchSpace(_point_mm([c+d*p[field] for c,d in zip(center,vector)]))
            line = sketch.sketchCurves.sketchLines.addByTwoPoints(first, last)
            self._locate_point(sketch,key,line.startSketchPoint)
            if abs(first.x-last.x) < 1e-9:
                sketch.geometricConstraints.addVertical(line)
            elif abs(first.y-last.y) < 1e-9:
                sketch.geometricConstraints.addHorizontal(line)
            dim = sketch.sketchDimensions.addDistanceDimension(line.startSketchPoint,line.endSketchPoint,
                adsk.fusion.DimensionOrientations.AlignedDimensionOrientation,
                adsk.core.Point3D.create(last.x+.2,last.y+.2,0))
            self._link_dimension_parameter(node, field, dim)
            return line

        radial = driving_line(x_axis, y_axis, "radius")
        spine = driving_line(axis, x_axis, "height")
        profile = self.component.createOpenProfile(radial, False)
        path = adsk.fusion.Path.create(spine, adsk.fusion.ChainedCurveOptions.noChainedCurves)
        sweeps = self.component.features.sweepFeatures
        feature_input = sweeps.createInput(profile, path, adsk.fusion.FeatureOperations.NewBodyFeatureOperation)
        feature_input.isSolid = False
        h = self.expr.render(refs.get("height"),height) or literal(height)
        step = self.expr.render(refs.get("pitch"),pitch) or literal(pitch)
        formula = f"{direction*360} deg * ({h}) / ({step})"
        feature_input.twistAngle = adsk.core.ValueInput.createByString(formula)
        feature = sweeps.add(feature_input)
        if feature.twistAngle:
            feature.twistAngle.expression = formula
        feature.name = "Helix " + node["node_id"][-60:]
        ribbon = feature.bodies.item(0)
        start = _point_mm([v+radius*x for v,x in zip(center,x_axis)])
        angle = direction * math.tau * turns
        end = _point_mm([v+height*z+radius*(math.cos(angle)*x+math.sin(angle)*y)
                         for v,z,x,y in zip(center,axis,x_axis,y_axis)])
        edge = self._helix_edge(ribbon, start, end)
        expected = math.hypot(height, math.tau * turns * radius)
        evaluator = edge.evaluator
        _, low, high = evaluator.getParameterExtents()
        ok, samples = evaluator.getStrokes(low, high, 1e-5)
        arc_length = sum(a.distanceTo(b) for a,b in zip(samples,samples[1:])) * 10 if ok else 0
        if turns > 1 and not math.isclose(arc_length, expected, rel_tol=1e-4):
            # A single tessellation may undersample a long periodic path.
            spans = math.ceil(turns)
            arc_length = 0.0
            for i in range(spans):
                ok, pts = evaluator.getStrokes(low+(high-low)*i/spans, low+(high-low)*(i+1)/spans, 1e-5)
                if not ok:
                    raise ValueError("Cannot sample helical edge")
                arc_length += sum(a.distanceTo(b) for a,b in zip(pts,pts[1:])) * 10
        if not math.isclose(arc_length, expected, rel_tol=1e-4):
            raise ValueError(f"Native helix length {arc_length:g} mm disagrees with {expected:g} mm")
        return {"entity":edge, "feature":feature, "helix_guide":list(ribbon.faces), "helix_start":start, "helix_end":end}

    def _resolve_bodies(self, node, inputs):
        rows = []
        refs = node.get("params",{}).get("input_refs",[])
        ordered = [ref for ref in refs if str(ref.get("kind","")).lower()=="solid"]
        if ordered:
            for ref in ordered:
                group = self._bodies_from(self.values.get(ref["node_id"]))
                slot = int(ref.get("output_slot",0))
                hint = ref.get("selector_hint",{})
                if len(group)>1 and hint.get("bbox") and "volume" in hint:
                    if node["op"] == "make_union_rsolid" and self._compound_operand(group, hint):
                        rows.extend(b for b in group if b not in rows)
                        continue
                    body, = self._select_geometry([b for b in group if b.isValid],hint,"solid",node["node_id"])
                elif slot>=len(group) or not group[slot].isValid:
                    raise ValueError(f"No live solid for {ref['node_id']} output {slot}")
                else:
                    body = group[slot]
                if body not in rows:
                    rows.append(body)
            return rows
        for input_id in node.get("inputs", []):
            value = self.values.get(input_id)
            for body in self._bodies_from(value):
                if body is not None and body.isValid and body not in rows:
                    rows.append(body)
        return rows

    @staticmethod
    def _compound_operand(bodies, hint):
        if not all(b.isValid and b.isSolid for b in bodies):
            return False
        total = sum(b.getPhysicalProperties(adsk.fusion.CalculationAccuracy.HighCalculationAccuracy).volume
                    for b in bodies) * 1000
        if not math.isclose(total, hint["volume"], rel_tol=1e-5):
            return False
        bounds = [b.preciseBoundingBox for b in bodies]
        for corner, reduce in (("min", min), ("max", max)):
            points = [getattr(box, corner+"Point").asArray() for box in bounds]
            xyz = [10*reduce(values) for values in zip(*points)]
            if math.dist(xyz, hint["bbox"][corner]) > .001:
                return False
        return True

    def _emit_combine(self, node, inputs):
        p = node.get("params") or {}
        bodies = self._resolve_bodies(node, inputs)
        refs = p.get("input_refs", [])
        if (len(bodies)==1 and refs and node["op"] in ("make_union_rsolid","make_intersect_rsolid")
                and all(ref == refs[0] for ref in refs)):
            # A union or intersection of the same solid with itself is the
            # original solid. Preserve it if another branch still uses it.
            result = bodies[0]
            if self.remaining[refs[0]["node_id"]]:
                result = self.component.features.copyPasteBodies.add(_object_collection([result])).bodies.item(0)
            self.bodies[node["node_id"]] = [result]
            return {"body": result, "mapping_note": "Single distinct operand"}
        if len(bodies) < 2:
            raise RuntimeError("combine requires at least two valid bodies, found {}".format(len(bodies)))
        target, tools = bodies[0], bodies[1:]
        sources = [ref["node_id"] for ref in p.get("input_refs",[]) if ref.get("kind")=="SOLID"] or node["inputs"]
        if self.remaining[sources[0]]>0:
            target = self.component.features.copyPasteBodies.add(_object_collection([target])).bodies.item(0)
        collection = _object_collection(tools)
        feature_input = self.component.features.combineFeatures.createInput(target, collection)
        feature_input.operation = {
            "make_union_rsolid": adsk.fusion.FeatureOperations.JoinFeatureOperation,
            "make_cut_rsolid": adsk.fusion.FeatureOperations.CutFeatureOperation,
            "make_intersect_rsolid": adsk.fusion.FeatureOperations.IntersectFeatureOperation,
        }[node["op"]]
        feature_input.isKeepToolBodies = any(self.remaining[source]>0 for source in sources[1:])
        combines = self.component.features.combineFeatures
        try:
            feature = combines.add(feature_input)
        except RuntimeError as error:
            if (node["op"] != "make_union_rsolid" or len(tools)!=1 or self.remaining[sources[1]]
                    or not any(code in str(error) for code in ("ASM_INCONS_COIN","ASM_INCONS_REL"))):
                raise
            # The union is commutative. ASM can handle coincident boundaries
            # differently depending on which body owns the resulting faces.
            reverse = combines.createInput(tools[0], _object_collection([target]))
            reverse.operation = adsk.fusion.FeatureOperations.JoinFeatureOperation
            reverse.isKeepToolBodies = False
            feature = combines.add(reverse)
        result_bodies = [feature.bodies.item(index) for index in range(feature.bodies.count)]
        if not result_bodies:
            raise RuntimeError("combine feature did not return a result body")
        feature.name = str(node.get("node_id", "Combine"))[-80:]
        for index, body in enumerate(result_bodies):
            body.name = str(node.get("node_id", "Combine"))[-70:] + " #{}".format(index + 1)
        self.bodies[node["node_id"]] = result_bodies
        return {"feature": feature, "body": result_bodies[0], "bodies": result_bodies}

    def _ruled_guides(self, profiles, spec):
        """Ruled surfaces join equal curve parameters even when arc lengths differ."""
        curves=[]
        for profile in profiles:
            if not hasattr(profile,"profileLoops") or profile.profileLoops.count!=1:
                return
            entities=[p.sketchEntity for p in profile.profileLoops.item(0).profileCurves]
            splines=[e.worldGeometry for e in entities if e.worldGeometry.objectType.endswith("NurbsCurve3D")]
            if len(splines)!=1 or splines[0].isClosed:
                return
            curves.append(splines[0])
        def stations(curve):
            _,lo,hi=curve.evaluator.getParameterExtents()
            return {round((k-lo)/(hi-lo),9) for k in curve.knots if lo<k<hi}
        a,b=curves
        first,second=stations(a),stations(b)
        if not first or not second:
            return
        def at(curve,t):
            ev=curve.evaluator
            _,lo,hi=ev.getParameterExtents()
            return ev.getPointAtParameter(lo+(hi-lo)*t)[1]
        def cost(invert):
            return sum(at(a,t).distanceTo(at(b,1-t if invert else t)) for t in (0,1))
        reverse=cost(True)<cost(False)
        if reverse:
            second={round(1-t,9) for t in second}
        guides=self.component.sketches.add(self.component.xYConstructionPlane)
        guides.name="Ruled section correspondences"
        for t in sorted(first|second):
            line=guides.sketchCurves.sketchLines.addByTwoPoints(at(a,t),at(b,1-t if reverse else t))
            spec.centerLineOrRails.addRail(line)
        guides.isVisible=False

    @staticmethod
    def _normal_pipe_section(circle, path):
        if path.count != 1:
            return False
        curve = path.item(0).curve
        if not curve:
            return False
        evaluator = curve.evaluator
        ok, first, _ = evaluator.getParameterExtents()
        if not ok:
            return False
        ok, origin = evaluator.getPointAtParameter(first)
        if not ok or circle.centerSketchPoint.worldGeometry.distanceTo(origin) > 1e-5:
            return False
        ok, tangent = evaluator.getTangent(first)
        return ok and abs(tangent.dotProduct(circle.worldGeometry.normal)) > 1 - 1e-6

    def _emit_form_feature(self, node, inputs):
        p = node.get("params") or {}
        profiles = []
        for value in inputs:
            if isinstance(value, dict) and value.get("profile"):
                profiles.append(value["profile"])
            elif node["op"] == "make_revolve_rsolid" and value.get("kind") == "face":
                face, = value["entities"]
                if not face.geometry.objectType.endswith("Plane"):
                    raise ValueError("Revolve requires a planar face")
                profiles.append(face)
            elif node["op"]=="make_loft_rsolid" and value.get("curves"):
                profiles.append(self._emit_face_from_wires(node,[value])["profile"])
            elif node["op"]=="make_loft_rsolid" and value.get("entity"):
                profiles.append(value["entity"])
        if not profiles:
            profile = self._profile_for_node_input(node)
            if profile is not None:
                profiles.append(profile)
        op = node["op"]
        if op == "make_revolve_rsolid":
            if not profiles:
                raise ValueError("Missing input section for revolution")
            axis = p.get("axis", {})
            line = self._axis_for_profile(profiles[0], axis, p)
            sketch = getattr(line, "parentSketch", None)
            if sketch is None:
                sketch = next((value for value in self.sketches.values() if value.profiles.count), None)
            feature_input = self.component.features.revolveFeatures.createInput(profiles[0], line, adsk.fusion.FeatureOperations.NewBodyFeatureOperation)
            angle_ok = feature_input.setAngleExtent(False, self._angle_parameter_input(node,"angle",p.get("angle",360)))
            if not angle_ok:
                raise RuntimeError("Fusion rejected revolve angle extent")
            try:
                feature = self.component.features.revolveFeatures.add(feature_input)
                angle = p.get("angle",360)
                if 0 < abs(angle) < 359.999999:
                    # The centroid of a one-sided partial revolution must lie on
                    # the specified side of its starting meridian.
                    direction = axis.get("direction",axis.get("axis",[0,0,1])) if isinstance(axis,dict) else axis
                    center = profiles[0].parentSketch.sketchToModelSpace(profiles[0].areaProperties().centroid)
                    origin = _point_mm(p.get("origin",[0,0,0]))
                    radial = origin.vectorTo(center).asArray()
                    centroid = feature.bodies.item(0).physicalProperties.centerOfMass
                    sign = _dot(_cross(direction,radial),origin.vectorTo(centroid).asArray())
                    if sign*angle < -1e-10:
                        feature.deleteMe()
                        feature_input = self.component.features.revolveFeatures.createInput(
                            profiles[0],line,adsk.fusion.FeatureOperations.NewBodyFeatureOperation)
                        expr = self.expr.render(node.get("param_exprs",{}).get("angle"),angle,"deg") or literal(angle,"deg")
                        feature_input.setAngleExtent(False,adsk.core.ValueInput.createByString(f"-({expr})"))
                        feature = self.component.features.revolveFeatures.add(feature_input)
            except Exception as error:
                a, b = line.startSketchPoint.geometry, line.endSketchPoint.geometry
                raise RuntimeError("revolve feature rejected profile_count={} sketch_profiles={} axis=({},{})->({},{}): {}".format(
                    len(profiles), sketch.profiles.count, a.x, a.y, b.x, b.y, error)) from error
        elif op == "make_loft_rsolid":
            if len(profiles)!=p.get("profile_count",len(profiles)):
                raise ValueError("Missing section in loft")
            feature = self._loft(profiles, p.get("ruled", False))
        else:
            if len(profiles) < 1:
                raise RuntimeError("sweep needs a profile")
            path = next((value.get("path") for value in inputs if isinstance(value, dict) and value.get("path")), None)
            if path is None:
                raise RuntimeError("sweep path did not resolve to a native sketch curve")
            feature_input = self.component.features.sweepFeatures.createInput(profiles[0], path, adsk.fusion.FeatureOperations.NewBodyFeatureOperation)
            rail = next((v for v in inputs if v.get("helix_guide")), {})
            guide = rail.get("helix_guide")
            profile=profiles[0]
            circular=(hasattr(profile,"profileLoops") and profile.profileLoops.count==1
                      and profile.profileLoops.item(0).profileCurves.count==1
                      and profile.profileLoops.item(0).profileCurves.item(0).sketchEntity.objectType.endswith("SketchCircle"))
            circle = profile.profileLoops.item(0).profileCurves.item(0).sketchEntity if circular else None
            # A pipe is centered on its path. Preserve an eccentric section with a sweep.
            if circle and ((guide and circle.centerSketchPoint.worldGeometry.distanceTo(rail["helix_start"]) <= 1e-5)
                           or (not guide and self._normal_pipe_section(circle, path))):
                sketch=profile.parentSketch
                dims=[d.parameter for d in sketch.sketchDimensions
                      if d.objectType.endswith("SketchRadialDimension") and d.isDriving]
                diameter=(f"2 * {dims[0].name}" if len(dims)==1 else literal(circle.radius*20))
                pipes=self.component.features.pipeFeatures
                pipe=pipes.createInput(path,adsk.fusion.FeatureOperations.NewBodyFeatureOperation)
                pipe.sectionSize=adsk.core.ValueInput.createByReal(circle.radius*2)
                feature=pipes.add(pipe)
                feature.sectionSize.expression=diameter
            else:
                if guide:
                    feature_input.guideSurfaces = guide
                feature = self.component.features.sweepFeatures.add(feature_input)
        result_bodies = [feature.bodies.item(index) for index in range(feature.bodies.count)]
        if not result_bodies:
            raise RuntimeError(f"{feature.objectType} returned no body for {op}: {feature.errorOrWarningMessage}")
        self.bodies[node["node_id"]] = result_bodies
        return {"feature": feature, "body": result_bodies[0], "bodies": result_bodies}

    def _loft(self, profiles, ruled):
        lofts = self.component.features.loftFeatures
        # Smooth interpolation across three or more sections rounds off
        # the intermediate edges of a piecewise ruled loft.
        groups = zip(profiles, profiles[1:]) if ruled else [profiles]
        bodies = []
        for sections in groups:
            spec = lofts.createInput(adsk.fusion.FeatureOperations.NewBodyFeatureOperation)
            if ruled:
                spec.isTangentEdgesMerged = False
            for profile in sections:
                spec.loftSections.add(profile)
            if ruled:
                self._ruled_guides(sections, spec)
            feature = lofts.add(spec)
            if feature.bodies.count != 1:
                raise RuntimeError("Expected one body for each loft section pair")
            bodies.append(feature.bodies.item(0))
        if len(bodies) == 1:
            return feature
        combines = self.component.features.combineFeatures
        join = combines.createInput(bodies[0], _object_collection(bodies[1:]))
        join.operation = adsk.fusion.FeatureOperations.JoinFeatureOperation
        return combines.add(join)

    def _emit_twisted_sweep(self, node, inputs):
        p = node.get("params") or {}
        profile = next((value.get("profile") for value in inputs
                        if isinstance(value, dict) and value.get("profile") is not None), None)
        if profile is None:
            profile = self._profile_for_node_input(node)
        if profile is None:
            raise RuntimeError("twisted sweep needs a closed sketch profile")

        axis = _norm(_vec(p.get("axis", [0, 0, 1])))
        origin = _vec(p.get("origin", [0, 0, 0]))
        distance = float(p["distance"])
        if distance <= 0:
            raise ValueError("twisted sweep distance must be positive")
        seed = [1.0, 0.0, 0.0] if abs(axis[0]) < 0.9 else [0.0, 1.0, 0.0]
        x_axis = _norm(_cross(seed, axis))
        path_plane = self._create_plane({"origin": origin, "x_axis": axis, "y_axis": x_axis})
        path_sketch = self.component.sketches.add(path_plane)
        path_sketch.name = "{} twist path".format(node.get("node_id", "Sweep"))[-80:]
        start = path_sketch.modelToSketchSpace(_point_mm(origin))
        end_world = [origin[i] + axis[i] * distance for i in range(3)]
        end = path_sketch.modelToSketchSpace(_point_mm(end_world))
        line = path_sketch.sketchCurves.sketchLines.addByTwoPoints(start, end)
        line.startSketchPoint.isFixed = True
        if abs(start.y - end.y) < 1e-9:
            path_sketch.geometricConstraints.addHorizontal(line)
        elif abs(start.x - end.x) < 1e-9:
            path_sketch.geometricConstraints.addVertical(line)
        dimension_text = adsk.core.Point3D.create((start.x + end.x) / 2.0, (start.y + end.y) / 2.0 + 0.2, 0.0)
        dimension = path_sketch.sketchDimensions.addDistanceDimension(
            line.startSketchPoint, line.endSketchPoint,
            adsk.fusion.DimensionOrientations.AlignedDimensionOrientation, dimension_text)
        self._link_dimension_parameter(node, "distance", dimension)
        path = adsk.fusion.Path.create(_object_collection([line]), adsk.fusion.ChainedCurveOptions.connectedChainedCurves)
        if path is None:
            raise RuntimeError("Fusion could not create the twisted-sweep path")

        feature_input = self.component.features.sweepFeatures.createInput(
            profile, path, adsk.fusion.FeatureOperations.NewBodyFeatureOperation)
        feature_input.twistAngle = self._angle_parameter_input(node, "twist_angle", p["twist_angle"])
        feature = self.component.features.sweepFeatures.add(feature_input)
        if node.get("param_exprs",{}).get("twist_angle"):
            feature.twistAngle.expression=self.expr.render(node["param_exprs"]["twist_angle"],p["twist_angle"],"deg")
        result_bodies = [feature.bodies.item(index) for index in range(feature.bodies.count)]
        if not result_bodies:
            raise RuntimeError("twisted sweep did not return a body")
        feature.name = str(node.get("node_id", "Twisted Sweep"))[-80:]
        for index, body in enumerate(result_bodies):
            body.name = str(node.get("node_id", "Twisted Sweep"))[-70:] + " #{}".format(index + 1)
        self.bodies[node["node_id"]] = result_bodies
        return {"feature": feature, "body": result_bodies[0], "bodies": result_bodies}

    def _axis_for_profile(self, profile, axis, params):
        sketch = getattr(profile, "parentSketch", None)
        if profile.objectType.endswith("BRepFace"):
            sketch = self.component.sketches.addWithoutEdges(profile)
        if sketch is None:
            sketch = next((value for value in self.sketches.values() if value.profiles.count), None)
        if sketch is None:
            raise RuntimeError("revolve profile sketch not found")
        origin = params.get("origin", [0, 0, 0])
        direction = axis.get("direction", axis.get("axis", [0, 0, 1])) if isinstance(axis, dict) else axis
        direction = _norm(_vec(direction))
        distance = 1000.0
        a = [float(origin[i]) / 10.0 - distance * direction[i] for i in range(3)]
        b = [float(origin[i]) / 10.0 + distance * direction[i] for i in range(3)]
        # Keep the profile sketch's closed loop untouched.  Fusion can reject a
        # revolve when a construction axis is appended to a fully constrained
        # profile sketch, even though the profile and input report valid.  A
        # separate native sketch on the same plane is accepted and remains
        # editable as the revolve axis.
        axis_sketch = sketch
        if not profile.objectType.endswith("BRepFace"):
            sketch_id = self._sketch_id(sketch)
            axis_plane = self.planes.get(sketch_id) if sketch_id else sketch.referencePlane
            if axis_plane is not None:
                axis_sketch = self.component.sketches.add(axis_plane)
        local_a = axis_sketch.modelToSketchSpace(_point_cm(a))
        local_b = axis_sketch.modelToSketchSpace(_point_cm(b))
        line = axis_sketch.sketchCurves.sketchLines.addByTwoPoints(local_a, local_b)
        line.isConstruction = True
        axis_sketch.name = "{} revolve axis".format(sketch.name)
        return line

    def _emit_edge_feature(self, node, inputs):
        p = node.get("params") or {}
        bodies = self._resolve_bodies(node, inputs)
        if not bodies:
            raise RuntimeError("edge feature body input is missing")
        body = bodies[0]
        solid_refs = [ref for ref in p.get("input_refs", [])
                      if str(ref.get("kind", "")).lower() == "solid"]
        source_id = (solid_refs[0].get("node_id") if solid_refs
                     else next(iter(node.get("inputs", [])), None))
        preserve_source = source_id is not None and self.remaining[source_id] > 0
        if preserve_source:
            # Fusion updates a body in place when a feature is added. Keep a
            # separate copy when the source node has later consumers, so a
            # branch can still use the pre-fillet/chamfer geometry.
            body = self.component.features.copyPasteBodies.add(
                _object_collection([body])
            ).bodies.item(0)
        selected = [entity for value in inputs if isinstance(value, dict)
                    for entity in value.get("entities", [])
                    if str(getattr(entity, "objectType", "")).endswith("BRepEdge")]
        if preserve_source:
            keys = p.get("selected_edge_node_ids", [])
            selectors = [self.values[key].get("selector") for key in keys if self.values.get(key)]
            if not selectors or len(selectors) != len(keys) or not all(selectors):
                selectors = p.get("selected_edges", [])
            if not selectors:
                selectors = p.get("edges", [])
            edges = self._resolve_edges(body, selectors, p)
        elif any(value.get("deferred_edge") for value in inputs):
            selectors = [self.values[k]["selector"] for k in p["selected_edge_node_ids"]]
            edges = self._resolve_edges(body,selectors,p)
        else:
            edges = selected or self._resolve_edges(body, p.get("edges", []), p)
        if not edges:
            raise RuntimeError("edge selector resolved no edges")
        trace = None
        if getattr(self, "trace_geometry", False):
            trace = {key: [self._fusion_signature(edge, "edge") for edge in collection]
                     for key, collection in (("selected", edges), ("before", body.edges))}
        edge_set = _object_collection(edges)
        if node["op"] == "make_fillet_rsolid":
            features = self.component.features.filletFeatures

            def fillet(group, tangent=False):
                spec = features.createInput()
                spec.edgeSetInputs.addConstantRadiusEdgeSet(
                    _object_collection(group), self._parameter_input(node, "radius", p["radius"]), tangent)
                return features.add(spec)

            try:
                feature = fillet(edges)
            except RuntimeError as exc:
                if not any(code in str(exc) for code in ("ASM_BL_", "ASM_ABL_CAP_COMPLEX", "ASM_INCONS_FACE")):
                    raise
                try:
                    feature = fillet(edges, tangent=True)
                    if trace is not None:
                        trace["tangent_chain"] = True
                except RuntimeError:
                    groups = self._edge_components(edges)
                    if len(groups) == 1 and len(edges) > 1:
                        groups = [[edge] for edge in edges]
                        if trace is not None:
                            trace["sequential_edges"] = len(edges)
                    elif len(groups) == 1:
                        raise
                    # Fusion changes topology after each group. Rebind the
                    # remaining disjoint edges by their original geometry.
                    signatures = [[self._fusion_signature(e,"edge") for e in group] for group in groups]
                    for selectors in signatures:
                        group = self._resolve_edges(body,selectors,p)
                        feature = fillet(group)
                        body = feature.bodies.item(0)
        else:
            features = self.component.features.chamferFeatures
            distance = self._parameter_input(node,"distance",p["distance"])
            if p.get("distance2") is not None and p.get("reference_direction"):
                try:
                    feature = self._directed_chamfer(node,edges,distance)
                except RuntimeError as exc:
                    groups = self._edge_components(edges)
                    if "ASM_BL_" not in str(exc) or len(groups) < 2:
                        raise
                    signatures = [[self._fusion_signature(e,"edge") for e in group] for group in groups]
                    for selectors in signatures:
                        group = self._resolve_edges(body, selectors, p)
                        feature = self._directed_chamfer(node, group,
                            self._parameter_input(node,"distance",p["distance"]), chain=False)
                        body = feature.bodies.item(0)
            else:
                feature_input = features.createInput2()
                sets = feature_input.chamferEdgeSets
                if p.get("distance2") is not None:
                    other = self._parameter_input(node,"distance2",p["distance2"])
                    sets.addTwoDistancesChamferEdgeSet(edge_set,distance,other,False,False)
                elif p.get("angle") is not None:
                    sets.addDistanceAndAngleChamferEdgeSet(edge_set,distance,self._angle_parameter_input(node,"angle",p["angle"]),False,False)
                else:
                    sets.addEqualDistanceChamferEdgeSet(edge_set,distance,False)
                try:
                    feature = features.add(feature_input)
                except RuntimeError as exc:
                    if "ASM_BL_" not in str(exc) or p.get("distance2") or p.get("angle"):
                        raise
                    chain = features.createInput2()
                    chain.chamferEdgeSets.addEqualDistanceChamferEdgeSet(
                        edge_set, self._parameter_input(node,"distance",p["distance"]), True)
                    try:
                        feature = features.add(chain)
                        if trace is not None:
                            trace["tangent_chain"] = True
                    except RuntimeError:
                        groups = self._edge_components(edges)
                        if len(groups) == 1:
                            raise
                        signatures = [[self._fusion_signature(e,"edge") for e in group] for group in groups]
                        for selectors in signatures:
                            group = self._resolve_edges(body, selectors, p)
                            spec = features.createInput2()
                            spec.chamferEdgeSets.addEqualDistanceChamferEdgeSet(
                                _object_collection(group), self._parameter_input(node,"distance",p["distance"]), False)
                            feature = features.add(spec)
                            body = feature.bodies.item(0)
        feature.name = str(node["node_id"])[-80:]
        result = feature.bodies.item(0)
        self.bodies[node["node_id"]] = result
        result.name = str(node.get("node_id", node["op"]))[-80:]
        if trace is not None:
            trace["after"] = [self._fusion_signature(edge, "edge") for edge in result.edges]
        return {"feature": feature, "body": result, "edge_trace":trace}

    @staticmethod
    def _edge_components(edges):
        groups = []
        for edge in edges:
            vertices = {edge.startVertex.tempId, edge.endVertex.tempId}
            component = [edge]
            for ids, members in list(groups):
                if ids & vertices:
                    groups.remove((ids,members))
                    vertices.update(ids)
                    component.extend(members)
            groups.append((vertices,component))
        return [members for ids,members in groups]

    def _directed_chamfer(self,node,edges,distance,chain=True):
        p=node["params"]
        refs=node.get("param_exprs",{})
        d=self.expr.render(refs.get("distance"),p["distance"]) or literal(p["distance"])
        a=self.expr.render(refs.get("angle"),p["angle"],"deg") or literal(p["angle"],"deg")
        other=adsk.core.ValueInput.createByString(f"({d}) * tan({a})")
        chamfers=self.component.features.chamferFeatures
        tokens=[edge.entityToken for edge in edges]
        probes=[self._chamfer_sides(edge,p["reference_direction"]) for edge in edges]
        flips=[item[0] for item in probes]
        def build(edge_list):
            spec=chamfers.createInput2()
            for edge,flip in zip(edge_list,flips):
                # A single selected edge drives the complete tangent contour in the source kernel.
                spec.chamferEdgeSets.addTwoDistancesChamferEdgeSet(
                    _object_collection([edge]),distance,other,flip,chain and len(edge_list)==1)
            return chamfers.add(spec)
        try:
            result=build(edges)
        except RuntimeError as exc:
            if len(edges)!=1 or "ASM_BL_" not in str(exc):
                raise
            flips[0]=not flips[0]
            result=build([self.design.findEntityByToken(tokens[0])[0]])
        if math.isclose(p["distance"],p["distance2"],abs_tol=1e-7):
            return result
        def reversed_sides(feature):
            # Check the actual offset on each reference plane. The first side
            # of a Fusion chamfer does not follow BRepEdge.faces iteration order.
            boundaries=[e for f in feature.faces for e in f.edges]
            wrong=[]
            for i,(_,point,tangent,normal,circle) in enumerate(probes):
                if not point:
                    continue
                offsets=[]
                opposite_offsets=[]
                for edge in boundaries:
                    curve = edge.geometry
                    if curve is None:
                        continue
                    if circle:
                        if curve.objectType.split("::")[-1] not in ("Circle3D", "Arc3D"):
                            continue
                        center,radius,axis=circle
                        delta=[b-a for a,b in zip(center,curve.center.asArray())]
                        if math.hypot(*_cross(axis,delta))>1e-6 or abs(_dot(axis,curve.normal.asArray()))<.999999:
                            continue
                        axial=abs(_dot(axis,delta))
                        radial=abs(radius-curve.radius)
                        if abs(_dot(normal,axis))>.999999 and axial<1e-6:
                            offsets.append(10*radial)
                        elif abs(_dot(normal,axis))<1e-6 and radial<1e-6:
                            offsets.append(10*axial)
                        elif abs(_dot(normal,axis))>.999999 and radial<1e-6:
                            opposite_offsets.append(10*axial)
                        elif abs(_dot(normal,axis))<1e-6 and axial<1e-6:
                            opposite_offsets.append(10*radial)
                        continue
                    if not tangent or not curve.objectType.endswith("Line3D"):
                        continue
                    v=_norm(edge.startVertex.geometry.vectorTo(edge.endVertex.geometry).asArray())
                    if abs(_dot(tangent,v))<.999999:
                        continue
                    delta=[b-a for a,b in zip(point,edge.pointOnEdge.asArray())]
                    if abs(_dot(delta,normal))<1e-6:
                        offsets.append(10*math.hypot(*_cross(delta,tangent)))
                # A chamfer reaching the axis leaves a point instead of a circle.
                if (circle and not offsets and len(probes) == 1
                        and math.isclose(circle[1]*10, p["distance2"], abs_tol=1e-6)
                        and any(abs(t-p["distance"])<1e-5 for t in opposite_offsets)):
                    wrong.append(i)
                elif (any(abs(t-p["distance2"])<1e-5 for t in offsets)
                        and not any(abs(t-p["distance"])<1e-5 for t in offsets)):
                    wrong.append(i)
            return wrong
        reverse=reversed_sides(result)
        if reverse:
            result.deleteMe()
            for i in reverse:
                flips[i]=not flips[i]
            result=build([self.design.findEntityByToken(key)[0] for key in tokens])
            if reversed_sides(result):
                raise ValueError("Chamfer distances on reference faces are reversed")
        return result

    def _chamfer_sides(self, edge, reference):
        normals = []
        for face in edge.faces:
            ok, normal = face.evaluator.getNormalAtPoint(edge.pointOnEdge)
            if not ok:
                raise ValueError("Missing chamfer face normal")
            normals.append(normal.asArray())
        scores = [_dot(v,reference) for v in normals]
        if len(scores)!=2 or math.isclose(*scores,abs_tol=1e-9):
            raise ValueError("Ambiguous chamfer reference direction")
        flip = scores[0] > scores[1]
        point = edge.pointOnEdge.asArray()
        curve=edge.geometry
        circle=tangent=None
        if curve.objectType.split("::")[-1] in ("Circle3D", "Arc3D"):
            circle=(curve.center.asArray(),curve.radius,curve.normal.asArray())
        elif curve.objectType.endswith("Line3D"):
            tangent=_norm(edge.startVertex.geometry.vectorTo(edge.endVertex.geometry).asArray())
        return flip,point,tangent,normals[0 if flip else 1],circle


    def _profile_edges(self, profile, selector, context, curves=None):
        """Match native sketch curves in model coordinates before a solid exists."""
        signatures = []
        if curves is None:
            curves = [segment.sketchEntity for loop in profile.profileLoops for segment in loop.profileCurves]
        for curve in curves:
            geom = curve.worldGeometry
            ev = geom.evaluator
            _, a, b = ev.getParameterExtents()
            _, length = ev.getLengthAtParameter(a, b)
            ok, pts = ev.getStrokes(a, b, max(1e-6, length*1e-6))
            if not ok or len(pts) < 2 or length <= 0:
                continue
            points = [[v * 10 for v in pt.asArray()] for pt in pts]
            pairs = [(p, q, math.dist(p, q)) for p, q in zip(points, points[1:])]
            arc = sum(d for _, _, d in pairs)
            center = [sum((p[i]+q[i])*d for p, q, d in pairs)/(2*arc) for i in range(3)]
            types = {"Line3D":"LINE", "Arc3D":"CIRCLE", "Circle3D":"CIRCLE",
                     "Ellipse3D":"ELLIPSE", "EllipticalArc3D":"ELLIPSE", "NurbsCurve3D":"BSPLINE"}
            signature = dict(kind="edge", geom_type=types[geom.objectType.split("::")[-1]],
                             length=length*10, center=center, start=points[0], end=points[-1],
                             bbox={"min":list(map(min,zip(*points))),"max":list(map(max,zip(*points)))})
            signatures.append((curve, signature))
        selected = self._resolve_signature_matches(signatures, selector, "edge", context)
        return dict(kind="edge", entity=selected[0], entities=selected, curves=selected,
                    selector=selector, source_profile=profile)

    def _emit_selection(self, node, inputs):
        p = node.get("params") or {}
        selector = self._native_selector(p.get("geo_selector") or {})
        kind = str(p.get("target_kind") or selector.get("kind") or "").lower()
        if kind == "edge" and len(inputs) == 1 and inputs[0].get("profile"):
            return self._profile_edges(inputs[0]["profile"], selector, node["node_id"])
        if (kind == "edge" and len(inputs) == 1 and inputs[0].get("curves")
                and all(hasattr(c, "worldGeometry") for c in inputs[0]["curves"])):
            return self._profile_edges(None, selector, node["node_id"], inputs[0]["curves"])
        bodies = self._resolve_bodies(node, inputs)
        if len(inputs) == 1 and inputs[0].get("sheet"):
            bodies = [inputs[0]["sheet"]]
        if len(inputs) == 1 and inputs[0].get("sheets"):
            bodies = inputs[0]["sheets"]
        if not bodies:
            source_id = selector.get("source_node_id") or p.get("source_node_id")
            source_body = self.bodies.get(source_id)
            if source_body:
                bodies = [source_body]
        if kind == "solid":
            entities = self._select_geometry(bodies, selector, kind, node["node_id"]) if selector else bodies
        else:
            collection_name = {"face": "faces", "edge": "edges", "vertex": "vertices"}.get(kind)
            candidates = []
            if collection_name is not None:
                for body in bodies:
                    collection = getattr(body, collection_name)
                    candidates.extend(collection.item(index) for index in range(collection.count))
                if not bodies:
                    for source in inputs:
                        for entity in source.get("entities",[]):
                            if hasattr(entity,collection_name):
                                candidates.extend(getattr(entity,collection_name))
                            elif kind=="vertex" and hasattr(entity,"startVertex"):
                                candidates.extend([entity.startVertex,entity.endVertex])
            elif kind == "wire":
                for value in inputs:
                    if value.get("kind")=="face":
                        candidates.extend(loop for face in value["entities"] for loop in face.loops)
                    profile = value.get("profile") if isinstance(value, dict) else None
                    if profile is not None:
                        loops = profile.profileLoops
                        candidates.extend(loops.item(index) for index in range(loops.count))
                for body in bodies:
                    for face_index in range(body.faces.count):
                        face = body.faces.item(face_index)
                        for loop_index in range(face.loops.count):
                            candidates.append(face.loops.item(loop_index))
            else:
                raise NotImplementedError("Fusion selector kind {}".format(kind))
            if kind == "face" and len(inputs) == 1 and inputs[0].get("sheets"):
                signatures = [(face, self._fusion_signature(face, kind)) for face in candidates]
                entities = self._select_ruled_face(signatures, selector, node["node_id"])
            elif kind in ("edge", "face") and len(bodies) == 1:
                key = (kind, bodies[0].entityToken, bodies[0].revisionId)
                if key not in self.signature_cache:
                    self.signature_cache[key] = [(e,self._fusion_signature(e,kind)) for e in candidates]
                try:
                    entities = self._resolve_signature_matches(self.signature_cache[key], selector, kind, node["node_id"])
                except GSMMatchError:
                    if kind!="edge" or node["node_id"] not in self.grouped_edge_ids:
                        raise
                    return dict(kind=kind,selector=selector,deferred_edge=True)
            else:
                entities = self._select_geometry(candidates, selector, kind, node.get("node_id"))
        if not entities:
            raise RuntimeError("{} selector resolved no {} candidate".format(node.get("node_id"), kind))
        mode = selector.get("mode", "geo_exact")
        if kind != "edge" and mode not in {"all", "all_matching", "many"}:
            entities = entities[:1]
        result = {"entities": entities, "selector": selector, "kind": kind}
        if kind == "wire":
            profiles = []
            if len(inputs) == 1 and inputs[0].get("sheet_translation"):
                result["sheet_translation"] = inputs[0]["sheet_translation"]
            for entity in entities:
                if str(getattr(entity, "objectType", "")).endswith("ProfileLoop"):
                    profile = entity.parentProfile
                    if profile not in profiles:
                        profiles.append(profile)
                elif str(getattr(entity, "objectType", "")).endswith("Profile"):
                    profiles.append(entity)
                elif str(getattr(entity, "objectType", "")).endswith("BRepLoop"):
                    result.setdefault("curves",[]).extend(list(entity.edges))
            if profiles:
                result["profile"] = profiles[0]
                result["profiles"] = profiles
        return result

    def _fusion_signature(self, entity, kind):
        """Build the shared GSM signature used by the FreeCAD and SolidWorks adapters."""
        signature = {"kind": kind, "geom_type": ""}
        if kind == "wire":
            object_type = str(getattr(entity, "objectType", ""))
            if object_type.endswith("BRepLoop"):
                loop = entity
                sketch = None
            elif object_type.endswith("ProfileLoop"):
                face = entity.parentProfile.face
                loops = [candidate for candidate in face.loops if candidate.isOuter == entity.isOuter]
                if len(loops)>1:
                    # ProfileCurve and Profile.face are both in sketch coordinates.
                    boxes = [curve.boundingBox for curve in entity.profileCurves]
                    target = [min(box.minPoint.asArray()[i] for box in boxes) for i in range(3)]
                    target += [max(box.maxPoint.asArray()[i] for box in boxes) for i in range(3)]
                    def same_bounds(candidate):
                        bounds=candidate.boundingBox
                        values=[*bounds.minPoint.asArray(),*bounds.maxPoint.asArray()]
                        return all(abs(a-b)<1e-6 for a,b in zip(values,target))
                    loops = [candidate for candidate in loops if same_bounds(candidate)]
                if len(loops)!=1:
                    raise GSMMatchError("No unique native boundary for the sketch profile loop")
                loop=loops[0]
                sketch = entity.parentProfile.parentSketch
            else:
                raise TypeError("Fusion wire signature requires a BRepLoop or ProfileLoop")
            edges = [loop.edges.item(index) for index in range(loop.edges.count)]
            signature["edge_count"] = len(edges)
            signature["length"] = sum(float(edge.length) * 10.0 for edge in edges)
            signature["geom_type"] = "WIRE"
            box = loop.boundingBox
            if sketch is not None:
                def to_model_mm(point):
                    model = sketch.sketchToModelSpace(point)
                    return [model.x * 10.0, model.y * 10.0, model.z * 10.0]

                # A loop bounding box can include remote NURBS poles. Measure
                # the trimmed boundary in the same world frame as the source.
                world_corners = []
                for edge in edges:
                    evaluator = edge.evaluator
                    _, low, high = evaluator.getParameterExtents()
                    ok, pts = evaluator.getStrokes(low, high, 1e-6)
                    if not ok:
                        raise GSMMatchError("Cannot measure a profile loop edge")
                    world_corners.extend(to_model_mm(point) for point in pts)
                signature["bbox"] = {
                    "min": [min(point[axis] for point in world_corners) for axis in range(3)],
                    "max": [max(point[axis] for point in world_corners) for axis in range(3)],
                }
            else:
                signature["bbox"] = {
                    "min": [box.minPoint.x * 10.0, box.minPoint.y * 10.0, box.minPoint.z * 10.0],
                    "max": [box.maxPoint.x * 10.0, box.maxPoint.y * 10.0, box.maxPoint.z * 10.0],
                }
            if signature["length"] > 0.0:
                weighted = [0.0, 0.0, 0.0]
                for edge in edges:
                    point = _point_mm(self._fusion_signature(edge, "edge")["center"])
                    center = (to_model_mm(point) if sketch is not None else
                              [point.x * 10.0, point.y * 10.0, point.z * 10.0])
                    for axis in range(3):
                        weighted[axis] += center[axis] * float(edge.length) * 10.0
                signature["center"] = [value / signature["length"] for value in weighted]
            signature["closed"] = True
            return signature
        box = getattr(entity, "boundingBox", None)
        geometry = getattr(entity, "geometry", None)
        if geometry is not None:
            raw_type = str(getattr(geometry, "objectType", "")).lower()
            aliases = (
                (("line3d", "infiniteline3d"), "LINE"),
                (("ellipse3d", "ellipticalarc3d"), "ELLIPSE"),
                (("arc3d", "circle3d"), "CIRCLE"),
                (("nurbscurve3d",), "BSPLINE"),
                (("plane",), "PLANE"),
                (("cylinder",), "CYLINDER"),
                (("cone",), "CONE"),
                (("sphere",), "SPHERE"),
                (("torus",), "TORUS"),
                (("nurbssurface",), "BSPLINE"),
            )
            signature["geom_type"] = next(
                (value for keys, value in aliases if raw_type.split("::")[-1] in keys), raw_type
            )
        try:
            signature["bbox"] = {
                "min": [box.minPoint.x * 10.0, box.minPoint.y * 10.0, box.minPoint.z * 10.0],
                "max": [box.maxPoint.x * 10.0, box.maxPoint.y * 10.0, box.maxPoint.z * 10.0],
            }
        except Exception:
            pass
        if kind == "edge":
            signature["length"] = float(entity.length) * 10.0
            start = entity.startVertex.geometry
            end = entity.endVertex.geometry
            signature["start"] = [v * 10 for v in start.asArray()]
            signature["end"] = [v * 10 for v in end.asArray()]
            signature["center"] = [(a+b)/2 for a,b in zip(signature["start"],signature["end"])]
            if signature["geom_type"] == "CIRCLE":
                # Line integral over a circular arc, evaluated along its midpoint radius.
                angle = signature["length"] / (20 * geometry.radius)
                center = geometry.center.asArray()
                evaluator = entity.evaluator
                _, low, high = evaluator.getParameterExtents()
                _, mid = evaluator.getPointAtParameter((low+high)/2)
                factor = math.sin(angle)/angle if angle else 1
                signature["center"] = [10*(c+(m-c)*factor) for c,m in zip(center, mid.asArray())]
            elif signature["geom_type"] not in ("LINE", ""):
                evaluator = entity.evaluator
                _, low, high = evaluator.getParameterExtents()
                ok, points = evaluator.getStrokes(low, high, max(1e-6,entity.length*1e-6))
                if ok and len(points)>1:
                    coords = [pt.asArray() for pt in points]
                    pairs = [(a,b,math.dist(a,b)) for a,b in zip(coords,coords[1:])]
                    length = sum(d for _,_,d in pairs)
                    if length > 0:
                        # BRepEdge.length can underestimate tightly curved trims.
                        signature["length"] = length * 10
                        if (signature["geom_type"] == "BSPLINE" and
                                _circular_strokes(coords, max(1e-7, length * 1e-7))):
                            signature["arc"] = True
                        signature["center"] = [5*sum((a[i]+b[i])*d for a,b,d in pairs)/length for i in range(3)]
        elif kind == "face":
            try:
                signature["area"] = float(entity.area) * 100.0
                point = entity.pointOnFace
                centroid = entity.centroid
                signature["center"] = [centroid.x * 10.0, centroid.y * 10.0, centroid.z * 10.0]
                ok, normal = entity.evaluator.getNormalAtPoint(point)
                if ok:
                    signature["normal"] = [normal.x, normal.y, normal.z]
            except Exception:
                pass
        elif kind == "solid":
            properties = entity.getPhysicalProperties(adsk.fusion.CalculationAccuracy.HighCalculationAccuracy)
            signature["volume"] = properties.volume * 1000
            signature["center"] = [10*v for v in properties.centerOfMass.asArray()]
        elif kind == "vertex":
            try:
                point = entity.geometry
                signature["coordinates"] = [point.x * 10.0, point.y * 10.0, point.z * 10.0]
                signature["center"] = signature["coordinates"]
            except Exception:
                pass
        return signature

    @staticmethod
    def _native_selector(selector):
        # Fusion exposes hyperbolic/parabolic intersections as NurbsCurve3D.
        # Normalize before both single-edge matching and split/merge checks.
        if (selector.get("kind") == "edge"
                and selector.get("geom_type") in {"HYPERBOLA", "PARABOLA"}):
            return dict(selector, geom_type="BSPLINE")
        return selector

    def _select_geometry(self, candidates, selector, kind, context):
        signatures = [(entity, self._fusion_signature(entity, kind)) for entity in candidates]
        return self._resolve_signature_matches(signatures, self._native_selector(selector), kind, context)

    def _select_ruled_face(self, signatures, selector, context):
        # A straight span of a ruled spline sheet can be a native plane.
        # Evaluate as a plane first so the exact check includes both normals.
        required = ("area", "center", "bbox", "normal")
        if selector.get("geom_type") == "BSPLINE" and all(selector.get(k) for k in required):
            plane = dict(selector, geom_type="PLANE")
            signatures = [
                (face, dict(sig, geom_type="BSPLINE"))
                if sig.get("geom_type") == "PLANE" and all(sig.get(k) for k in required)
                and _gsm_score(sig, plane) <= GSM_DEFAULTS.exact else (face, sig)
                for face, sig in signatures
            ]
        return self._resolve_signature_matches(signatures, selector, "face", context)

    def _resolve_signature_matches(self, signatures, selector, kind, context):
        if (kind == "edge" and selector.get("geom_type") in ("ELLIPSE", "BSPLINE", "CIRCLE", "LINE")
                and all(k in selector for k in ("start", "end", "center", "length"))):
            # A conic intersection may be represented by a spline in one kernel.
            # Only admit a different representation at the exact GSM threshold.
            def conic_candidate(sig):
                pair = {sig.get("geom_type"), selector["geom_type"]}
                if pair not in ({"BSPLINE", "ELLIPSE"}, {"BSPLINE", "CIRCLE"}, {"ELLIPSE", "LINE"}):
                    return sig
                if not all(k in sig for k in ("start", "end", "center", "length")):
                    return sig
                other = dict(sig, geom_type=selector["geom_type"])
                return other if _gsm_score(other, selector, GSM_DEFAULTS) <= GSM_DEFAULTS.exact else sig
            signatures = [(edge, conic_candidate(sig)) for edge, sig in signatures]
        if kind == "edge" and selector.get("geom_type") == "CIRCLE":
            signatures = [(edge, dict(sig,geom_type="CIRCLE") if sig.get("arc") else sig)
                          for edge, sig in signatures]
            if (selector.get("start") and selector.get("end") and
                    math.dist(selector["start"], selector["end"]) < 1e-7):
                # Full circles have no distinguished start vertex across kernels.
                signatures = [(edge, {k:v for k,v in sig.items() if k not in ("start","end")})
                              if sig.get("geom_type")=="CIRCLE" and "start" in sig and
                              math.dist(sig["start"],sig["end"]) < 1e-7 else (edge,sig)
                              for edge, sig in signatures]
        try:
            selected = _gsm_select(signatures, selector, context, GSM_DEFAULTS)
            return [selected]
        except GSMMatchError as match_error:
            if kind == "wire":
                self.selection_errors.append(dict(unresolved=[0], sources=[selector],
                                                  candidates=[s for _,s in signatures]))
            # Keep the common split rule for a selector that refers to a chain
            # of edges.
            split_error = None
            if kind == "edge":
                try:
                    # A clamped spline may include a locally straight span.
                    split = _gsm_split(signatures, selector, context, GSM_DEFAULTS, preserve_spline_type=True)
                    if split:
                        return list(split)
                except GSMMatchError as error:
                    split_error = error
            ranked = sorted(
                ((_gsm_score(signature, selector, GSM_DEFAULTS), signature)
                 for _candidate, signature in signatures),
                key=lambda row: row[0],
            )
            nearest = []
            for score, signature in ranked[:3]:
                box = signature.get("bbox", {})
                center = signature.get("center")
                measure_key = {"edge": "length", "face": "area", "solid": "volume"}.get(kind)
                measure = signature.get(measure_key) if measure_key else None
                nearest.append("{} score={} center={} {}={}".format(
                    signature.get("geom_type", "?"),
                    "{:.4g}".format(score) if math.isfinite(score) else "incompatible",
                    center,
                    measure_key or "measure",
                    measure,
                ))
            details = "; nearest candidates: {}".format(" | ".join(nearest)) if nearest else ""
            if split_error:
                details += "; split check: {}".format(split_error)
            raise GSMMatchError("{}{}".format(match_error, details))

    @staticmethod
    def _edge_enclosing_candidate(signatures, selector):
        """Recover a single edge that Fusion lengthened after a prior feature.

        Fusion can extend a straight or circular boundary when a preceding
        fillet changes the adjoining faces.  The source edge then remains a
        strict sub-interval of the native edge.  This fallback is deliberately
        narrow.  It requires one compatible candidate, matching geometry,
        matching center, and a native bounding box that encloses the source
        bounding box.  Ambiguous candidates remain rejected by GSM.
        """
        if selector.get("kind") != "edge":
            return None
        source_box = _gsm_box(selector)
        source_center = _gsm_center(selector)
        source_length = selector.get("length")
        source_geom = _gsm_geom(selector)
        if not source_box or source_center is None or not source_length or not source_geom:
            return None
        scale = _gsm_scale(selector)
        enclosing = []
        for edge, signature in signatures:
            if _gsm_kind(signature) != "edge" or _gsm_geom(signature) != source_geom:
                continue
            candidate_box = _gsm_box(signature)
            candidate_center = _gsm_center(signature)
            candidate_length = signature.get("length")
            if not candidate_box or candidate_center is None or not candidate_length:
                continue
            if candidate_length + 1e-6 < source_length:
                continue
            if any(low > expected_low + 2e-5 * scale or
                   high < expected_high - 2e-5 * scale
                   for (low, high), (expected_low, expected_high)
                   in zip(zip(*candidate_box), zip(*source_box))):
                continue
            if math.dist(candidate_center, source_center) > max(2.0, 0.12 * scale):
                continue
            enclosing.append((edge, signature))
        if len(enclosing) != 1:
            return None
        return enclosing[0][0]

    def _resolve_edges(self, body, selectors, params):
        if not selectors:
            return []
        if isinstance(selectors, dict):
            selectors = [selectors]
        all_edges = [body.edges.item(i) for i in range(body.edges.count)]
        signatures = [(edge, self._fusion_signature(edge, "edge")) for edge in all_edges]
        normalized = []
        for selector in selectors:
            if not isinstance(selector, dict):
                continue
            hint = dict(selector.get("selector_hint") or selector.get("geometry") or selector)
            hint["kind"] = "edge"
            normalized.append(self._native_selector(hint))
        resolved, failed = {}, {}
        for index, selector in enumerate(normalized):
            try:
                resolved[index] = self._resolve_signature_matches(
                    signatures, selector, "edge", "edge selector {}".format(index)
                )
            except GSMMatchError as error:
                fallback = None
                if params.get("radius") is not None or params.get("distance") is not None:
                    fallback = self._edge_enclosing_candidate(signatures, selector)
                if fallback is not None:
                    resolved[index] = [fallback]
                else:
                    failed[index] = error
        token_to_index = {str(edge.entityToken): index for index, edge in enumerate(all_edges)}
        occupied = {token_to_index[str(edge.entityToken)]
                    for group in resolved.values() for edge in group}
        if failed:
            # A long fragment can already have picked the whole arc as a
            # near match. Reconsider it only for a complete, unique chain.
            partial = {i for i,group in resolved.items() if len(group)==1 and "length" in normalized[i]
                       and signatures[token_to_index[str(group[0].entityToken)]][1]["length"]
                       > normalized[i]["length"] + 1e-6}
            try:
                merged = _gsm_merge(signatures, normalized, set(failed),
                                    reserved=occupied,
                                    context="{} edge selectors".format(params.get("node_id", "feature")),
                                    parameters=GSM_DEFAULTS)
                if not merged and partial:
                    locked = {token_to_index[str(e.entityToken)] for i,grp in resolved.items()
                              if i not in partial for e in grp}
                    merged = _gsm_merge(signatures, normalized, set(failed)|partial, reserved=locked,
                                        context="merged arc fragments", parameters=GSM_DEFAULTS)
            except GSMMatchError:
                raise
            for group, candidate_index in merged:
                for selector_index in group:
                    resolved[selector_index] = [all_edges[candidate_index]]
        unresolved = set(failed) - resolved.keys()
        if unresolved:
            self.selection_errors.append({
                "unresolved": sorted(unresolved),
                "sources": normalized,
                "candidates": [signature for _, signature in signatures],
            })
            raise failed[min(unresolved)]
        result = []
        for index in range(len(normalized)):
            for edge in resolved.get(index, []):
                if edge not in result:
                    result.append(edge)
        return result

    def _emit_transform(self, node, inputs):
        p = node.get("params") or {}
        key = node["node_id"]
        if len(inputs) == 1 and inputs[0].get("kind") == "face" and node["op"] == "make_translate_rshape":
            face, = inputs[0]["entities"]
            direction = p["vector"]
            normal = face.geometry.normal.asArray() if face.geometry.objectType.endswith("Plane") else None
            if normal and math.hypot(*_cross(direction, normal)) < 1e-8:
                ok, oriented = face.evaluator.getNormalAtPoint(face.pointOnFace)
                if not ok:
                    raise ValueError("Cannot determine the selected face orientation")
                distance = _dot(direction, oriented.asArray())
                offsets = self.component.features.offsetFeatures
                spec = offsets.createInput(_object_collection([face]), _value_mm(distance),
                                           adsk.fusion.FeatureOperations.NewBodyFeatureOperation, False)
                offset = offsets.add(spec)
                sheet, = [b for b in offset.bodies if not b.isSolid]
                return dict(sheet=sheet, feature=offset, sheet_translation=direction)
        if (node["op"] in ("make_rotate_rshape", "make_translate_rshape") and len(inputs)==1
                and inputs[0].get("profile") and not self._bodies_from(inputs[0])):
            return self._position_section(node, inputs[0])
        if key in self.circular_groups:
            seed, axis, keys = self.circular_groups[key]
            if key not in self.circular_results:
                source, = self._bodies_from(self.values[seed])
                patterns = self.component.features.circularPatternFeatures
                direction = getattr(self.component, "xyz"[axis] + "ConstructionAxis")
                spec = patterns.createInput(_object_collection([source]), direction)
                spec.quantity = adsk.core.ValueInput.createByReal(len(keys)+1)
                spec.totalAngle = adsk.core.ValueInput.createByString("360 deg")
                spec.isSymmetric = False
                feature = patterns.add(spec)
                copies = [b for b in feature.bodies if b != source]
                if len(copies) != len(keys):
                    raise RuntimeError("Fusion did not create the requested circular copies")
                for child, body in zip(keys, copies):
                    self.circular_results[child] = {"body":body, "feature":feature}
            result = self.circular_results[key]
            self.bodies[key] = [result["body"]]
            return result
        if node["op"] == "make_mirror_rshape":
            source = next((value for value in inputs if isinstance(value, dict) and value.get("profile")), None)
            if source is not None:
                return self._mirror_profile(node, source)
            if len(inputs) == 1 and inputs[0].get("entity") and inputs[0].get("sketch"):
                return self._mirror_curve(node, inputs[0]["entity"])
            bodies = self._resolve_bodies(node, inputs)
            if not bodies:
                raise RuntimeError("mirror has no body input")
            origin = _vec(p.get("plane_origin", [0, 0, 0]))
            normal = _norm(_vec(p.get("plane_normal", [1, 0, 0])))
            seed = [1.0, 0.0, 0.0] if abs(normal[0]) < 0.9 else [0.0, 1.0, 0.0]
            x_axis = _norm(_cross(seed, normal))
            y_axis = _norm(_cross(normal, x_axis))
            plane = self._create_plane({"origin": origin, "x_axis": x_axis, "y_axis": y_axis})
            mirror_input = self.component.features.mirrorFeatures.createInput(_object_collection(bodies), plane)
            mirror_input.isCombine = False
            feature = self.component.features.mirrorFeatures.add(mirror_input)
            result_bodies = [b for b in feature.bodies if b not in bodies]
            if not result_bodies:
                raise RuntimeError("mirror feature did not return a body")
            for index, body in enumerate(result_bodies):
                body.name = str(node.get("node_id", "Mirror"))[-70:] + " #{}".format(index + 1)
            self.bodies[node["node_id"]] = result_bodies
            return {"feature": feature, "body": result_bodies[0], "bodies": result_bodies}
        rail = inputs[0] if len(inputs)==1 and inputs[0].get("helix_guide") else None
        sheet = inputs[0].get("sheet") if len(inputs)==1 else None
        bodies = [rail["helix_guide"][0].body] if rail else [sheet] if sheet else self._resolve_bodies(node, inputs)
        if not bodies:
            raise RuntimeError("transform has no body input")
        entities = _object_collection(bodies)
        transform = adsk.core.Matrix3D.create()
        if (node["op"] == "make_rotate_rshape"
                and abs(math.remainder(float(p["angle"]), 360.0)) <= 1e-12):
            # Fusion rejects identity moves. Keep the branch isolated as for
            # an ordinary rotation, without adding an empty Move feature.
            if rail or sheet:
                return dict(inputs[0])
            copy = self.component.features.copyPasteBodies.add(entities)
            copies = list(copy.bodies)
            self.bodies[key] = copies
            return dict(body=copies[0], bodies=copies, feature=copy, identity_transform=True)
        if node["op"] == "make_translate_rshape":
            vector = p.get("vector", p.get("translation", [0, 0, 0]))
            if math.sqrt(sum(float(value) ** 2 for value in vector)) <= 1e-12:
                if rail:
                    return dict(rail)
                if sheet:
                    return dict(inputs[0])
                self.bodies[node["node_id"]] = bodies
                return {"body": bodies[0], "bodies": bodies, "identity_transform": True}
            transform.translation = adsk.core.Vector3D.create(*(float(value) / 10.0 for value in vector))
        elif node["op"] == "make_rotate_rshape":
            axis = _vector(p.get("axis", [0, 0, 1]))
            transform.setToRotation(math.radians(float(p.get("angle", 0))), axis, _point_mm(p.get("origin", [0, 0, 0])))
        else:
            raise NotImplementedError("unsupported transform {}".format(node["op"]))
        # SimpleCAD transforms are value-producing operations. Fusion Move
        # Features consume and move their input bodies, so copy each branch
        # first to preserve sibling nodes in the operation DAG.
        copy_feature = self.component.features.copyPasteBodies.add(entities)
        copied_bodies = [copy_feature.bodies.item(index) for index in range(copy_feature.bodies.count)]
        if len(copied_bodies) != len(bodies):
            raise RuntimeError("Fusion body copy returned {} bodies for {} inputs".format(len(copied_bodies), len(bodies)))
        move_input = self.component.features.moveFeatures.createInput2(_object_collection(copied_bodies))
        refs = node.get("param_exprs", {})
        if node["op"] == "make_rotate_rshape" and refs.get("angle"):
            origin = p.get("origin", [0, 0, 0])
            direction = _norm(_vec(p["axis"]))
            endpoint = [x + 10 * d for x, d in zip(origin, direction)]
            guide = self._curve_sketch(node, [origin, endpoint])
            axis_line = guide.sketchCurves.sketchLines.addByTwoPoints(
                guide.modelToSketchSpace(_point_mm(origin)), guide.modelToSketchSpace(_point_mm(endpoint)))
            axis_line.isConstruction = True
            axis_line.isFixed = True
            defined = move_input.defineAsRotate(axis_line, self._angle_parameter_input(node,"angle",p["angle"]))
        elif node["op"] == "make_translate_rshape" and refs.get("vector"):
            distances = [adsk.core.ValueInput.createByString(self.expr.render(ref, value)) if ref
                         else _value_mm(value) for value, ref in zip(vector, refs["vector"])]
            defined = move_input.defineAsTranslateXYZ(*distances, True)
        else:
            defined = move_input.defineAsFreeMove(transform)
        if not defined:
            raise RuntimeError("Fusion rejected transform definition")
        feature = self.component.features.moveFeatures.add(move_input)
        result_bodies = [feature.bodies.item(index) for index in range(feature.bodies.count)]
        if not result_bodies:
            raise RuntimeError("transform feature did not return a result body")
        if sheet:
            return dict(sheet=result_bodies[0], feature=feature, sheet_translation=p.get("vector"))
        if rail:
            ribbon = result_bodies[0]
            start, end = rail["helix_start"].copy(), rail["helix_end"].copy()
            start.transformBy(transform)
            end.transformBy(transform)
            edge = self._helix_edge(ribbon, start, end)
            path = adsk.fusion.Path.create(edge, adsk.fusion.ChainedCurveOptions.noChainedCurves)
            return dict(path=path, curves=[edge], helix_guide=list(ribbon.faces), helix_start=start, helix_end=end)
        for index, body in enumerate(result_bodies):
            body.name = str(node.get("node_id", "Transform"))[-70:] + " #{}".format(index + 1)
        self.bodies[node["node_id"]] = result_bodies
        return {"feature": feature, "body": result_bodies[0], "bodies": result_bodies}

    def _mirror_point(self, point, origin, normal):
        vector = [coord * 10.0 - offset for coord, offset in zip(point.asArray(), origin)]
        distance = _dot(vector, normal)
        return _point_mm([point.x * 10.0 - 2.0 * distance * normal[0],
                          point.y * 10.0 - 2.0 * distance * normal[1],
                          point.z * 10.0 - 2.0 * distance * normal[2]])

    def _position_section(self, node, source):
        """Apply consecutive rigid transforms once, in source order, to a planar section."""
        transform = adsk.core.Matrix3D.create()
        p = node["params"]
        if node["op"] == "make_rotate_rshape":
            transform.setToRotation(math.radians(p["angle"]), adsk.core.Vector3D.create(*p["axis"]),
                                    _point_mm(p.get("origin", [0,0,0])))
        else:
            if not any(p["vector"]) and not source.get("section_transforms"):
                return source
            transform.translation = adsk.core.Vector3D.create(*(x/10 for x in p["vector"]))
        transforms = source.get("section_transforms", []) + [transform]
        if node["node_id"] in self.section_intermediates:
            return dict(source, section_transforms=transforms)
        profile = source["profile"]
        original = profile.parentSketch
        def position(x, y):
            point = original.sketchToModelSpace(adsk.core.Point3D.create(x,y,0))
            for step in transforms:
                point.transformBy(step)
            return point
        o,x,y = position(0,0),position(1,0),position(0,1)
        u,v = o.vectorTo(x),o.vectorTo(y)
        normal = u.crossProduct(v)
        offset = sum(a*b for a,b in zip(o.asArray(), normal.asArray()))*10
        frame = dict(origin=[round(c*offset,10) for c in normal.asArray()],
                     x_axis=[round(c,12) for c in u.asArray()], y_axis=[round(c,12) for c in v.asArray()])
        sketch = self.component.sketches.add(self._create_plane(frame))
        sketch.name = node["node_id"][-80:]
        o,x,y = [sketch.modelToSketchSpace(pt) for pt in (o,x,y)]
        u,v = o.vectorTo(x),o.vectorTo(y)
        local = adsk.core.Matrix3D.create()
        local.setWithCoordinateSystem(o, u, v, u.crossProduct(v))
        curves = _object_collection([pc.sketchEntity for loop in profile.profileLoops for pc in loop.profileCurves])
        original.copy(curves, local, sketch)
        if sketch.profiles.count != 1:
            raise RuntimeError("Transformed section must have one closed region")
        return dict(profile=sketch.profiles.item(0),sketch=sketch,curves=list(sketch.sketchCurves))

    def _mirror_curve(self, node, curve):
        origin = _vec(node["params"]["plane_origin"])
        normal = _norm(_vec(node["params"]["plane_normal"]))
        def reflected(point):
            return [10*x for x in self._mirror_point(point, origin, normal).asArray()]
        geometry = curve.worldGeometry
        if geometry.objectType.endswith("NurbsCurve3D"):
            params = dict(control_points=[reflected(p) for p in geometry.controlPoints],
                          knots=geometry.knots, weights=geometry.getData()[5] if geometry.isRational else None,
                          degree=geometry.degree, periodic=geometry.isPeriodic)
            return self._emit_edge_geometry(dict(node, op="make_spline_redge", params=params))
        if geometry.objectType.split("::")[-1] in ("Line3D", "Arc3D"):
            params = dict(start=reflected(geometry.startPoint), end=reflected(geometry.endPoint))
            if geometry.objectType.endswith("Line3D"):
                return self._emit_edge_geometry(dict(node, op="make_line_redge", params=params))
            _, a, b = geometry.evaluator.getParameterExtents()
            _, mid = geometry.evaluator.getPointAtParameter((a+b)/2)
            params["middle"] = reflected(mid)
            return self._emit(dict(node, op="make_three_point_arc_redge", params=params, inputs=[]))
        raise NotImplementedError(f"Unsupported reflected curve {geometry.objectType}")

    def _mirror_profile(self, node, source):
        profile = source["profile"]
        source_sketch = source.get("sketch") or getattr(profile, "parentSketch", None)
        if source_sketch is None:
            raise RuntimeError("mirror profile has no parent sketch")
        sketch_id = self._sketch_id(source_sketch)
        plane = self.planes.get(sketch_id) if sketch_id else None
        if plane is None:
            raise RuntimeError("mirror profile sketch plane is unavailable")
        mirror_origin = _vec((node.get("params") or {}).get("plane_origin", [0, 0, 0]))
        mirror_normal = _norm(_vec((node.get("params") or {}).get("plane_normal", [1, 0, 0])))
        source_origin_cm = source_sketch.sketchToModelSpace(adsk.core.Point3D.create(0, 0, 0))
        source_x_cm = source_sketch.sketchToModelSpace(adsk.core.Point3D.create(1, 0, 0))
        source_y_cm = source_sketch.sketchToModelSpace(adsk.core.Point3D.create(0, 1, 0))
        reflected_frame = [self._mirror_point(point, mirror_origin, mirror_normal)
                           for point in (source_origin_cm, source_x_cm, source_y_cm)]
        reflected_origin = [reflected_frame[0].x * 10, reflected_frame[0].y * 10, reflected_frame[0].z * 10]
        reflected_x = [reflected_frame[1].x - reflected_frame[0].x,
                       reflected_frame[1].y - reflected_frame[0].y,
                       reflected_frame[1].z - reflected_frame[0].z]
        reflected_y = [reflected_frame[2].x - reflected_frame[0].x,
                       reflected_frame[2].y - reflected_frame[0].y,
                       reflected_frame[2].z - reflected_frame[0].z]
        target_plane = self._create_plane({"origin": reflected_origin, "x_axis": reflected_x, "y_axis": reflected_y})
        target = self.component.sketches.add(target_plane)
        target.name = "{} mirror".format(source_sketch.name)
        self._set_sketch_frame(target, "mirror_{}".format(node["node_id"]),
                               {"origin": reflected_origin, "x_axis": reflected_x, "y_axis": reflected_y})
        curves = source_sketch.sketchCurves

        def reflected_sketch_point(point):
            model_point = source_sketch.sketchToModelSpace(point)
            mirrored_model = self._mirror_point(model_point, mirror_origin, mirror_normal)
            return target.modelToSketchSpace(mirrored_model)

        for index in range(curves.count):
            entity = curves.item(index)
            if getattr(entity, "isConstruction", False):
                continue
            if str(getattr(entity, "objectType", "")).endswith("SketchLine"):
                a = reflected_sketch_point(entity.startSketchPoint.geometry)
                b = reflected_sketch_point(entity.endSketchPoint.geometry)
                target.sketchCurves.sketchLines.addByTwoPoints(a, b)
                continue
            geometry = getattr(entity, "geometry", None)
            if entity.objectType.endswith("SketchArc"):
                ev = geometry.evaluator
                _, low, high = ev.getParameterExtents()
                _, mid = ev.getPointAtParameter((low + high) / 2)
                target.sketchCurves.sketchArcs.addByThreePoints(
                    reflected_sketch_point(geometry.startPoint), reflected_sketch_point(mid),
                    reflected_sketch_point(geometry.endPoint))
                continue
            if geometry is not None and str(getattr(geometry, "objectType", "")).endswith("NurbsCurve3D"):
                control_points = [reflected_sketch_point(point) for point in geometry.controlPoints]
                try:
                    if geometry.isRational:
                        data = geometry.getData()
                        weights = list(data[5])
                        mirrored = adsk.core.NurbsCurve3D.createRational(control_points, geometry.degree,
                                                                        geometry.knots, weights, geometry.isPeriodic)
                    else:
                        mirrored = adsk.core.NurbsCurve3D.createNonRational(control_points, geometry.degree,
                                                                            geometry.knots, geometry.isPeriodic)
                    target.sketchCurves.sketchFixedSplines.addByNurbsCurve(mirrored)
                except Exception as error:
                    raise RuntimeError("mirror NURBS curve failed: {}".format(error)) from error
                continue
            raise NotImplementedError("mirror geometry type {}".format(getattr(entity, "objectType", type(entity).__name__)))
        if target.profiles.count == 0:
            raise RuntimeError("mirrored sketch has no closed profile")
        mirrored_profile = target.profiles.item(0)
        return {"profile": mirrored_profile, "sketch": target, "curves": target.sketchCurves}

    def _emit_pattern(self, node, inputs):
        p = node.get("params") or {}
        bodies = self._resolve_bodies(node, inputs)
        if not bodies:
            raise RuntimeError("pattern has no body input")
        raise NotImplementedError("pattern direction/axis construction is not available for this input variant")

    def _emit_tag(self, node, inputs):
        p = node.get("params") or {}
        tag = p.get("tag") or p.get("name") or p.get("tag_binding",{}).get("tag")
        result = inputs[0] if inputs else None
        entity = self._body_from(result)
        if entity is not None and tag:
            attrs = entity.attributes
            attrs.add("SimpleCADAPI", _safe_name(tag), str(tag))
        return dict(result or {},tag=tag)

    def _emit_workplane(self, node, inputs):
        p = node.get("params") or {}
        base = self.component.xYConstructionPlane
        planes=self.component.constructionPlanes
        if node["op"]=="make_workplane_from_face_rworkplane" and inputs and inputs[0].get("entities"):
            face,=inputs[0]["entities"]
            spec=planes.createInput()
            spec.setByOffset(face,self._parameter_input(node,"offset",p.get("offset",0)))
            plane=planes.add(spec)
        elif node["op"]=="make_workplane_from_axis_rworkplane" and inputs and inputs[0].get("entity"):
            # The recorded x-axis is the rotation axis. Undo the recorded angle
            # to recover the reference plane used by SimpleCADAPI.
            frame=p["frame"]
            x,y=frame["x_axis"],frame["y_axis"]
            normal=_norm(_cross(x,y))
            angle=math.radians(p["angle"])
            zero_y=[math.cos(angle)*a-math.sin(angle)*b for a,b in zip(y,normal)]
            base=self._create_plane(dict(origin=frame["origin"],x_axis=x,y_axis=zero_y))
            spec=planes.createInput()
            spec.setByAngle(inputs[0]["entity"],self._angle_parameter_input(node,"angle",p["angle"]),base)
            plane=planes.add(spec)
            if abs(_dot(plane.geometry.normal.asArray(),normal))<1-1e-8:
                raise ValueError("The rotated construction plane does not match the recorded source normal")
        elif node["op"] == "make_workplane_offset_rworkplane" and not isinstance(p.get("offset"), (list, tuple)):
            base = next((value.get("plane") for value in inputs if isinstance(value, dict) and value.get("plane")), base)
            offset = self.component.constructionPlanes.createInput()
            offset.setByOffset(base,self._parameter_input(node,"offset",p.get("offset",0)))
            plane = self.component.constructionPlanes.add(offset)
        else:
            plane = self._create_plane(p.get("frame") or p.get("plane") or native.frame(p["origin"],p["normal"],p.get("x_dir")))
        return {"plane": plane}


def _recompute(design):
    if not design.computeAll():
        raise RuntimeError("Fusion could not recompute the timeline")
    for item in design.timeline:
        feature = item.entity
        if getattr(feature, "healthState", None) == adsk.fusion.FeatureHealthStates.ErrorFeatureHealthState:
            raise RuntimeError(f"{feature.name}: {feature.errorOrWarningMessage}")


def _bodies_valid(design):
    component = design.rootComponent
    rows = []
    for index in range(component.bRepBodies.count):
        body = component.bRepBodies.item(index)
        try:
            solids = int(body.lumps.count)
            props = body.getPhysicalProperties(adsk.fusion.CalculationAccuracy.HighCalculationAccuracy)
            volume = float(props.volume)
            rows.append({"name": str(body.name), "valid": bool(body.isValid and body.isSolid), "solid_count": solids, "volume_cm3": volume})
        except Exception as error:
            rows.append({"valid": False, "error": str(error)})
    return rows


def run_manifest_case(manifest_path, case_dir, case_name, *, trace_geometry=False):
    """Build, save, reopen and export one graph. Safe to call from an API script."""
    app = adsk.core.Application.get()
    case_dir = Path(case_dir)
    case_dir.mkdir(parents=True, exist_ok=True)
    document = None
    reopened = None
    staging = tempfile.TemporaryDirectory(prefix="scaf_")
    report = {"model": case_name, "ok": False, "fallback": False,
              "documents_before": app.documents.count, "timings_s": {}}
    last = time.perf_counter()

    def elapsed(stage):
        nonlocal last
        now = time.perf_counter()
        report["timings_s"][stage] = round(now - last, 4)
        last = now

    try:
        manifest = json.loads(Path(manifest_path).read_text(encoding="utf-8"))
        bind_rotations(manifest)
        units = manifest.get("definitions")
        if units is None and "graph" in manifest:
            units = [{"definition_id": manifest.get("model"),
                      "graph": manifest["graph"],
                      "expression_graph": manifest.get("expression_graph", {})}]
        if units is None:
            units = manifest["units"] if isinstance(manifest.get("units"),list) else []
        if len(units) != 1:
            raise ValueError("single-part Fusion runner expects exactly one definition, got {}".format(len(units)))
        document = app.documents.add(adsk.core.DocumentTypes.FusionDesignDocumentType)
        design = adsk.fusion.Design.cast(document.products.itemByProductType("DesignProductType"))
        elapsed("new_document")
        design.designType = adsk.fusion.DesignTypes.ParametricDesignType
        builder = FusionGraphRebuilder(design)
        builder.trace_geometry = trace_geometry
        builder.progress_path = case_dir / "fusion-progress.json"
        final_ids = manifest.get("result_node_ids") or manifest.get("result_node_id") or units[0].get("result_node_ids", [])
        if isinstance(final_ids, str):
            final_ids = [final_ids]
        rebuild = builder.rebuild(units[0]["graph"], units[0].get("expression_graph"), final_ids)
        elapsed("build")
        expected_names = set()
        for node_id in final_ids:
            value = builder.values.get(str(node_id))
            expected_names.update(str(body.name) for body in builder._bodies_from(value))
        f3d_path = str(case_dir / "result.f3d")
        local_archive = str(Path(staging.name) / "model.f3d")
        if not design.exportManager.execute(design.exportManager.createFusionArchiveExportOptions(local_archive)):
            raise RuntimeError("Fusion F3D export returned false")
        shutil.copyfile(local_archive, f3d_path)
        report.update(rebuild=rebuild, f3d_path=f3d_path,
                      manifest_sha256=hashlib.sha256(Path(manifest_path).read_bytes()).hexdigest(),
                      baseline_f3d_sha256=hashlib.sha256(Path(f3d_path).read_bytes()).hexdigest(),
                      baseline_bodies=_bodies_valid(design), feature_tree_saved=True)
        elapsed("save_f3d")
        document.close(False)
        document = None
        elapsed("close_original")
        reopen_options = app.importManager.createFusionArchiveImportOptions(local_archive)
        reopened = app.importManager.importToNewDocument(reopen_options)
        reopened_design = adsk.fusion.Design.cast(reopened.products.itemByProductType("DesignProductType"))
        elapsed("reopen")
        if reopened_design is None:
            raise RuntimeError("F3D reopened without a Fusion design")
        _recompute(reopened_design)
        body_evidence = _bodies_valid(reopened_design)
        elapsed("recompute")
        reopened_step = str(case_dir / "reopened.step")
        local_step = str(Path(staging.name) / "model.step")
        if not reopened_design.exportManager.execute(reopened_design.exportManager.createSTEPExportOptions(local_step)):
            raise RuntimeError("reopened STEP export returned false")
        shutil.copyfile(local_step, reopened_step)
        elapsed("export_step")
        rr_bodies = [row for row in body_evidence if row.get("name") in expected_names]
        report.update(ok=True, reopened_bodies=body_evidence,
                      reopened_timeline_count=int(reopened_design.timeline.count),
                      reopened_sketch_count=int(reopened_design.rootComponent.sketches.count),
                      reopened_step_path=reopened_step,
                      reopened_step_sha256=hashlib.sha256(Path(reopened_step).read_bytes()).hexdigest(),
                      rr_target_bodies=rr_bodies,
                      expected_result_body_count=len(expected_names),
                      rr_pass=(len(rr_bodies) == len(body_evidence) == len(expected_names) == len(report["baseline_bodies"]) == 1
                               and all(row.get("valid") and row.get("solid_count", 0) == 1
                                       and row.get("volume_cm3", 0) > 0 for row in rr_bodies + report["baseline_bodies"])))
        if not report["rr_pass"]:
            report["error"] = "Target must be one valid solid before and after reopening"
        reopened.close(False)
        reopened = None
        elapsed("close_reopened")
        if builder.progress_path is not None:
            _write_json(builder.progress_path, {
                "status": "complete", "completed_nodes": rebuild["nodes"],
                "total_nodes": rebuild["nodes"], "rr_pass": report["rr_pass"],
            })
    except Exception as error:
        report.update(error=str(error), traceback=traceback.format_exc())
        if "builder" in locals() and builder.progress_path is not None:
            report["diagnostics"] = builder.node_errors
            report["selection_errors"] = builder.selection_errors
            if trace_geometry:
                report["node_reports"] = builder.node_reports
            report["constraint_fallbacks"] = builder.constraint_fallbacks
            _write_json(builder.progress_path, {
                "status": "failed", "completed_nodes": len(builder.node_reports),
                "total_nodes": len(units[0]["graph"].get("nodes", [])) if "units" in locals() and units else None,
                "error": str(error),
            })
    finally:
        for active in (reopened, document):
            if active is not None:
                try:
                    active.close(False)
                except Exception:
                    pass
        staging.cleanup()
        report["documents_after"] = app.documents.count
    _write_json(case_dir / "fusion-rebuild.json", report)
    return report


__all__ = ["FusionGraphRebuilder", "run_manifest_case"]
