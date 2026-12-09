"""GUI-made features: every operation renders a cell that runs, uses only the SDK's real parameters, and cannot carry code."""

from __future__ import annotations

import ast
import inspect

import pytest

import simplecadapi as scad
from simplecadapi.editor import features as F

RECT_SKETCH = {
    "plane": "XY",
    "points": [{"id": "a", "x": 0, "y": 0}, {"id": "b", "x": 41, "y": 1}, {"id": "c", "x": 40, "y": 21}, {"id": "d", "x": 1, "y": 19}],
    "entities": [{"id": "l0", "kind": "line", "start": "a", "end": "b"}, {"id": "l1", "kind": "line", "start": "b", "end": "c"},
                 {"id": "l2", "kind": "line", "start": "c", "end": "d"}, {"id": "l3", "kind": "line", "start": "d", "end": "a"}],
    "constraints": [{"kind": "fix", "targets": ["a"]}, {"kind": "horizontal", "targets": ["l0"]}, {"kind": "vertical", "targets": ["l1"]},
                    {"kind": "horizontal", "targets": ["l2"]}, {"kind": "vertical", "targets": ["l3"]},
                    {"kind": "length", "targets": ["l0"], "value": 40.0}, {"kind": "length", "targets": ["l1"], "value": 20.0}],
    "fully_constrained": True,
}
HOLE_SKETCH = {
    "plane": "XY",
    "points": [{"id": "o", "x": 20, "y": 10}],
    "entities": [{"id": "ring", "kind": "circle", "center": "o", "radius": 4.0}],
    "constraints": [{"kind": "fix", "targets": ["o"]}, {"kind": "radius", "targets": ["ring"], "value": 4.0}],
    "fully_constrained": True,
}
DEFAULTS = {spec.id: {slot.name: slot.default for slot in spec.slots if slot.kind not in ("select", "profile")} for spec in F.SPECS}


def _calls(source: str):
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and isinstance(node.func.value, ast.Name) and node.func.value.id == "scad":
            yield node


def _entity(shape_kind, entity, area=None, length=None, tags=()):
    center = entity.get_center()
    props = {"centroid": [center.x, center.y, center.z]}
    if area is not None:
        props["area"] = area
    if length is not None:
        props["length"] = length
    return {"kind": shape_kind, "properties": props, "geometry": {"type": "plane" if shape_kind == "face" else "line"}, "tags": list(tags)}


def _run(rendered: F.Rendered, scope: dict) -> None:
    """Run the params cell and the feature cell the way the notebook would (in order, one namespace)."""
    if rendered.params:
        exec("\n".join(rendered.params), scope)  # noqa: S102 - the code under test is ours
    exec(rendered.feature, scope)  # noqa: S102


def test_the_catalog_lists_every_operation_with_typed_slots():
    data = F.catalog()
    ids = [spec["id"] for spec in data["specs"]]
    assert len(ids) == len(set(ids)) >= 24
    for spec in data["specs"]:
        assert spec["slots"], spec["id"]
        assert {slot["kind"] for slot in spec["slots"]} <= {"length", "angle", "float", "count", "bool", "enum", "point", "body", "select", "points2d", "points3d", "profile", "sketch", "assembly", "value", "text", "grid", "color", "curve"}  # value, text, grid, color: forms made from the SDK catalog


@pytest.mark.parametrize("spec", F.SPECS, ids=lambda s: s.id)
def test_every_template_uses_real_sdk_functions_and_parameters(spec):
    """The drift test: an SDK change that breaks a template breaks this, not a user."""
    picks = {slot.name: [{"kind": slot.entity, "properties": {"centroid": [0, 0, 0], "area": 10.0, "length": 5.0}, "geometry": {"type": "plane"}}] for slot in spec.slots if slot.kind == "select"}
    bodies = {"a": "solid", "b": "solid", "many": "solids", "prof": "face", "e1": "edge", "e2": "edge", "sh1": "shell"}
    values = {k: (v if v is not None else None) for k, v in DEFAULTS[spec.id].items()}
    for slot in spec.slots:
        if slot.kind == "body":
            values[slot.name] = "a"
        elif slot.kind == "profile":
            values[slot.name] = "prof"
        elif slot.kind == "sketch":
            values[slot.name] = RECT_SKETCH
        elif slot.kind == "curve":
            values[slot.name] = {"points": [{"id": "p1", "at": [0, 0, 0]}, {"id": "p2", "at": [10, 0, 5]}], "curves": [{"id": "c1", "kind": "line", "points": ["p1", "p2"]}]}
        elif slot.kind == "value":
            fits = {"edge": "e1", "face": "prof", "shell": "sh1", "solid": "a"}
            name = next((fits[kind] for kind in (slot.accepts or ()) if kind in fits), None)
            if name is not None:
                values[slot.name] = [name] if slot.many else name
    rendered = F.render_feature(spec.id, "probe", values, bodies=bodies, selections=picks, env={"profile_normals": {"prof": (0.0, 0.0, 1.0)}})
    seen = 0
    for call in _calls(rendered.feature):
        function = getattr(scad, call.func.attr, None)
        assert function is not None, f"{spec.id}: scad.{call.func.attr} does not exist"
        if not call.keywords:  # positional only (a pybind class such as SurfaceBoundary has no signature to read)
            seen += 1
            continue
        names = set(inspect.signature(function).parameters)
        for keyword in call.keywords:
            assert keyword.arg in names, f"{spec.id}: scad.{call.func.attr} has no parameter {keyword.arg!r}"
        seen += 1
    assert seen, spec.id
    ast.parse("\n".join(rendered.params))
    assert rendered.feature.splitlines()[0] == f"# ---- feature: probe ({spec.role}) ----"
    assert rendered.feature.splitlines()[1].startswith("# gui: ")


def test_the_primitives_and_profiles_make_one_valid_solid_each():
    with scad.GraphSession(graph_id="features-primitives"):
        for spec in F.SPECS:
            if spec.produces in ("face", "assembly", "wire", "shell") or any(slot.kind in ("body", "select", "profile", "value") for slot in spec.slots):
                continue  # sketches and assemblies have their own tests
            scope: dict = {"scad": scad}
            rendered = F.render_feature(spec.id, "made", DEFAULTS[spec.id], bodies={})
            _run(rendered, scope)
            made = scope["made"]
            assert made.get_volume() > 0, spec.id


