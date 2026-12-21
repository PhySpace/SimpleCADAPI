"""One recorded top supports a sketch plane, an exclusive contact and an individual face."""

import dataclasses
import json
import pickle

import pytest

import simplecadapi as s
from simplecadapi import ql, ref

CONTACT = s.ResolutionPolicy(split="all", merge="reject")


@pytest.fixture(scope="module")
def plate():
    with s.GraphSession("contacts"):
        base = s.make_box_rsolid(40, 20, 10, op_id="plate")
        groove = s.make_box_rsolid(4, 30, 4, (0, 0, 8), op_id="groove")
        cut = s.cut_rsolid(base, groove, op_id="split")
        wing = s.make_box_rsolid(20, 20, 10, (25, 0, 0), op_id="wing")
        union = s.union_rsolid(base, wing, op_id="extend")
        recut = s.cut_rsolid(union, groove, op_id="split.again")
        top = ref.face(op=base.op_handler, role="box.top")
    return top, base, cut, union, recut


def test_contact_takes_every_piece_and_plane_uses_their_common_support(plate):
    top, base, cut, union, _ = plate
    original = top.to_dict()
    result = top.resolve(cut)
    assert result.status == "split" and not result.lineage.merged
    assert result.lineage.hops[-1]["derivation"] == "fragment"
    assert len(result.lineage.targets) == 2
    assert sum(f.get_area() for f in top.all(cut, policy=CONTACT)) == pytest.approx(720)
    with pytest.raises(s.ElementRefError, match="split"):
        top.all(cut)
    with pytest.raises(s.ElementRefError, match="expected_one") as exc:
        top.one(cut, policy=CONTACT)
    assert exc.value.status == "split" and len(exc.value.resolved.hops) == len(result.hops)
    assert top.choose(0, cut).one(cut, policy=CONTACT).get_center().x == pytest.approx(-11)
    assert top.support_plane(base) == top.support_plane(cut) == top.support_plane(union) == s.SupportPlane((0, 0, 1), 10)
    assert top.to_dict() == original


def test_contact_rejects_growth_even_when_a_later_split_changes_the_final_status(plate):
    top, _, _, union, recut = plate
    assert top.one(union).get_area() == pytest.approx(1100)  # old contract accepts a merged result
    for shape, status in ((union, "merged"), (recut, "split")):
        result = top.resolve(shape)
        assert result.status == status and result.lineage.merged
        with pytest.raises(s.ElementRefError, match="merge_rejected") as exc:
            top.all(shape, policy=CONTACT)
        assert exc.value.rejection == "merge_rejected" and exc.value.status == status
        with pytest.raises(s.ElementRefError, match="merge_rejected"):
            top.query(policy=CONTACT).resolve(shape)
        with pytest.raises(s.ElementRefError, match="merge_rejected"):
            top.support_plane(shape, policy=CONTACT)


def test_policy_is_part_of_the_query_and_survives_pickle_json_and_model_replay(plate):
    top, _, cut, _, _ = plate
    for sel in (top.query(policy=CONTACT), ref.faces(top, policy=CONTACT),
                ql.faces().where(ql.ref(top, policy=CONTACT))):
        data = json.loads(json.dumps(sel.to_dict()))
        assert data["predicate"]["data"]["ref"]["policy"] == CONTACT.to_dict()
        assert len(type(sel).from_dict(data).resolve(cut)) == 2
        assert len(pickle.loads(pickle.dumps(sel)).resolve(cut)) == 2
    assert top.query().to_dict()["predicate"]["data"]["ref"] == top.to_dict()
    with s.GraphSession("contacts") as session:
        stock = s.make_box_rsolid(40, 20, 10, op_id="plate")
        body = s.cut_rsolid(stock, s.make_box_rsolid(4, 30, 4, (0, 0, 8)))
        s.apply_tag_rselection(body, top.query(policy=CONTACT), "contact", op_id="mark")
    (replayed,) = s.replay_model_json(s.export_model_json(session))
    assert len(ql.faces().where(ql.tag("contact")).resolve(replayed)) == 2


def test_policy_keeps_the_history_across_multiple_solids_and_checks_support_after_moves():
    with s.GraphSession("pieces"):
        base = s.make_box_rsolid(40, 20, 10, op_id="stock")
        top = ref.face(op=base.op_handler, role="box.top")
        pieces = s.cut_rsolid(base, s.make_box_rsolid(4, 30, 20))
        up = s.translate_shape(pieces[1], (0, 0, 2))
        flipped = s.rotate_shape(pieces[1], 180, (1, 0, 0))
    assert len(top.resolve(pieces).lineage.targets) == len(top.all(pieces, policy=CONTACT)) == 2
    assert top.support_plane(pieces).offset == pytest.approx(10)
    with pytest.raises(s.ElementRefError, match="non_coplanar"):
        top.support_plane([pieces[0], up])
    with pytest.raises(s.ElementRefError, match="inconsistent_normals"):
        top.support_plane([pieces[0], flipped])
    assert top.support_plane(up).offset == pytest.approx(12)


def test_a_lost_reference_or_curved_face_cannot_yield_a_plane():
    with s.GraphSession("planes"):
        cylinder = s.make_cylinder_rsolid(2, 10, op_id="cyl")
        side = ref.face(op=cylinder.op_handler, role="cylinder.side")
        unknown = ref.face(graph_id="planes", op_id="missing", role="cylinder.side")
        with pytest.raises(s.ElementRefError, match="non_planar"):
            side.support_plane(cylinder)
        with pytest.raises(s.ElementRefError, match="anchor_missing"):
            unknown.support_plane(cylinder)
        with pytest.raises(ValueError, match="tolerance"):
            side.support_plane(cylinder, tolerance=float("nan"))
        with pytest.raises(ValueError, match="face reference"):
            ref.solid(op=cylinder.op_handler).support_plane(cylinder)


def test_invalid_policy_is_never_ignored(plate):
    top, *_ = plate
    assert ref.ResolutionPolicy.from_dict(CONTACT.to_dict()) == CONTACT
    with pytest.raises(ValueError, match="split"):
        ref.ResolutionPolicy(split="first")
    with pytest.raises(ValueError, match="merge"):
        ref.ResolutionPolicy(merge="allow")
    with pytest.raises(ValueError, match="split and merge"):
        ref.ResolutionPolicy.from_dict({"split": "all"})
    with pytest.raises(TypeError, match="ResolutionPolicy"):
        ql.ref(top, policy="all")


def test_a_missing_piece_cannot_expand_to_all_incident_edges(plate):
    top, base, cut, *_ = plate
    missing_piece = dataclasses.replace(top, piece=5)
    front = ref.face(op=base.op_handler, role="box.front")
    with pytest.raises(s.ElementRefError, match="piece_missing"):
        missing_piece.all(cut, policy=CONTACT)
    edge = ref.edge(between=(missing_piece, front))
    assert edge.resolve(cut).reason == "piece_missing"
    with pytest.raises(s.ElementRefError, match="piece_missing"):
        edge.query(policy=CONTACT).resolve(cut)
