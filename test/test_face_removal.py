"""A gap in a skin and a healed feature have different output contracts."""

import math

import pytest

import simplecadapi as s
from simplecadapi import ql


def _edge(box):
    return next(e for e in ql.edges().resolve(box) if e.get_center().x > 19 and e.get_center().z > 39)


def test_open_shell_preserves_the_other_faces_and_replays_a_second_opening():
    with s.GraphSession("open") as graph:
        body = s.make_box_rsolid(40, 25, 40, op_id="box")
        top = ql.faces().where(ql.output_role("box.top")).exactly(1)
        lost = s.ref.of(top.resolve(body)[0], body)
        base = min(ql.faces().resolve(body), key=lambda f: f.get_center().z)
        kept = s.ref.of(base, body)
        opened = s.open_shell_rshell(body, top, op_id="lid")
        assert opened.op_handler.op_id == "lid"
        assert len(ql.faces().where(ql.from_op(opened.op_handler)).resolve(opened)) == 5
        assert len(s.free_boundaries_rwirelist(opened)) == 1
        through = s.open_shell_rshell(opened, [kept.resolve(opened).entities[0]], op_id="base")
        graph.capture_result(value=through)
    assert lost.resolve(opened).hops[-1]["event"] == "deleted"
    assert kept.resolve(opened).status == "ok"
    assert kept.resolve(through).status == "lost"
    assert body.get_volume() == pytest.approx(40000)
    for skin in (through, s.replay_model_json(s.export_model_json(graph))[0]):
        assert isinstance(skin, s.Shell) and not skin.is_closed()
        assert len(ql.faces().resolve(skin)) == 4
        assert len(s.free_boundaries_rwirelist(skin)) == 2


def test_variable_round_then_heal_recovers_the_original_volume_and_records_deletion():
    with s.GraphSession("round") as graph:
        body = s.make_box_rsolid(40, 25, 40, op_id="box")
        rounded = s.fillet_rsolid(body, [_edge(body)], 2, end_radius=6, op_id="taper")
        round_face = min(ql.faces().resolve(rounded), key=lambda f: f.get_area())
        ref = s.ref.of(round_face, rounded)
        healed = s.defeature_rsolid(rounded, [round_face], op_id="repair")
        graph.capture_result(value=healed)
    # Each end loses the area between a square and the inscribed quarter circle.
    ends = sorted((f for f in ql.faces().resolve(rounded) if abs(f.get_normal_at().y) > 0.99),
                  key=lambda f: f.get_center().y)
    assert [f.get_area() for f in ends] == pytest.approx([1600 - r*r*(1-math.pi/4) for r in (2, 6)], rel=1e-8)
    assert len(ql.faces().resolve(rounded)) == 7
    assert rounded.get_volume() < body.get_volume()
    assert ref.resolve(healed).hops[-1]["event"] == "deleted"
    assert healed.op_handler.op_id == "repair"
    for solid in (healed, s.replay_model_json(s.export_model_json(graph))[0]):
        assert len(ql.faces().resolve(solid)) == 6
        assert solid.get_volume() == pytest.approx(body.get_volume(), abs=1e-6)


def test_bad_selections_do_not_return_partial_results():
    box = s.make_box_rsolid(40, 25, 40)
    faces = ql.faces().resolve(box)
    foreign = ql.faces().resolve(s.make_box_rsolid(40, 25, 40))[0]
    for op in (s.open_shell_rshell, s.defeature_rsolid):
        for picked in ([], faces, [faces[0], faces[0]], [foreign]):
            with pytest.raises(s.SimpleCADError):
                op(box, picked)
    with pytest.raises(s.SimpleCADError, match="connected"):
        s.open_shell_rshell(box, [f for f in faces if abs(f.get_normal_at().z) < 0.5])
    with pytest.raises(s.SimpleCADError):
        s.defeature_rsolid(box, [faces[0]])
    for radius in (0, -1, float("nan")):
        with pytest.raises(s.SimpleCADError):
            s.fillet_rsolid(box, [_edge(box)], 2, end_radius=radius)
    with pytest.raises(s.SimpleCADError, match="strategy_auto_y_patch"):
        s.fillet_rsolid(box, [_edge(box)], 2, end_radius=6, strategy_auto_y_patch=True)
    cylinder = s.make_cylinder_rsolid(10, 10)
    with pytest.raises(s.SimpleCADError, match="open edges"):
        s.fillet_rsolid(cylinder, [max(ql.edges().resolve(cylinder), key=lambda e: e.get_length())], 1, end_radius=2)
