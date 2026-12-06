"""The sketch document: validation, the code it becomes, and the solve a canvas asks for."""

from __future__ import annotations

import inspect

import pytest

import simplecadapi as scad
from simplecadapi.editor import sketch_doc as S
from simplecadapi.editor import features as F
from test_editor_features import HOLE_SKETCH, RECT_SKETCH


def test_every_constraint_matches_the_sdk_function_it_renders_to():
    """The drift test for the sketch layer: the target names and the extras are the real keyword parameters."""
    for kind, (targets, unit, extras) in S.CONSTRAINTS.items():
        names = set(inspect.signature(getattr(scad, f"constrain_{kind}_rsketch")).parameters)
        assert set(targets) <= names, kind
        assert set(extras) <= names, kind
        assert ("value" in names) == (unit is not None), kind


def test_the_solve_reports_solved_geometry_without_recording_anything():
    result = S.solve(RECT_SKETCH)
    assert result["status"] == "solved" and result["dof"] == 0
    assert result["points"]["b"] == pytest.approx([40.0, 0.0], abs=1e-6) and result["points"]["c"] == pytest.approx([40.0, 20.0], abs=1e-6)
    profile = result["profiles"][0]
    assert profile["index"] == 0 and profile["closed"] and sorted(profile["entity_ids"]) == sorted(e["id"] for e in RECT_SKETCH["entities"])
    assert result["unusable"] == []


def test_an_underconstrained_or_conflicting_sketch_is_an_answer_not_an_error():
    loose = {**RECT_SKETCH, "constraints": RECT_SKETCH["constraints"][:3]}
    under = S.solve(loose)
    assert under["status"] == "underconstrained" and under["dof"] > 0
    conflict = {**RECT_SKETCH, "constraints": [*RECT_SKETCH["constraints"], {"kind": "length", "targets": ["l0"], "value": 55.0}]}
    answer = S.solve(conflict)
    assert answer["status"] in ("conflicting", "failed") or any(d["severity"] != "info" for d in answer["diagnostics"])


def test_a_hundred_solves_are_fast_enough_for_a_drag():
    import time

    start = time.perf_counter()
    for _ in range(100):
        S.solve(HOLE_SKETCH)
    assert (time.perf_counter() - start) / 100 < 0.05  # well under a frame at 20 fps, with the profiles included


@pytest.mark.parametrize(
    "mutate, message",
    [
        (lambda d: d["points"].append({"id": "a", "x": 1, "y": 1}), "used twice"),
        (lambda d: d["points"].append({"id": "Bad Id", "x": 1, "y": 1}), "lowercase"),
        (lambda d: d["entities"].append({"id": "x", "kind": "line", "start": "a", "end": "nope"}), "not a point"),
        (lambda d: d["entities"].append({"id": "x", "kind": "spline"}), "unknown entity"),
        (lambda d: d["constraints"].append({"kind": "length", "targets": ["l0"], "value": "ten"}), "a number is required"),
        (lambda d: d["constraints"].append({"kind": "length", "targets": ["l0"], "value": -1}), "greater than zero"),
        (lambda d: d["constraints"].append({"kind": "parallel", "targets": ["l0"]}), "needs 2 target"),
        (lambda d: d["constraints"].append({"kind": "horizontal", "targets": ["l0; import os"]}), "not a point or entity"),
        (lambda d: d["constraints"].append({"kind": "explode", "targets": []}), "unknown constraint"),
    ],
)
def test_a_bad_document_is_refused_before_it_can_reach_code(mutate, message):
    import copy

    doc = copy.deepcopy(RECT_SKETCH)
    mutate(doc)
    with pytest.raises(S.SketchError, match=message):
        S.validate(doc)


