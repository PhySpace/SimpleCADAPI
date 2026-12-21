"""Design intent across independent graph builds, including edits invisible in the final geometry."""

import dataclasses
import json
import pickle

import pytest

import simplecadapi as s
from simplecadapi import ql, ref
from simplecadapi.topology import element_ref as history


def ports(flags=0, graph_id="ports"):
    x = 10 if flags & 1 else -10
    with s.GraphSession(graph_id, namespace="block") as session:
        if flags & 16:
            s.make_sphere_rsolid(1, op_id="aux")
        part = s.make_box_rsolid(40, 20, 10, op_id="base")
        a = s.make_cylinder_rsolid(2, 14, (x, 0, -2), op_id="inlet.tool")
        b = s.make_cylinder_rsolid(2, 14, (-x, 0, -2), op_id="outlet.tool")
        tools = (b, a) if flags & 2 else (a, b)
        cuts = {}
        for i in ((1, 0) if flags & 8 else (0, 1)):
            if i == 0 and flags & 4:
                continue
            part = s.cut_rsolid(part, tools[i], op_id=("inlet.cut", "outlet.cut")[i])
            cuts[i] = part
    return session, a, cuts.get(0), part


def roundtrip(r):
    assert ref.parse(r.code()) == r
    assert eval(r.code("ref"), {"ref": ref, "__builtins__": {}}) == r
    restored = ref.ElementRef.from_dict(json.loads(json.dumps(r.to_dict())))
    assert restored == r == pickle.loads(pickle.dumps(r))
    return restored


@pytest.fixture(scope="module")
def original():
    _, a, cut, part = ports()
    (wall,) = [f for f in ql.faces().resolve(part) if round(f.get_center().x) == -10]
    picked = roundtrip(ref.of(wall, part))
    assert picked.op_id == "inlet.tool" and picked.to_dict()["v"] == 2 and picked.digest is None
    assert picked.anchor()["graph_id"] == "ports" and "node_id" not in picked.anchor()
    by_cut = roundtrip(ref.face(op=cut.op_handler, from_input="tool", source_role="cylinder.side"))
    return a.op_handler, picked, by_cut


def assert_wall(r, part, x):
    resolved = r.resolve(part)
    selector = ref.faces(r)
    replayed = type(selector).from_dict(json.loads(json.dumps(selector.to_dict())))
    if x is None:
        assert resolved.status == "lost" and resolved.reason == "anchor_missing"
        with pytest.raises(s.ElementRefError):
            replayed.resolve(part)
        return
    assert resolved.status == "ok"
    (wall,) = replayed.resolve(part)
    assert wall.get_center().x == pytest.approx(x)
    assert wall == r.one(part) == resolved.entities[0]


@pytest.mark.parametrize("flags", range(32))
def test_tool_and_cut_are_independent_dependencies(flags, original):
    handle, tool_wall, cut_wall = original
    _, a, cut, part = ports(flags)
    x = 10 if flags & 1 else -10
    assert_wall(tool_wall, part, None if flags & 4 and not flags & 2 else x)
    assert_wall(cut_wall, part, None if flags & 4 else (-x if flags & 2 else x))
    assert len(ql.faces().where(ql.from_op(handle)).resolve(a)) == 3
    role = handle.output().role("cylinder.side")
    assert ql.faces().where(ql.from_op(role)).resolve(a) == [ref.face(op=role).one(a)]
    assert not ql.faces().where(ql.from_op(handle)).resolve(part)
    if cut is not None:
        assert len(ql.faces().where(ql.from_op(cut.op_handler)).resolve(part)) == (8 if flags & 8 else 0)