def test_a_chain_of_features_builds_and_the_picked_face_still_resolves_after_a_hole():
    with scad.GraphSession(graph_id="features-chain"):
        scope: dict = {"scad": scad}
        bodies: dict[str, str] = {}

        def add(spec_id, slug, values=None, selections=None):
            rendered = F.render_feature(spec_id, slug, {**DEFAULTS[spec_id], **(values or {})}, bodies=bodies, selections=selections, known_slugs=set(bodies))
            _run(rendered, scope)
            bodies[slug] = rendered.produces
            return rendered

        add("box", "base")
        base = scope["base"]
        top = scad.ql.faces().where(scad.ql.tag("base.top")).exactly(1).resolve(base)[0]
        add("hole", "bore", {"body": "base", "position": [0, 0, 20], "direction": "-z", "diameter": 6.0, "depth": 20.0})
        assert scope["bore"].get_volume() < base.get_volume()
        # the top face was tagged by the box; a feature after the hole selects it through the tag
        picked = _entity("face", top, area=top.get_area(), tags=["base.top"])
        shelled = add("shell", "case", {"body": "bore", "thickness": 2.0}, {"faces": [picked]})
        assert "scad.ql.tag(\"base.top\")" in shelled.feature and "by_geometry" in shelled.feature
        assert scope["case"].get_volume() < scope["bore"].get_volume()


def test_a_fillet_picks_edges_by_geometry_and_counts_them():
    with scad.GraphSession(graph_id="features-fillet"):
        scope: dict = {"scad": scad}
        bodies = {}
        box = F.render_feature("box", "base", DEFAULTS["box"], bodies=bodies)
        _run(box, scope)
        bodies["base"] = "solid"
        base = scope["base"]
        vertical = scad.ql.edges().where(scad.ql.and_(scad.ql.prop("geom.center.z", ">=", 9.0), scad.ql.prop("geom.center.z", "<=", 11.0), scad.ql.prop("geom.length", ">=", 19.0))).resolve(base)
        assert len(vertical) == 4
        items = [_entity("edge", e, length=e.get_length()) for e in vertical[:2]]
        rendered = F.render_feature("fillet", "round", {"body": "base", "radius": 2.0}, bodies=bodies, selections={"edges": items})
        assert ".exactly(2)" in rendered.feature
        _run(rendered, scope)
        assert scope["round"].get_volume() < base.get_volume()
        # the same recipe on a body where the geometry moved selects nothing: an error, not another edge
        scope2 = {"scad": scad, "base": scad.make_box_rsolid(width=10, height=10, depth=10, bottom_face_center=(100, 100, 100))}
        with pytest.raises(Exception):
            exec(rendered.feature, scope2)  # noqa: S102


@pytest.mark.parametrize(
    "spec_id, values, message",
    [
        ("box", {"width": -1.0}, "greater than zero"),
        ("box", {"width": "ten"}, "a number is required"),
        ("box", {"origin": [0, 0]}, "three numbers"),
        ("cylinder", {"axis": "+w"}, "choose one of"),
        ("cut", {"base": "a; import os", "tool": "b"}, "is not a body"),
        ("cut", {"base": "nope", "tool": "b"}, "is not a body"),
        ("linear_pattern", {"shape": "a", "count": 2.5}, "whole number"),
        ("mirror", {"body": "a", "merge": "yes"}, "true or false"),
    ],
)
def test_bad_values_are_refused_with_a_message_and_never_reach_the_source(spec_id, values, message):
    bodies = {"a": "solid", "b": "solid"}
    base = {**DEFAULTS[spec_id], **({"base": "a", "tool": "b"} if spec_id == "cut" else {})}
    with pytest.raises(F.FeatureError, match=message):
        F.render_feature(spec_id, "x", {**base, **values}, bodies=bodies)


def test_names_are_checked_and_made_unique():
    taken = {"base", "BASE", "box", "wp"}
    assert F.default_slug("box", taken) == "box_2"
    assert F.default_slug("workplane", taken) == "wp_2"
    assert F.default_slug("op.loft_rsolid", taken) == "loft"
    with pytest.raises(F.FeatureError):
        F.check_slug("Base", taken)
    with pytest.raises(F.FeatureError, match="already used"):
        F.check_slug("base", taken)
    with pytest.raises(F.FeatureError):
        F.check_slug("a; b", taken)


def test_the_gui_line_round_trips_and_code_cells_are_left_alone():
    rendered = F.render_feature("box", "base", DEFAULTS["box"], bodies={})
    parsed = F.parse_gui(rendered.feature)
    assert parsed and parsed["spec"] == "box" and parsed["values"]["width"] == 40.0
    assert F.parse_gui("# ---- feature: x (build) ----\nx = scad.make_box_rsolid(width=1, height=1, depth=1)") is None
    assert F.parse_gui("# ---- feature: x (build) ----\n# gui: {not json") is None
    assert F.parse_gui('# ---- feature: x (build) ----\n# gui: {"spec": "no_such_op"}') is None


def test_numbers_become_slider_params_and_counts_plain_values():
    rendered = F.render_feature("linear_pattern", "row", {**DEFAULTS["linear_pattern"], "shape": "a"}, bodies={"a": "solid"})
    joined = "\n".join(rendered.params)
    assert "ROW_SPACING = scad.var(name=\"row_spacing\"" in joined and "# ui: slider(" in joined
    assert "ROW_COUNT = 3  # ui: number(2, 500, step=1" in joined
    assert rendered.params[0] == "# ---- params: row ----"


# ---- the commands, against a real kernel ----------------------------------------------------------------------------------


def _wait_idle(state, timeout=120):
    import time

    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        statuses = {c.get("status") for c in state.cells}
        if statuses <= {"idle", "stale", "exception", "error", None}:
            return
        time.sleep(0.3)


def test_the_commands_add_edit_undo_and_redo_against_the_real_editor(tmp_path):
    import threading

    import uvicorn

    from simplecadapi.editor.gui_features import GuiError
    from simplecadapi.editor.server import WorkspaceState, create_app
    from simplecadapi.editor.templates import create_notebook

    path = create_notebook(tmp_path, "bracket", "sample")
    state = WorkspaceState(tmp_path)
    state.port = 17732
    server = uvicorn.Server(uvicorn.Config(create_app(state), port=state.port, log_level="error"))
    threading.Thread(target=server.run, daemon=True).start()
    state.hub.attach_loop(__import__("asyncio").new_event_loop())
    try:
        state.start_kernel(path)
        service = state.features
        before = [c["code"] for c in state.cells]
        snap = service.snapshot()
        assert [f["slug"] for f in snap["features"]] == ["base"] and snap["tip"] == "base"
        assert snap["product"]["body"] == "base" and snap["features"][0]["gui"] is None  # the template's cell is code

        # a hole: two cells appear (numbers, then the feature), the product follows the new body
        result = service.add({"spec": "hole", "values": {"position": [0.0, 0.0, 10.0], "direction": "-z", "diameter": 8.0, "depth": 12.0}})
        _wait_idle(state)
        assert result["ok"] and result["name"] == "hole"
        snap = service.snapshot()
        assert [f["slug"] for f in snap["features"]] == ["base", "hole"] and snap["tip"] == "hole"
        assert snap["product"]["body"] == "hole"
        assert snap["features"][1]["gui"]["spec"] == "hole" and snap["features"][1]["params_cell"]
        source = path.read_text()
        assert "# gui: " in source and "HOLE_DIAMETER = scad.var" in source
        assert all(not f["errors"] for f in snap["features"]), snap["features"]

        # editing the diameter rewrites both cells and keeps the name
        service.edit({"cell": snap["features"][1]["cell"], "values": {"diameter": 10.0}})
        _wait_idle(state)
        assert "default=10.0" in path.read_text() and snap["features"][1]["slug"] == "hole"

        # a fillet on the top rim picked by geometry; the count is written into the recipe
        rim = {"kind": "edge", "properties": {"centroid": [0.0, 0.0, 10.0], "length": 2 * 3.141592653589793 * 25.0}, "geometry": {"type": "circle"}}
        service.add({"spec": "fillet", "values": {"radius": 1.0}, "selections": {"edges": [rim]}})
        _wait_idle(state)
        snap = service.snapshot()
        assert snap["tip"] == "fillet" and snap["product"]["body"] == "fillet"
        assert ".exactly(1)" in path.read_text()

        # undo walks back through the three commands, and the file is what it was
        for _ in range(3):
            service.undo()
        _wait_idle(state)
        assert [c["code"] for c in state.cells] == before
        assert service.snapshot()["redo"] == 3
        service.redo()
        _wait_idle(state)
        assert [f["slug"] for f in service.snapshot()["features"]] == ["base", "hole"]

        # an edit made behind the GUI's back wins: undoing over it is refused, not forced
        hole_cell = service.snapshot()["features"][1]["cell"]
        state.cell_command("edit", {"cell": hole_cell, "code": "# ---- feature: hole (subtract) ----\nhole = base", "run": True})
        _wait_idle(state)
        with pytest.raises(GuiError) as refused:
            service.undo()
        assert "changed since" in str(refused.value)
    finally:
        if state.kernel is not None:
            state.kernel.stop()
        server.should_exit = True