def test_a_sketch_on_a_face_frame_extrudes_along_its_normal():
    import copy

    from simplecadapi.editor import features as F

    frame = {"origin": [10.0, 0.0, 0.0], "x_axis": [0.0, 1.0, 0.0], "y_axis": [0.0, 0.0, 1.0]}
    doc = copy.deepcopy(RECT_SKETCH)
    doc["plane"] = frame
    assert S.plane_normal(S.validate(doc)["plane"]) == [1.0, 0.0, 0.0]
    solved = S.solve(doc)
    assert solved["status"] == "solved" and len(solved["profiles"]) == 1 and solved["profiles"][0]["closed"]
    with scad.GraphSession(graph_id="face-sketch"):
        scope: dict = {"scad": scad}
        sketch = F.render_feature("sketch", "outline", {"sketch": doc}, bodies={})
        exec("\n".join(sketch.params), scope)
        exec(sketch.feature, scope)
        extrude = F.render_feature("extrude_sketch", "tab", {"profile": "outline", "direction": "normal", "distance": 4.0}, bodies={"outline": "face"}, env={"profile_normals": {"outline": S.plane_normal(S.validate(doc)["plane"])}})
        exec("\n".join(extrude.params), scope)
        exec(extrude.feature, scope)
        center = scope["tab"].get_center()
        assert center.x == pytest.approx(12.0) and scope["tab"].get_volume() == pytest.approx(40 * 20 * 4)
    for bad in ({"origin": [0, 0, 0], "x_axis": [1, 0, 0], "y_axis": [1, 0, 0]}, {"origin": [0, 0], "x_axis": [1, 0, 0], "y_axis": [0, 1, 0]}, {"origin": [0, 0, 0], "x_axis": [2, 0, 0], "y_axis": [0, 1, 0]}):
        with pytest.raises(S.SketchError):
            S.validate({**RECT_SKETCH, "plane": bad})


def test_the_solve_lists_the_sdks_profiles_and_says_why_an_edge_set_is_none():
    """One source of truth: the indices the editor draws and extrudes are the ones the SDK's promotion takes."""
    doc = {
        "plane": "XY",
        "points": [{"id": i, "x": x, "y": y} for i, x, y in [("a", 0, 0), ("b", 20, 0), ("c", 20, 10), ("d", 0, 10), ("e", 5, 20), ("o", 50, 5)]],
        "entities": [
            {"id": "l1", "kind": "line", "start": "a", "end": "b"},
            {"id": "l2", "kind": "line", "start": "b", "end": "c"},
            {"id": "l3", "kind": "line", "start": "c", "end": "d"},
            {"id": "l4", "kind": "line", "start": "d", "end": "a"},
            {"id": "l5", "kind": "line", "start": "d", "end": "e"},
            {"id": "c1", "kind": "circle", "center": "o", "radius": 3},
        ],
        "constraints": [],
    }
    result = S.solve(doc)
    assert [p["id"] for p in result["profiles"]] == ["c1"]  # the branched rectangle offers none
    assert any("branch point 'd'" in text for text in result["unusable"])
    listed = scad.inspect_sketch_rsketchprofiles(sketch=S.to_sketch(doc), strict=False)
    assert listed["profiles"] == result["profiles"]
    sketch = S.to_sketch(doc)
    face = scad.make_face_from_sketch_rface(sketch=sketch, profile=result["profiles"][0]["index"])
    assert face.get_area() == pytest.approx(3.14159265 * 9, rel=1e-6)