def test_scope_type_input_and_slot_cannot_be_silently_replaced(original):
    h, tool, cut = original
    _, a, _, other = ports(graph_id="unrelated")
    assert cut.resolve(other).reason == tool.resolve(other).reason == "scope_mismatch"
    assert not ql.faces().where(ql.from_op(h)).resolve(a)
    _, a, _, part = ports(16)
    assert not ql.faces().where(ql.from_op(h, node_id=h.node_id)).resolve(a)
    for invalid in (dataclasses.replace(cut, op="make_union_rsolid"), dataclasses.replace(cut, slot=1),
                    dataclasses.replace(cut, from_input="body"), dataclasses.replace(cut, source_role="box.top")):
        assert invalid.resolve(part).status == "lost"
    with pytest.raises(ValueError, match="slot"):
        ref.face(op=h.output(1), slot=0, role="cylinder.side")
    with pytest.raises(ValueError, match="role"):
        ref.face(op=h.output().role("cylinder.side"), role="cylinder.end")
    with pytest.raises(ValueError, match="graph"):
        ref.face(op_id="cut", graph_id="other", from_input="tool", source=tool)


def test_named_input_can_follow_transforms_and_tag_views():
    with s.GraphSession("machine"):
        body = s.make_box_rsolid(40, 20, 10, op_id="block")
        drill = s.make_cylinder_rsolid(2, 14, (0, 0, -2), op_id="tool")
        shifted = s.translate_shape(drill, (6, 0, 0), op_id="shift")
        first = s.cut_rsolid(body, shifted, op_id="bore")
        wall = ref.face(op=first.op_handler, from_input="tool", source_role="cylinder.side")
        assert_wall(wall, first, 6)
        tagged = s.apply_tag_rselection(drill, ql.faces().where(ql.output_role("cylinder.side")), "wall")
        second = s.cut_rsolid(body, tagged, op_id="other")
        assert_wall(ref.face(op=second.op_handler, from_input="tool", source_role="cylinder.side"), second, 0)


def test_extrusion_selects_the_contribution_of_one_edge_and_rejects_an_ambiguous_role():
    with s.GraphSession("duct"):
        profile = s.create_rectangle_face(4, 6, op_id="outline")
        edge = ref.of(ql.edges().resolve(profile)[0], profile)
        body = s.extrude_rsolid(profile, (0, 0, 1), 5, op_id="tube", end_face_tag="lid")
        lid = ql.faces().where(ql.tag("lid")).resolve(body)[0]
        assert roundtrip(ref.of(lid, body)).op_id == "tube"
        repeated = ref.face(op=body.op_handler, role="extrusion.side")
        assert repeated.resolve(body).reason == "anchor_ambiguous"
        with pytest.raises(s.ElementRefError, match="ambiguous"):
            repeated.query().resolve(body)
        side = roundtrip(ref.face(op=body.op_handler, from_input="profile", source=edge))
        assert side.one(body).get_area() == pytest.approx(edge.one(profile).get_length() * 5)
        assert roundtrip(dataclasses.replace(repeated, ordinal=0)).one(body) == side.one(body)
        assert roundtrip(ref.of(side.one(body), body)).one(body) == side.one(body)
        displaced = s.translate_shape(body, (1, 2, 3), op_id="move")
        assert side.one(displaced).get_center().z == pytest.approx(5.5)


def test_operation_identity_roundtrips_through_the_model_graph_and_ql(original):
    _, _, cut = original
    session, _, _, part = ports(1)
    restored = s.replay_model_json(s.export_model_json(session))[-1]
    assert restored.op_handler == part.op_handler
    assert_wall(cut, restored, 10)
    with s.GraphSession("ports", namespace="named", shared_lineage=True) as session:
        b = s.make_box_rsolid(40, 20, 10, op_id="blank")
        t = s.make_cylinder_rsolid(2, 14, (10, 0, -2), op_id="replacement")
        a = s.cut_rsolid(b, t, op_id="inlet.cut")
        s.apply_tag_rselection(a, ref.faces(cut), "seal", op_id="mark")
    replay = s.replay_model_json(s.export_model_json(session))[-1]
    assert ql.faces().where(ql.tag("seal")).resolve(replay) == [cut.one(replay)]