def test_numbers_tuned_on_the_sliders_and_kept_do_not_break_undo_and_redo(tmp_path):
    """Keeping a slider's value writes it into the params cell; that is the person's own GUI edit, so undo and redo follow it."""
    import threading

    import uvicorn

    from simplecadapi.editor.server import WorkspaceState, create_app
    from simplecadapi.editor.templates import create_notebook
    from simplecadapi.runtime.params import write_saved_params

    path = create_notebook(tmp_path, "bracket", "sample")
    state = WorkspaceState(tmp_path)
    state.port = 17733
    server = uvicorn.Server(uvicorn.Config(create_app(state), port=state.port, log_level="error"))
    threading.Thread(target=server.run, daemon=True).start()
    state.hub.attach_loop(__import__("asyncio").new_event_loop())
    try:
        state.start_kernel(path)
        service = state.features
        before = [c["code"] for c in state.cells]
        service.add({"spec": "hole", "values": {"position": [0.0, 0.0, 10.0], "direction": "-z", "diameter": 8.0, "depth": 12.0}})
        _wait_idle(state)
        # the slider moved and the person kept it (Enter): the value goes into the source
        write_saved_params(state.config, {"HOLE_DIAMETER": 9.0})
        state._commit(state.kernel, ["HOLE_DIAMETER"], revert=False)
        _wait_idle(state)
        assert "default=9.0" in path.read_text()

        service.undo()
        _wait_idle(state)
        assert [c["code"] for c in state.cells] == before
        service.redo()
        _wait_idle(state)
        assert "default=9.0" in path.read_text()  # redo brings back what was kept, not the first default
        service.undo()
        _wait_idle(state)
        assert [c["code"] for c in state.cells] == before
    finally:
        if state.kernel is not None:
            state.kernel.stop()
        server.should_exit = True


def test_an_agents_edits_through_the_cell_commands_undo_and_redo_in_one_step(tmp_path):
    """What a coding agent changes outside the GUI commands (cells added, edited, deleted) is one entry of the history."""
    import threading

    import uvicorn

    from simplecadapi.editor.selection import MARKER
    from simplecadapi.editor.server import WorkspaceState, create_app
    from simplecadapi.editor.templates import create_notebook

    path = create_notebook(tmp_path, "bracket", "sample")
    state = WorkspaceState(tmp_path)
    state.port = 17734
    server = uvicorn.Server(uvicorn.Config(create_app(state), port=state.port, log_level="error"))
    threading.Thread(target=server.run, daemon=True).start()
    state.hub.attach_loop(__import__("asyncio").new_event_loop())
    try:
        state.start_kernel(path)
        service = state.features
        codes = lambda: [c["code"].strip() for c in state.cells if not c["code"].lstrip().startswith(MARKER)]  # noqa: E731
        scratch = state.cell_command("insert", {"after": "end", "code": "scratch = 0", "run": True})
        _wait_idle(state)
        scratch_id = next(c["id"] for c in state.cells if c["code"].strip() == "scratch = 0")
        before = [dict(c) for c in state.cells]
        before_codes = codes()
        assert scratch and "scratch = 0" in before_codes

        # the "agent": adds a cell, edits one, deletes one
        first = next(c for c in state.cells if not c["code"].lstrip().startswith(MARKER) and c["id"] != scratch_id)
        state.cell_command("insert", {"after": first["id"], "code": "extra = 1", "run": True})
        state.cell_command("edit", {"cell": first["id"], "code": first["code"] + "\n# touched by the agent", "run": True})
        state.cell_command("delete", {"cell": scratch_id})
        _wait_idle(state)
        after_codes = codes()
        assert "extra = 1" in after_codes and "scratch = 0" not in after_codes

        kept = service.record_changes(before, [dict(c) for c in state.cells])
        assert kept == 3 and service.snapshot()["undo"] == 1

        service.undo()
        _wait_idle(state)
        assert codes() == before_codes  # one undo: everything as it was before the agent
        service.redo()
        _wait_idle(state)
        assert sorted(codes()) == sorted(after_codes)  # redo: the agent's version again
        service.undo()
        _wait_idle(state)
        assert codes() == before_codes
    finally:
        if state.kernel is not None:
            state.kernel.stop()
        server.should_exit = True


def test_the_same_selection_sent_twice_is_echoed_both_times(tmp_path):
    """The page says "sent to AI" only on the server's echo; a repeat of the selection already written must be echoed too."""
    import threading
    import time

    import uvicorn

    from simplecadapi.editor.server import WorkspaceState, create_app
    from simplecadapi.editor.templates import create_notebook

    path = create_notebook(tmp_path, "bracket", "sample")
    state = WorkspaceState(tmp_path)
    state.port = 17735
    server = uvicorn.Server(uvicorn.Config(create_app(state), port=state.port, log_level="error"))
    threading.Thread(target=server.run, daemon=True).start()
    state.hub.attach_loop(__import__("asyncio").new_event_loop())
    try:
        state.start_kernel(path)
        echoes: list[dict] = []
        emit = state.emit
        state.emit = lambda envelope: (echoes.append(envelope) if envelope.get("type") == "selection" else None, emit(envelope))[1]  # type: ignore[method-assign]
        face = {"kind": "face", "entity_id": "entity/bracket/face/face_1", "node_id": "node/bracket",
                "properties": {"centroid": [0.0, 0.0, 10.0], "area": 100.0}, "geometry": {"type": "plane", "normal": [0.0, 0.0, 1.0]}}
        state._set_selection(state.kernel, [face])
        time.sleep(1.0)
        state._set_selection(state.kernel, [face])  # the same again: nothing to write, still an echo
        time.sleep(0.5)
        ids = [[item["entity_id"] for item in e["items"]] for e in echoes]
        assert ids[-2:] == [["entity/bracket/face/face_1"], ["entity/bracket/face/face_1"]]
    finally:
        if state.kernel is not None:
            state.kernel.stop()
        server.should_exit = True