def test_a_bspline_is_a_sketch_entity_the_sdk_draws_and_a_face_can_be_made_of():
    doc = {
        "plane": "XY",
        "points": [{"id": f"p{i}", "x": x, "y": y} for i, (x, y) in enumerate([(0, 0), (10, 10), (20, 0), (30, 10), (40, 0)])],
        "entities": [
            {"id": "s1", "kind": "bspline", "start": "p0", "end": "p4", "control_points": ["p0", "p1", "p2", "p3", "p4"], "degree": 3},
            {"id": "l1", "kind": "line", "start": "p4", "end": "p0"},
        ],
        "constraints": [],
    }
    solved = S.solve(doc)
    assert [p["entity_ids"] for p in solved["profiles"]] == [["s1", "l1"]]
    curve = solved["curves"]["s1"]
    assert len(curve["points"]) == 64 and curve["points"][0] == pytest.approx([0.0, 0.0]) and curve["points"][-1] == pytest.approx([40.0, 0.0])
    assert len(curve["curvatures"]) == 64
    params, lines = S.render("wave", S.validate(doc))
    assert any("add_bspline_rsketch(" in line and 'control_points=["p0", "p1", "p2", "p3", "p4"], degree=3' in line for line in lines)
    assert S.from_sketch(S.to_sketch(doc), doc)["entities"][0]["control_points"] == ["p0", "p1", "p2", "p3", "p4"]
    face = scad.make_face_from_sketch_rface(sketch=S.to_sketch(doc), profile=0)
    assert face.get_area() > 100
    with pytest.raises(S.SketchError, match="at least 4 control points"):
        S.validate({**doc, "entities": [{"id": "s1", "kind": "bspline", "start": "p0", "end": "p2", "control_points": ["p0", "p1", "p2"], "degree": 3}]})


def _circles(count: int, radius: float = 5.0, first: int = 0) -> dict:
    """A wire sketch of *count* free circles in a row (ids ``k<i>``)."""
    return {
        "plane": "XY",
        "output": "wire",
        "points": [{"id": f"c{i}", "x": 30.0 * i, "y": 0.0} for i in range(first, first + count)],
        "entities": [{"id": f"k{i}", "kind": "circle", "center": f"c{i}", "radius": radius} for i in range(first, first + count)],
        "constraints": [],
    }


def test_a_wire_sketch_exposes_every_loop_under_a_name_that_is_never_renumbered():
    doc = S.validate_current(_circles(4))
    assert [(loop["id"], loop["name"]) for loop in doc["loops"]] == [("k0", "loop1"), ("k1", "loop2"), ("k2", "loop3"), ("k3", "loop4")]
    assert doc["loop_next"] == 5 and "profile" not in doc and "inner" not in doc  # no chosen profile in a wire document
    # a loop deleted: the others keep their names, and the number it had is not given again
    fewer = {**doc, "points": doc["points"][:1] + doc["points"][2:], "entities": doc["entities"][:1] + doc["entities"][2:]}
    after = S.validate_current(fewer)
    assert [loop["name"] for loop in after["loops"]] == ["loop1", "loop3", "loop4"] and after["loop_next"] == 5
    # a loop drawn later takes the next free number
    more = {**after, "points": [*after["points"], {"id": "c9", "x": 300.0, "y": 0.0}], "entities": [*after["entities"], {"id": "k9", "kind": "circle", "center": "c9", "radius": 5.0}]}
    final = S.validate_current(more)
    assert [(loop["id"], loop["name"]) for loop in final["loops"]] == [("k0", "loop1"), ("k2", "loop3"), ("k3", "loop4"), ("k9", "loop5")]
    assert final["loop_next"] == 6
    # the solve says the same to a canvas that is still drawing
    answer = S.solve(more)
    assert answer["loops"] == final["loops"] and answer["loop_next"] == 6


def test_a_face_sketch_keeps_its_profile_and_has_no_loops():
    face = S.validate({**_circles(2), "output": "face", "profile": 1, "loops": [{"id": "k0", "name": "loop1"}]})
    assert face["profile"] == 1 and face["inner"] == [] and "loops" not in face and "output" not in face
    with pytest.raises(S.SketchError, match="loopN"):
        S.validate({**_circles(1), "loops": [{"id": "k0", "name": "first"}]})
    with pytest.raises(S.SketchError, match="listed twice"):
        S.validate({**_circles(2), "loops": [{"id": "k0", "name": "loop1"}, {"id": "k1", "name": "loop1"}]})