def test_legacy_keys_and_explicit_edges_and_solids_coexist():
    with s.GraphSession("block", namespace="plate"):
        auto = s.make_box_rsolid(3, 4, 5)
        with pytest.raises(ValueError, match="explicit op_id"):
            ref.face(op=auto.op_handler, role="box.top")
        legacy = ref.of(ql.faces().where(ql.output_role("box.top")).resolve(auto)[0], auto)
        assert legacy.to_dict()["v"] == 1 and "op_id" not in legacy.to_dict()
    with s.GraphSession("block", namespace="plate"):
        box = s.make_box_rsolid(6, 4, 5, op_id="box")
        assert roundtrip(legacy).one(box).get_area() == pytest.approx(24)
        edge = ql.edges().resolve(box)[0]
        rim = roundtrip(ref.of(edge, box))
        assert rim.op_id == "box" and rim.one(box) == edge
        assert roundtrip(ref.of(box, box)).one(box) == box
        v = ql.vertices().resolve(box)[0]
        assert roundtrip(ref.of(v, box)).one(box) == v
        raw = history.stable_anchor_of(legacy.one(box), box)
        assert raw["op_id"] == "box" and history.resolve(raw, box).status == "ok"


@pytest.mark.parametrize("extra", [
    {"graph_id": "ports"}, {"op_id": "x"}, {"op_id": "auto:x", "graph_id": "ports"},
    {"from_input": "tool"}, {"source_role": "box.top"}, {"ordinal": -1}, {"slot": True},
])
def test_partial_or_malformed_keys_are_rejected(extra):
    with pytest.raises(ValueError):
        ref.face(op="make_box_rsolid", role="box.top", **extra)


def test_a_position_missing_from_the_actual_output_is_a_lost_reference():
    with s.GraphSession("positions"):
        part = s.make_box_rsolid(4, 5, 6, op_id="stock")
        gone = ref.face(op=part.op_handler, topo="face_999")
        result = gone.resolve(part)
        assert (result.status, result.reason, result.lost_at) == ("lost", "target_missing", part.op_handler.node_id)
        assert result.entities == result.targets == []
        with pytest.raises(s.ElementRefError, match="target_missing"):
            gone.query().resolve(part)
        with pytest.raises(ValueError, match="no face"):
            history._native._subshapes_by_recorded_id(part, "face", ["face_face_999"])
        moved = s.translate_shape(part, (1, 2, 3), op_id="move")
        copy = s.translate_shape(moved, (0, 1, 0))
        top = ref.face(op=part.op_handler, role="box.top")
        hops = top.resolve(copy).lineage.hops
        assert [step.get("op_id") for step in hops] == ["move", None]


def test_one_operation_with_two_tools_requires_a_specific_contribution():
    def build(reverse, x):
        with s.GraphSession("two-at-once"):
            block = s.make_box_rsolid(40, 20, 10, op_id="stock")
            inlet = s.make_cylinder_rsolid(2, 14, (x, 0, -2), op_id="inlet")
            outlet = s.make_cylinder_rsolid(2, 14, (-x, 0, -2), op_id="outlet")
            tools = (outlet, inlet) if reverse else (inlet, outlet)
            return s.cut_rsolid(block, *tools, op_id="drill"), inlet

    original, tool = build(False, -10)
    ambiguous = ref.face(op=original.op_handler, from_input="tool", source_role="cylinder.side")
    source = ref.face(op=tool.op_handler, role="cylinder.side")
    specific = roundtrip(ref.face(op=original.op_handler, from_input="tool", source=source))
    for reverse, x in ((False, -10), (True, -10), (True, 10)):
        body, _ = build(reverse, x)
        assert ambiguous.resolve(body).reason == "anchor_ambiguous"
        with pytest.raises(s.ElementRefError, match="anchor_ambiguous"):
            ambiguous.all(body, policy=s.ResolutionPolicy(split="all"))
        assert_wall(specific, body, x)