def test_cell_commands_from_an_agent_request_are_counted_for_it_and_no_other_ones(tmp_path):
    """The agent's `sca cell` commands carry X-Sca-Agent-Request; only the cells those touched belong to its undo step."""
    import json
    import threading
    import time
    import urllib.request

    import uvicorn

    from simplecadapi.editor.server import WorkspaceState, create_app
    from simplecadapi.editor.templates import create_notebook

    path = create_notebook(tmp_path, "bracket", "sample")
    state = WorkspaceState(tmp_path)
    state.port = 17736
    server = uvicorn.Server(uvicorn.Config(create_app(state), port=state.port, log_level="error"))
    threading.Thread(target=server.run, daemon=True).start()
    state.hub.attach_loop(__import__("asyncio").new_event_loop())

    def post(op: str, body: dict, agent: str | None = None) -> dict:
        headers = {"Content-Type": "application/json", **({"X-Sca-Agent-Request": agent} if agent else {})}
        req = urllib.request.Request(f"http://127.0.0.1:{state.port}/api/cells/{op}", data=json.dumps(body).encode(), headers=headers, method="POST")
        with urllib.request.urlopen(req, timeout=120) as response:
            return json.loads(response.read())

    try:
        state.start_kernel(path)
        for _ in range(50):  # the HTTP server comes up in its thread
            try:
                urllib.request.urlopen(f"http://127.0.0.1:{state.port}/api/health", timeout=2)
                break
            except OSError:
                time.sleep(0.2)
        post("insert", {"after": "end", "code": "by_person = 1"})  # someone else (no header)
        post("insert", {"after": "end", "code": "by_agent = 2"}, agent="5")
        doomed = next(c["id"] for c in state.cells if c["code"].strip() == "by_person = 1")
        kept = next(c["id"] for c in state.cells if c["code"].strip() == "by_agent = 2")
        assert state.requests._touched.get("5") == {kept}
        post("delete", {"cell": doomed}, agent="5")  # resolved before it is gone
        assert state.requests._touched["5"] == {kept, doomed}
        assert "6" not in state.requests._touched
    finally:
        if state.kernel is not None:
            state.kernel.stop()
        server.should_exit = True


def test_a_blank_notebook_gets_its_product_with_the_first_feature(tmp_path):
    import threading

    import uvicorn

    from simplecadapi.editor.server import WorkspaceState, create_app
    from simplecadapi.editor.templates import create_notebook

    path = create_notebook(tmp_path, "plate", "blank")
    assert "@app.cell" not in path.read_text()
    state = WorkspaceState(tmp_path)
    state.port = 17733
    server = uvicorn.Server(uvicorn.Config(create_app(state), port=state.port, log_level="error"))
    threading.Thread(target=server.run, daemon=True).start()
    state.hub.attach_loop(__import__("asyncio").new_event_loop())
    try:
        state.start_kernel(path)
        service = state.features
        assert service.snapshot()["features"] == [] and service.snapshot()["product"] is None
        service.add({"spec": "box", "name": "base", "values": {}})
        _wait_idle(state)
        snap = service.snapshot()
        assert [f["slug"] for f in snap["features"]] == ["base"]
        # the header says kind = "part": the runtime makes the Part from the open body, no product cell is written
        assert snap["product"] == {"cell": None, "body": "base", "implicit": True}
        assert "make_part_rpart" not in path.read_text()
        # a part holds one solid: the new cylinder says how it meets the body, so no second body is left behind
        assert service.snapshot()["defaults"]["cylinder"]["operation"] == "join"
        service.add({"spec": "cylinder", "name": "bore", "values": {"radius": 5.0, "height": 40.0, "origin": [0.0, 0.0, -10.0], "operation": "cut"}})
        _wait_idle(state)
        snap = service.snapshot()
        assert snap["open"] == ["bore"] and snap["product"]["body"] == "bore", snap
        assert all(not f["errors"] for f in snap["features"]), snap["features"]
        assert next(f for f in snap["features"] if f["slug"] == "bore")["role"] == "subtract"
        assert "_tool = scad.make_cylinder_rsolid(" in path.read_text() and "bore = scad.cut_rsolid(base, _tool" in path.read_text()
        from simplecadapi.runtime import run_notebook

        product = run_notebook(path, cache=False).product  # the same notebook headless: its Part is the open body
        assert product.part_id == "plate" and product.body.get_volume() < 40 * 30 * 20
    finally:
        if state.kernel is not None:
            state.kernel.stop()
        server.should_exit = True


def test_a_sketch_becomes_a_face_and_the_sketch_features_build_on_it():
    with scad.GraphSession(graph_id="features-sketch"):
        scope: dict = {"scad": scad}
        bodies: dict[str, str] = {}

        def add(spec_id, slug, values):
            rendered = F.render_feature(spec_id, slug, values, bodies=bodies)
            _run(rendered, scope)
            bodies[slug] = rendered.produces
            return rendered

        outline = add("sketch", "outline", {"sketch": RECT_SKETCH})
        bodies["outline_face1"] = "face"  # the face of the sketch's one region is its own variable
        assert outline.produces == "face" and "OUTLINE_LENGTH_L0" in "\n".join(outline.params)
        assert outline.feature.splitlines()[0] == "# ---- feature: outline (build, profile=sketch) ----"
        plate = add("extrude_sketch", "plate", {"profile": "outline_face1", "direction": "+z", "distance": 6.0})
        assert abs(scope["plate"].get_volume() - 40 * 20 * 6) < 1e-6 and plate.reads == ["outline_face1"]
        add("sketch", "bore", {"sketch": HOLE_SKETCH})
        bodies["bore_face1"] = "face"
        add("cut_sketch", "drilled", {"body": "plate", "profile": "bore_face1", "direction": "+z", "depth": 6.0})
        assert scope["drilled"].get_volume() < scope["plate"].get_volume()
        add("boss_sketch", "stud", {"body": "drilled", "profile": "bore_face1", "direction": "+z", "distance": 3.0})
        assert scope["stud"].get_volume() > scope["drilled"].get_volume()
        add("revolve_sketch", "ring", {"profile": "outline_face1", "axis": "+y", "origin": [0.0, 0.0, 0.0], "angle": 90.0})
        assert scope["ring"].get_volume() > 0
        # a sketch face is not a body, and a body is not a profile
        with pytest.raises(F.FeatureError, match="not a sketch profile"):
            F.render_feature("extrude_sketch", "bad", {"profile": "plate", "direction": "+z", "distance": 1.0}, bodies=bodies)
        with pytest.raises(F.FeatureError, match="not a body"):
            F.render_feature("fillet", "bad", {"body": "outline_face1", "radius": 1.0}, bodies=bodies, selections={"edges": [{"kind": "edge", "properties": {"centroid": [0, 0, 0], "length": 1.0}, "geometry": {"type": "line"}}]})


