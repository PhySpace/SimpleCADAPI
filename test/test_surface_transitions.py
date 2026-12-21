"""Measure the two trims independently, including controls with known discontinuities."""

import math

import pytest

import simplecadapi as s
from simplecadapi import ql


def _side(left, order, reverse=False):
    xs = [-35, -25, -16, -8] if left else [8, 16, 25, 35]
    ys = [-60, -15, 15, 60]
    if reverse:
        ys.reverse()
    wall = s.make_bezier_surface_rface([
        [(x, y, 3 - .0005*y*y - .006*x*x + (6 if x > 0 else 0)) for y in ys] for x in xs
    ])
    edge = min(ql.edges().resolve(wall), key=lambda e: abs(e.get_center().x))
    return s.SurfaceBoundary(edge, order, wall)


@pytest.mark.parametrize("orders", [("G0", "G0"), ("G1", "G1"), ("G2", "G2"), ("G2", "G1")])
def test_two_sided_blend_tracks_each_requested_order_and_replays(orders):
    with s.GraphSession("skin") as session:
        a, b = _side(True, orders[0]), _side(False, orders[1], reverse=True)
        original = a.support.to_brep()
        band = s.make_face_blend_rface(a, b, tension=(1.1, .95), tag_prefix="bridge", op_id="waist",
                                       angular_tolerance=1e-8, curvature_tolerance=1e-8)
        assert band.op_handler.op_id == "waist"
        assert a.support.to_brep() == original
        assert s.inspect_surface_rsurfacedata(band)["v_degree"] == 5
        session.capture_result(value=band)
    replay = s.replay_model_json(s.export_model_json(session))[0]
    assert band.get_area() == pytest.approx(replay.get_area())
    assert s._cpp._occt.BRepCheck_Analyzer(band.wrapped).IsValid()
    for side, order in zip((a, b), orders):
        report = s.inspect_surface_join_rcontinuity(side.support, side.edge, replay, samples=71)
        assert len(report["samples"]) == 71
        assert report["max_gap"] < 1e-6
        if order == "G0":
            assert report["max_angle_deg"] > 5
        else:
            assert math.radians(report["max_angle_deg"]) < 1e-8
            if order == "G1":
                assert report["max_transverse_jump"] > .01
            else:
                assert report["max_curvature_jump"] < 1e-8
    assert len(s.free_boundaries_rwirelist(s.sew_faces_rshell([a.support, band, b.support]))) == 1


def test_trim_gap_is_not_the_distance_to_the_unbounded_carrier():
    def plane(x):
        return s.make_bezier_surface_rface([[(i, j, 4) for j in [0, 7]] for i in (x, x+5)])
    a, b = plane(0), plane(5.2)
    edge = max(ql.edges().resolve(a), key=lambda e: e.get_center().x)
    other = min(ql.edges().resolve(b), key=lambda e: e.get_center().x)
    with s.GraphSession("no_record") as graph:
        report = s.inspect_surface_join_rcontinuity(a, edge, b, other, samples=9)
        assert not graph.graph.nodes
    assert report["max_gap"] == pytest.approx(.2)
    assert report["max_angle_deg"] == pytest.approx(0)
    assert report["max_curvature_jump"] == pytest.approx(0)


def test_original_cylinder_patch_uses_actual_trim_and_replays():
    with s.GraphSession("tube") as graph:
        cylinder = s.make_cylinder_rsolid(30, 60)
        window = s.make_box_rsolid(40, 30, 24, bottom_face_center=(0, 30, 18))
        cut = s.cut_rsolid(cylinder, window)
        support = max(ql.faces().resolve(cut), key=lambda f: f.get_area())
        edges = [e for e in ql.edges().resolve(support) if e.get_center().y > 20]
        assert len(edges) == 4
        area = support.get_area()
        patch = s.make_patch_from_hole_rface(support, edges[2], op_id="restore")
        graph.capture_result(value=patch)
    assert patch.op_handler.op_id == "restore"
    assert support.get_area() == area
    for cap in (patch, s.replay_model_json(s.export_model_json(graph))[0]):
        assert cap.get_area() == pytest.approx(30 * 2 * math.asin(2 / 3) * 24, abs=1e-6)
        for edge in edges:
            stats = s.inspect_surface_join_rcontinuity(support, edge, cap)
            assert stats["max_gap"] < 1e-8
            assert stats["max_angle_deg"] < 1e-8
            assert stats["max_curvature_jump"] < 1e-10
    # Cross-owner identity here means the original OCCT edge, independent of graph-local topology IDs.
    assert all(any(e.wrapped.IsSame(c.wrapped) for c in ql.edges().resolve(patch)) for e in edges)
    sewn = s.sew_faces_rshell([support, patch], tolerance=1e-6)
    assert len(s.free_boundaries_rwirelist(sewn)) == 2
    with pytest.raises(s.SimpleCADError, match="inner wire"):
        s.make_patch_from_hole_rface(support, max(ql.edges().resolve(support), key=lambda e: e.get_length()))


def test_constraints_reject_invalid_rails_and_impossible_inputs():
    a, b = _side(True, "G2"), _side(False, "G1")
    assert s.SurfaceBoundary(a.edge, "G0").as_dict()["continuity"] == "C0"
    for invalid in (s.SurfaceBoundary(a.edge, "G2"), s.SurfaceBoundary(a.edge, "G1", b.support)):
        with pytest.raises(s.SimpleCADError, match="support face"):
            s.make_face_blend_rface(invalid, b)
        with pytest.raises(s.SimpleCADError, match="support face"):
            s.make_surface_patch_rface([invalid])
    for kw in (dict(tension=(0, 1)), dict(tolerance=-1), dict(tension=(1, float("nan"))), dict(reverse=True),
               dict(angular_tolerance=0), dict(curvature_tolerance=-1)):
        with pytest.raises(s.SimpleCADError):
            s.make_face_blend_rface(a, b, **kw)
    with pytest.raises(s.SimpleCADError):
        s.make_face_blend_rface(a, a)
    with pytest.raises(s.SimpleCADError, match="samples"):
        s.inspect_surface_join_rcontinuity(a.support, a.edge, b.support, samples=1)
    with pytest.raises(s.SimpleCADError, match="support face"):
        s.inspect_surface_join_rcontinuity(a.support, b.edge, b.support)