def test_the_cell_of_a_wire_sketch_binds_one_wire_per_loop_and_a_chain_is_one_too():
    doc = _circles(3)
    doc["points"] += [{"id": "a", "x": 0.0, "y": 50.0}, {"id": "b", "x": 20.0, "y": 50.0}, {"id": "c", "x": 20.0, "y": 70.0}]
    doc["entities"] += [{"id": "l1", "kind": "line", "start": "a", "end": "b"}, {"id": "l2", "kind": "line", "start": "b", "end": "c"}]
    rendered = F.render_feature("sketch", "rings", {"sketch": doc}, bodies={})
    assert rendered.produces == "wire"
    assert [line.split(" = ")[0] for line in rendered.feature.splitlines() if "make_wire_from_sketch_rwire" in line] == ["rings_loop1", "rings_loop2", "rings_loop3", "rings_loop4"]
    scope: dict = {"scad": scad}
    exec(rendered.feature, scope)  # noqa: S102 - the code under test is ours
    wires = [scope[f"rings_loop{i}"] for i in range(1, 5)]
    assert all(isinstance(wire, scad.Wire) for wire in wires)
    assert [wire.is_closed() for wire in wires] == [True, True, True, False]
    assert "rings" not in scope  # no single variable stands for the sketch: each loop has its own
    # nothing drawn yet: a cell with no wire at all, not an error
    empty = F.render_feature("sketch", "blank", {"sketch": {"plane": "XY", "output": "wire", "points": [], "entities": [], "constraints": []}}, bodies={})
    exec(empty.feature, {"scad": scad})  # noqa: S102


def test_a_loft_takes_loop_one_of_each_sketch_and_the_other_loops_make_more_solids():
    upper = {**_circles(2, radius=8.0), "plane": {"origin": (0, 0, 20), "x_axis": (1, 0, 0), "y_axis": (0, 1, 0)}}
    scope: dict = {"scad": scad}
    bodies: dict[str, str] = {}
    for slug, sketch in (("low", _circles(2)), ("high", upper)):
        rendered = F.render_feature("sketch", slug, {"sketch": sketch}, bodies=bodies)
        exec(rendered.feature, scope)  # noqa: S102
        bodies.update({f"{slug}_loop1": "wire", f"{slug}_loop2": "wire"})
    solids = []
    for n in (1, 2):
        loft = F.render_feature("op.loft_rsolid", f"tube{n}", {"profiles": [f"low_loop{n}", f"high_loop{n}"], "ruled": False}, bodies=bodies)
        exec("\n".join([*loft.params, loft.feature]), scope)  # noqa: S102
        solids.append(scope[f"tube{n}"])
    assert solids[0].get_volume() == pytest.approx(solids[1].get_volume(), rel=1e-6)  # the same tube twice, side by side
    assert solids[0].get_volume() > 1000
    assert solids[0].get_center().x != pytest.approx(solids[1].get_center().x)


def test_the_feature_list_offers_each_loop_of_a_wire_sketch_as_a_wire_of_its_own():
    from types import SimpleNamespace

    from simplecadapi.editor.gui_features import FeatureService

    rendered = F.render_feature("sketch", "rings", {"sketch": _circles(3)}, bodies={})
    names = ["rings_loop1", "rings_loop2", "rings_loop3"]
    state = SimpleNamespace(cells=[{"id": "c1", "code": rendered.feature}], notebook=None, workspace=None, value_kinds={name: "wire" for name in names}, config=None)
    service = FeatureService(state)
    snap = service.snapshot()
    assert snap["bodies"] == [{"name": name, "produces": "wire"} for name in names]
    assert snap["features"][0]["makes"] == names and snap["profiles"] == []  # a wire sketch is no profile of a solid
    assert "profiles" not in snap["defaults"]["op.loft_rsolid"]  # the sections of a loft are chosen, not guessed