def test_a_sketch_feature_added_through_the_editor_is_extruded_into_the_product(tmp_path):
    import threading

    import uvicorn

    from simplecadapi.editor.server import WorkspaceState, create_app
    from simplecadapi.editor.templates import create_notebook

    path = create_notebook(tmp_path, "tab", "blank")
    state = WorkspaceState(tmp_path)
    state.port = 17734
    server = uvicorn.Server(uvicorn.Config(create_app(state), port=state.port, log_level="error"))
    threading.Thread(target=server.run, daemon=True).start()
    state.hub.attach_loop(__import__("asyncio").new_event_loop())
    try:
        state.start_kernel(path)
        service = state.features
        service.add({"spec": "sketch", "name": "outline", "values": {"sketch": RECT_SKETCH}})
        _wait_idle(state)
        snap = service.snapshot()
        assert snap["profiles"] == [{"name": "outline_face1", "sketch": "outline", "holes": 0, "plane": "XY", "plane_label": "XY", "normal": "+z", "normal_vec": [0, 0, 1]}]
        assert snap["tip"] is None and snap["product"] is None  # a face is not a body: no product yet
        assert snap["defaults"]["extrude_sketch"] == {"profile": "outline_face1", "operation": "new"}
        service.add({"spec": "extrude_sketch", "name": "tab_body", "values": {"direction": "+z", "distance": 5.0}})
        _wait_idle(state)
        snap = service.snapshot()
        assert snap["tip"] == "tab_body" and snap["product"]["body"] == "tab_body"
        assert all(not f["errors"] for f in snap["features"]), snap["features"]
        text = path.read_text()
        assert "scad.make_face_from_sketch_rface" in text and "TAB_BODY_DISTANCE" in text.upper() and "OUTLINE_LENGTH_L0" in text
        # a dimension is a slider variable: editing the sketch document keeps the name and rewrites the numbers
        outline = next(f for f in snap["features"] if f["slug"] == "outline")
        longer = {**RECT_SKETCH, "constraints": [dict(c, value=60.0) if c.get("targets") == ["l0"] and c["kind"] == "length" else c for c in RECT_SKETCH["constraints"]]}
        service.edit({"cell": outline["cell"], "values": {"sketch": longer}})
        _wait_idle(state)
        assert "default=60.0" in path.read_text()
        # the face must be picked from a sketch that exists
        undo_count = service.snapshot()["undo"]
        assert undo_count >= 3
    finally:
        if state.kernel is not None:
            state.kernel.stop()
        server.should_exit = True


def test_a_name_that_is_taken_is_a_message_not_a_server_error(tmp_path):
    import threading

    import uvicorn

    from simplecadapi.editor.gui_features import GuiError
    from simplecadapi.editor.server import WorkspaceState, create_app
    from simplecadapi.editor.templates import create_notebook

    path = create_notebook(tmp_path, "dup", "blank")
    state = WorkspaceState(tmp_path)
    state.port = 17739
    server = uvicorn.Server(uvicorn.Config(create_app(state), port=state.port, log_level="error"))
    threading.Thread(target=server.run, daemon=True).start()
    state.hub.attach_loop(__import__("asyncio").new_event_loop())
    try:
        state.start_kernel(path)
        state.features.add({"spec": "box", "name": "base", "values": {}})
        _wait_idle(state)
        with pytest.raises(GuiError, match="already used"):
            state.features.add({"spec": "box", "name": "base", "values": {}})
        import json
        import urllib.error
        import urllib.request

        request = urllib.request.Request(f"http://127.0.0.1:{state.port}/api/features", data=json.dumps({"op": "add", "spec": "box", "name": "base"}).encode(), method="POST")
        with pytest.raises(urllib.error.HTTPError) as refused:
            urllib.request.urlopen(request)
        assert refused.value.code == 400 and "already used" in json.loads(refused.value.read())["error"]
    finally:
        if state.kernel is not None:
            state.kernel.stop()
        server.should_exit = True


def test_a_new_solid_is_joined_cut_or_intersected_at_once_and_never_left_beside_the_body():
    with scad.GraphSession(graph_id="features-combine"):
        scope: dict = {"scad": scad}
        bodies: dict[str, str] = {}

        def add(spec_id, slug, values):
            rendered = F.render_feature(spec_id, slug, values, bodies=bodies)
            _run(rendered, scope)
            bodies[slug] = rendered.produces
            return rendered

        base = add("box", "base", {**DEFAULTS["box"], "operation": "new"})
        assert base.feature.splitlines()[0] == "# ---- feature: base (build) ----"
        volume = scope["base"].get_volume()
        pin = add("cylinder", "pin", {**DEFAULTS["cylinder"], "operation": "join", "target": "base", "origin": [0.0, 0.0, 20.0]})
        assert pin.feature.splitlines()[0] == "# ---- feature: pin (add) ----" and "_tool = scad.make_cylinder_rsolid(" in pin.feature
        assert scope["pin"].get_volume() > volume and pin.reads == ["base"]
        hole = add("cylinder", "bore", {**DEFAULTS["cylinder"], "operation": "cut", "target": "pin", "radius": 3.0, "origin": [0.0, 0.0, -5.0], "height": 60.0})
        assert hole.feature.splitlines()[0] == "# ---- feature: bore (subtract) ----" and scope["bore"].get_volume() < scope["pin"].get_volume()
        common = add("box", "core", {**DEFAULTS["box"], "operation": "intersect", "target": "bore", "origin": [0.0, 0.0, 0.0]})
        assert common.feature.splitlines()[0] == "# ---- feature: core (intersect) ----"
        # the tags a primitive gives its faces are on the tool, and survive the boolean
        assert scad.ql.faces().where(scad.ql.tag("pin.end")).exactly(1).resolve(scope["pin"])
    with pytest.raises(F.FeatureError, match="no body to combine with"):
        F.render_feature("box", "x", {**DEFAULTS["box"], "operation": "join"}, bodies={})
    with pytest.raises(F.FeatureError, match="choose one of"):
        F.render_feature("box", "x", {**DEFAULTS["box"], "operation": "merge"}, bodies={})


def test_the_catalog_says_which_slots_belong_to_which_operation():
    spec = next(s for s in F.catalog()["specs"] if s["id"] == "extrude_sketch")
    assert spec.get("combinable") is True
    by_name = {slot["name"]: slot for slot in spec["slots"]}
    assert [o["value"] for o in by_name["operation"]["options"]] == ["join", "cut", "intersect", "new"]
    assert by_name["target"]["show_when"] == {"operation": ["join", "cut", "intersect"]}
    assert not any(s.get("combinable") for s in F.catalog()["specs"] if s["id"] in ("fillet", "hole", "cut", "union"))


def test_a_hole_goes_along_an_axis_a_face_normal_or_a_free_vector():
    base = {**DEFAULTS["hole"], "body": "block", "position": [10.0, 10.0, 20.0]}
    axis = F.render_feature("hole", "bore", {**base, "direction": "-z"}, bodies={"block": "solid"}, known_slugs={"block"})
    assert "(0.0, 0.0, -1.0)" in axis.feature or "(0, 0, -1)" in axis.feature
    slanted = F.render_feature("hole", "bore", {**base, "direction": "face", "dx": 3.0, "dy": 0.0, "dz": -4.0}, bodies={"block": "solid"}, known_slugs={"block"})
    assert "(0.6, 0.0, -0.8)" in slanted.feature  # the unit vector, whatever the length typed or picked
    free = F.render_feature("hole", "bore", {**base, "direction": "vector", "dx": 0.0, "dy": 1.0, "dz": 0.0}, bodies={"block": "solid"}, known_slugs={"block"})
    assert "(0.0, 1.0, 0.0)" in free.feature
    with pytest.raises(F.FeatureError, match="must not be zero"):
        F.render_feature("hole", "bore", {**base, "direction": "vector", "dx": 0.0, "dy": 0.0, "dz": 0.0}, bodies={"block": "solid"}, known_slugs={"block"})


def test_a_picked_face_is_pushed_out_or_in_along_its_normal_without_a_sketch():
    with scad.GraphSession(graph_id="features-extrude-face"):
        scope: dict = {"scad": scad}
        base = F.render_feature("box", "base", DEFAULTS["box"], bodies={})
        _run(base, scope)
        top = scad.ql.faces().where(scad.ql.tag("base.top")).exactly(1).resolve(scope["base"])[0]
        picked = _entity("face", top, area=top.get_area(), tags=["base.top"])
        volume = scope["base"].get_volume()
        area = top.get_area()
        pad = F.render_feature("extrude_face", "pad", {**DEFAULTS["extrude_face"], "body": "base", "distance": 5.0, "operation": "join", "target": "base"},
                               bodies={"base": "solid"}, selections={"face": [picked]}, known_slugs={"base"})
        _run(pad, scope)
        assert scope["pad"].get_volume() == pytest.approx(volume + 5.0 * area, rel=1e-6)
        pocket = F.render_feature("extrude_face", "pocket", {**DEFAULTS["extrude_face"], "body": "base", "direction": "-normal", "distance": 4.0, "operation": "cut", "target": "base"},
                                  bodies={"base": "solid"}, selections={"face": [picked]}, known_slugs={"base"})
        _run(pocket, scope)
        assert scope["pocket"].get_volume() == pytest.approx(volume - 4.0 * area, rel=1e-6)
        with pytest.raises(F.FeatureError, match="exactly one"):
            F.render_feature("extrude_face", "two", {**DEFAULTS["extrude_face"], "body": "base"}, bodies={"base": "solid"}, selections={"face": [picked, picked]}, known_slugs={"base"})


def test_a_cell_written_as_code_makes_what_the_kernel_says_it_made():
    """A code cell's source does not say whether it makes a body or a path: the kernel reports each value's kind, so a
    wire is offered as a sweep's path and is neither a body nor the product."""
    from types import SimpleNamespace

    import simplecadapi as scad
    from simplecadapi.editor.gui_features import FeatureService
    from simplecadapi.runtime.live_curves import value_kind

    assert value_kind(scad.make_box_rsolid(1, 1, 1)) == "solid"
    assert value_kind(scad.make_segment_rwire(start=(0, 0, 0), end=(1, 0, 0))) == "wire"
    assert value_kind(3.0) is None
    cells = [
        {"id": "c1", "code": "# ---- feature: path (datum) ----\npath = scad.make_interpolated_spline_rwire(points=[(0, 0, 0), (1, 1, 1)])"},
        {"id": "c2", "code": "# ---- feature: base (build) ----\nbase = scad.make_box_rsolid(1, 1, 1)"},
    ]
    state = SimpleNamespace(cells=cells, notebook=None, workspace=None, value_kinds={"path": "wire", "base": "solid"}, config=None)
    service = FeatureService(state)
    service._implicit_part = lambda: True  # type: ignore[method-assign]
    snap = service.snapshot()
    assert snap["bodies"] == [{"name": "path", "produces": "wire"}, {"name": "base", "produces": "solid"}]
    assert snap["open"] == ["base"] and snap["product"]["body"] == "base"
    assert snap["defaults"]["op.sweep_rsolid"]["path"] == "path"


def test_curves_to_a_flat_face_a_sewn_shell_and_a_solid_run():
    """The features the editor offers on picked curves and surfaces, rendered and run: a box from its eight edges."""
    scope: dict = {"scad": scad}
    p = [(0, 0, 0), (40, 0, 0), (40, 30, 0), (0, 30, 0)]
    for i in range(4):
        scope[f"lo{i}"] = scad.make_segment_redge(p[i], p[(i + 1) % 4])
        scope[f"up{i}"] = scad.make_segment_redge((*p[i][:2], 20), (*p[(i + 1) % 4][:2], 20))
    scope["walls"] = scad.loft_rshell([scad.make_wire_from_edges_rwire([scope[f"lo{i}"] for i in range(4)]), scad.make_wire_from_edges_rwire([scope[f"up{i}"] for i in range(4)])], ruled=True)
    bodies = {**{f"lo{i}": "edge" for i in range(4)}, **{f"up{i}": "edge" for i in range(4)}, "walls": "shell"}
    steps = [
        ("flat_face", "floor", {"curves": ["lo2", "lo0", "lo3", "lo1"], "normal": [0, 0, -1]}, "face"),
        ("fill", "roof", {"curves": ["up0", "up1", "up2", "up3"]}, "face"),
        ("sew", "skin", {"surfaces": ["walls", "floor", "roof"]}, "shell"),
        ("solid_from_shell", "tray", {"shell": "skin"}, "solid"),
    ]
    for spec, slug, values, made in steps:
        rendered = F.render_feature(spec, slug, values, bodies=bodies)
        exec("\n".join(rendered.params + [rendered.feature]), scope)
        bodies[slug] = made
    assert scope["tray"].get_volume() == pytest.approx(40 * 30 * 20, rel=1e-3)


def test_several_open_solids_have_no_product_until_the_author_picks_one(tmp_path):
    """A Part holds exactly one solid: with a tool left next to its body there is no implicit product, and the editor's
    `use_as_product` makes the Part of the solid the author chooses (a make_part_rpart cell)."""
    import threading

    import uvicorn

    from simplecadapi.editor.server import WorkspaceState, create_app
    from simplecadapi.editor.templates import create_notebook
    from simplecadapi.runtime import run_notebook
    from simplecadapi.runtime.projection import SeveralOpenBodiesError

    path = create_notebook(tmp_path, "plate", "blank")
    state = WorkspaceState(tmp_path)
    state.port = 17734
    server = uvicorn.Server(uvicorn.Config(create_app(state), port=state.port, log_level="error"))
    threading.Thread(target=server.run, daemon=True).start()
    state.hub.attach_loop(__import__("asyncio").new_event_loop())
    try:
        state.start_kernel(path)
        service = state.features
        service.add({"spec": "box", "name": "base", "values": {}})
        _wait_idle(state)
        service.add({"spec": "cylinder", "name": "tool", "values": {"radius": 3.0, "height": 30.0, "operation": "new"}})  # stays beside the body
        _wait_idle(state)
        snap = service.snapshot()
        assert snap["open"] == ["base", "tool"], snap
        assert snap["product"] is None  # no guess: the author says which solid is the part
        assert "make_part_rpart" not in path.read_text()
        try:
            run_notebook(path, cache=False)
        except SeveralOpenBodiesError as error:
            assert sorted(error.names) == ["base", "tool"] and "exactly one solid" in str(error)
        else:
            raise AssertionError("a headless run must not pick a solid for the author")
        service.use_as_product({"body": "base"})
        _wait_idle(state)
        snap = service.snapshot()
        assert snap["product"] is not None and snap["product"]["body"] == "base" and snap["product"]["cell"], snap
        assert "make_part_rpart(part_id=scad.notebook_id(), body=base)" in path.read_text()
        assert run_notebook(path, cache=False).product.part_id == "plate"
    finally:
        if state.kernel is not None:
            state.kernel.stop()


def test_a_cell_brought_back_goes_next_to_its_nearest_neighbour_that_is_left():
    from simplecadapi.editor.gui_features import neighbours, place

    where = neighbours(["a", "b", "c", "d"], 2)  # c sat between b and d
    assert where == {"prev": ["b", "a", "start"], "next": ["d"]}
    assert place(["a", "b", "d"], where) == ("b", False)
    assert place(["a", "d"], where) == ("a", False)  # b is gone: after a, still just before d
    assert place(["a", "b"], where) == ("b", False)
    assert place(["d"], where) == ("start", False)
    # the cells around it changed: the nearest one wins, and the place is reported as not certain
    assert place(["a", "b", "x", "d"], where) == ("b", True)
    assert place(["a", "d", "b"], where) == ("b", True)
    assert place(["a"], {"after": "gone"}) == ("end", True)  # an old step with one neighbour, which is gone


def test_undo_puts_a_deleted_step_back_in_its_place_and_says_when_that_place_is_not_certain(tmp_path):
    """A deleted feature comes back next to the nearest cell that is left, never silently at the end of the notebook."""
    import threading

    import uvicorn

    from simplecadapi.editor.server import WorkspaceState, create_app
    from simplecadapi.editor.templates import create_notebook

    path = create_notebook(tmp_path, "blocks", "part")
    state = WorkspaceState(tmp_path)
    state.port = 17736
    server = uvicorn.Server(uvicorn.Config(create_app(state), port=state.port, log_level="error"))
    threading.Thread(target=server.run, daemon=True).start()
    state.hub.attach_loop(__import__("asyncio").new_event_loop())
    try:
        state.start_kernel(path)
        service = state.features
        cells = {}
        for spec, values in (
            ("box", {"width": 20.0, "height": 20.0, "depth": 5.0}),
            ("sphere", {"radius": 4.0, "origin": [40.0, 0.0, 0.0], "operation": "new"}),
            ("cylinder", {"radius": 3.0, "height": 6.0, "origin": [80.0, 0.0, 0.0], "operation": "new"}),
        ):
            made = service.add({"spec": spec, "values": values})
            _wait_idle(state)
            cells[spec] = made["cell"]["id"]
        ids = lambda: [c["id"] for c in state.cells]  # noqa: E731

        # plain delete and undo: back between the same cells, nothing to report
        order = ids()
        service.delete({"cell": cells["sphere"]})
        _wait_idle(state)
        result = service.undo()
        _wait_idle(state)
        assert result["unsure"] == []
        back = [f for f in service.snapshot()["features"] if f["slug"] == "sphere"][0]["cell"]
        assert len(ids()) == len(order)
        assert ids().index(back) == ids().index(cells["box"]) + 1

        # a cell written in its place meanwhile (in the code, not by a GUI command): it still comes back after the box, and
        # the result says its place is not certain
        service.delete({"cell": back})
        _wait_idle(state)
        state.cell_command("insert", {"after": cells["box"], "code": "spacer = 1", "run": False})
        _wait_idle(state)
        result = service.undo()
        _wait_idle(state)
        back = [f for f in service.snapshot()["features"] if f["slug"] == "sphere"][0]["cell"]
        assert back in result["unsure"]
        assert ids().index(back) == ids().index(cells["box"]) + 1
        assert ids().index(back) < ids().index(cells["cylinder"])

        # the cell it sat after is gone meanwhile: it comes back just before the cell that followed it, not at the end
        service.delete({"cell": back})
        _wait_idle(state)
        spacer = ids()[ids().index(cells["box"]) + 1]
        state.cell_command("delete", {"cell": spacer})
        state.cell_command("delete", {"cell": cells["box"]})
        _wait_idle(state)
        result = service.undo()
        _wait_idle(state)
        back = [f for f in service.snapshot()["features"] if f["slug"] == "sphere"][0]["cell"]
        assert ids().index(back) == ids().index(cells["cylinder"]) - 1
    finally:
        if state.kernel is not None:
            state.kernel.stop()
        server.should_exit = True


def test_the_faces_a_step_made_on_the_model_are_found_by_its_recorded_history(tmp_path):
    """The feature tree lights up a step's faces: the box's six (the cut keeps them), the hole's wall for the cut, none for a
    scale (it made no face of its own; the part's nodes come back to light it up whole), and code written by hand alike."""
    import threading

    import uvicorn

    from simplecadapi.editor.server import WorkspaceState, create_app
    from simplecadapi.editor.templates import create_notebook

    path = create_notebook(tmp_path, "plate", "part")
    state = WorkspaceState(tmp_path)
    state.port = 17737
    server = uvicorn.Server(uvicorn.Config(create_app(state), port=state.port, log_level="error"))
    threading.Thread(target=server.run, daemon=True).start()
    state.hub.attach_loop(__import__("asyncio").new_event_loop())
    try:
        state.start_kernel(path)
        service = state.features
        service.add({"spec": "box", "values": {"width": 40.0, "height": 30.0, "depth": 10.0}})
        _wait_idle(state)
        service.add({"spec": "cylinder", "values": {"radius": 5.0, "height": 30.0, "origin": [0.0, 0.0, -10.0], "operation": "cut", "target": "box"}})
        _wait_idle(state)
        service.add({"spec": "scale", "values": {"body": "cylinder", "factor": 0.5}})
        _wait_idle(state)
        state.settle()  # builds the preview the faces are looked up in, as a settle after a run does
        _wait_idle(state)

        def faces(slug):
            cell = next(f["cell"] for f in service.snapshot()["features"] if f["slug"] == slug)
            key = next(c["key"] for c in state.cells if c["id"] == cell)
            return state.kernel.step_faces([key, key.split(".", 1)[0]])

        box, hole, scale = faces("box"), faces("cylinder"), faces("scale")
        assert len({face["entity_id"] for face in box["faces"]}) == 6
        assert len({face["entity_id"] for face in hole["faces"]}) == 1
        assert not {face["entity_id"] for face in box["faces"]} & {face["entity_id"] for face in hole["faces"]}
        assert scale["faces"] == [] and scale["nodes"]
        assert state.kernel.step_faces(["nothing_made_this"]) == {"faces": [], "nodes": box["nodes"]}
    finally:
        if state.kernel is not None:
            state.kernel.stop()
        server.should_exit = True


def test_a_value_kept_right_after_it_was_sent_is_the_one_written(tmp_path):
    """A number typed and Enter at once: the keep must write that number, not the one before (it may still be in the slider
    batch when the keep arrives)."""
    import threading

    import uvicorn

    from simplecadapi.editor.server import WorkspaceState, create_app
    from simplecadapi.editor.templates import create_notebook

    path = create_notebook(tmp_path, "bracket", "sample")
    state = WorkspaceState(tmp_path)
    state.port = 17738
    server = uvicorn.Server(uvicorn.Config(create_app(state), port=state.port, log_level="error"))
    threading.Thread(target=server.run, daemon=True).start()
    state.hub.attach_loop(__import__("asyncio").new_event_loop())
    try:
        state.start_kernel(path)
        state.features.add({"spec": "hole", "values": {"position": [0.0, 0.0, 10.0], "direction": "-z", "diameter": 8.0, "depth": 12.0}})
        _wait_idle(state)
        state._rebuild_min_interval = 0.5  # a slow batch, so the keep surely arrives while the value is still on its way
        state._enqueue_params(state.kernel, {"HOLE_DIAMETER": 9.5})
        state._commit(state.kernel, ["HOLE_DIAMETER"], revert=False)
        _wait_idle(state)
        assert "default=9.5" in path.read_text()
    finally:
        if state.kernel is not None:
            state.kernel.stop()
        server.should_exit = True


def test_the_undo_history_is_kept_across_a_restart_of_the_editor_while_it_fits_the_notebook(tmp_path):
    """Restarted, the editor still undoes what was done before; a notebook changed elsewhere since starts a new history."""
    import threading

    import uvicorn

    from simplecadapi.editor.server import WorkspaceState, create_app
    from simplecadapi.editor.templates import create_notebook

    path = create_notebook(tmp_path, "plate", "part")

    def editor(port):
        state = WorkspaceState(tmp_path)
        state.port = port
        server = uvicorn.Server(uvicorn.Config(create_app(state), port=port, log_level="error"))
        threading.Thread(target=server.run, daemon=True).start()
        state.hub.attach_loop(__import__("asyncio").new_event_loop())
        state.start_kernel(path)
        return state, server

    state, server = editor(17739)
    try:
        before = path.read_text()
        state.features.add({"spec": "box", "values": {"width": 20.0, "height": 10.0, "depth": 5.0}})
        _wait_idle(state)
        # a pick writes the selection cell, which is in no history: it must not make the history look stale
        state.cell_command("insert", {"code": "# ---- selection ----\nselected_item = None", "run": False})
        _wait_idle(state)
    finally:
        state.kernel.stop()
        server.should_exit = True

    state, server = editor(17740)  # the editor started again
    try:
        assert state.features.snapshot()["undo"] == 1
        state.features.undo()
        _wait_idle(state)
        assert "make_box_rsolid" not in path.read_text()
        state.features.redo()
        _wait_idle(state)
        assert "make_box_rsolid" in path.read_text()
    finally:
        state.kernel.stop()
        server.should_exit = True

    path.write_text(before)  # changed outside the editor (by hand, or by an agent with the editor closed)
    state, server = editor(17741)
    try:
        assert state.features.snapshot()["undo"] == 0
    finally:
        state.kernel.stop()
        server.should_exit = True


def test_a_history_entry_says_what_it_did_for_the_undo_button():
    from simplecadapi.editor.gui_features import describe_steps

    params = "# ---- params: box ----\nBOX_WIDTH = scad.var(name=\"box_width\", default=20.0)"
    feature = "# ---- feature: box (build) ----\n# 名称：底板\nbox = scad.make_box_rsolid(BOX_WIDTH, 10, 5)"
    sphere = "# ---- feature: sphere (add) ----\nsphere = 1"
    assert describe_steps([{"kind": "created", "id": "a", "code": params}, {"kind": "created", "id": "b", "code": feature}]) == {
        "op": "add", "names": ["box"], "titles": {"box": "底板"}}
    assert describe_steps([{"kind": "deleted", "id": "c", "code": sphere}])["op"] == "delete"
    assert describe_steps([{"kind": "edited", "id": "b", "old": feature, "new": feature}, {"kind": "created", "id": "c", "code": sphere}]) == {
        "op": "edit", "names": ["box", "sphere"], "titles": {"box": "底板"}}
    assert describe_steps([{"kind": "edited", "id": "a", "old": params, "new": params}]) == {"op": "numbers", "names": ["box"], "titles": {}}
    assert describe_steps([]) is None


def test_a_number_kept_first_thing_after_a_restart_keeps_the_saved_history(tmp_path):
    """Restarted, the person keeps a slider's number into the code before anything read the history: follow() must read
    it first, not save an empty one over it (review of #107)."""
    from types import SimpleNamespace

    from simplecadapi.editor.gui_features import FeatureService
    from simplecadapi.runtime.config import read_notebook_config
    from simplecadapi.editor.templates import create_notebook

    path = create_notebook(tmp_path, "plate", "part")
    cells = [{"id": "p", "code": "# ---- params: box ----\nBOX_WIDTH = scad.var(name=\"box_width\", default=20.0)"}, {"id": "b", "code": "box = 1"}]
    state = SimpleNamespace(notebook=path, config=read_notebook_config(path), cells=[dict(c) for c in cells])
    before = FeatureService(state)
    before._sync()
    before._record([{"kind": "created", "id": "b", "after": "p", "code": "box = 1"}])
    kept = before._history_file()
    assert kept is not None and kept.is_file()

    again = FeatureService(SimpleNamespace(notebook=path, config=state.config, cells=[dict(c) for c in cells]))  # restarted
    again.follow({"p": (cells[0]["code"], cells[0]["code"].replace("20.0", "25.0"))})
    assert kept.is_file(), "the history kept beside the notebook was deleted"
    assert len(again._undo) == 1
