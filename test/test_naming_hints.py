"""Stable references with disambiguation hints (design-docs/persistent-naming-hints.md).

Each case is a model built twice in one cell namespace, as a notebook edit re-executes it: the reference is made on
the first build (``scad.ref.of``, which records hints), stored as JSON, and resolved on the edited build.  Each case
also shows what the anchor alone (``hints=False``, the v2.3.0 behaviour) does there: ``split`` where the hints pick
the face, or a silently re-targeted face where the hints report ``lost``.
"""

from __future__ import annotations

import json

import pytest

import simplecadapi as scad
from simplecadapi import ql


def _plane_faces(shape, axis: str, value: float, tol: float = 1e-6):
    return [
        f for f in ql.faces().where(ql.prop("geom.type", "==", "PLANE")).resolve(shape)
        if abs(getattr(f.get_center(), axis) - value) <= tol
    ]


def _cylinders(shape):
    return ql.faces().where(ql.prop("geom.type", "==", "CYLINDER")).resolve(shape)


def _roundtrip(ref):
    """The reference as it is persisted: JSON text, read back."""
    return scad.ref.ElementRef.from_dict(json.loads(json.dumps(ref.to_dict())))


# ---------------------------------------------------------------------------
# Copies: a mirrored copy and its original share one birth
# ---------------------------------------------------------------------------


def _mirrored(boss_h: float):
    with scad.GraphSession(namespace="cellM"):
        plate = scad.make_box_rsolid(20, 20, 4, (10, 0, 0))
        boss = scad.make_box_rsolid(4, 4, boss_h, (14, 0, 4))
        half = scad.union_rsolid(plate, boss)
        other = scad.mirror_shape(shape=half, plane_origin=(0, 0, 0), plane_normal=(1, 0, 0))
        return scad.union_rsolid(half, other)


def test_a_face_of_a_mirrored_copy_is_told_from_its_original():
    part = _mirrored(6.0)
    (copy_top,) = [f for f in _plane_faces(part, "z", 10.0) if f.get_center().x < 0]

    plain = scad.ref.of(copy_top, part, hints=False)
    assert plain.resolve(part).status == "split"  # the anchor alone names both bosses' tops

    ref = _roundtrip(scad.ref.of(copy_top, part))
    assert ref.one(part).get_center().x == pytest.approx(-14.0)

    edited = _mirrored(9.0)  # a parameter edit re-executes the cell
    face = ref.one(edited)
    assert face.get_center().x == pytest.approx(-14.0)
    assert face.get_center().z == pytest.approx(13.0)


# ---------------------------------------------------------------------------
# Loops: one line of code makes several holes
# ---------------------------------------------------------------------------


def _holes(xs):
    with scad.GraphSession(namespace="cellL"):
        body = scad.make_box_rsolid(60, 10, 5, (0, 0, 0))
        for x in xs:
            body = scad.cut_rsolid(body, scad.make_cylinder_rsolid(radius=1.5, height=20, bottom_face_center=(x, 0, -5), axis=(0, 0, 1)))
        return body


def _hole_at(shape, x):
    (face,) = [f for f in _cylinders(shape) if abs(f.get_center().x - x) < 1e-6]
    return face


def test_a_removed_loop_instance_is_lost_not_replaced_by_a_neighbour():
    base = _holes([-20.0, 0.0, 20.0])
    first, middle = _hole_at(base, -20.0), _hole_at(base, 0.0)
    ref_first = _roundtrip(scad.ref.of(first, base))
    ref_middle = _roundtrip(scad.ref.of(middle, base))

    edited = _holes([0.0, 20.0])  # the first hole is removed from the list
    assert ref_first.resolve(edited).status == "lost"
    assert ref_middle.one(edited).get_center().x == pytest.approx(0.0)


def _copies(xs):
    with scad.GraphSession(namespace="cellC"):
        body = scad.make_box_rsolid(60, 10, 5, (0, 0, 0))
        tool = scad.make_cylinder_rsolid(radius=1.5, height=20, bottom_face_center=(0, 0, -5), axis=(0, 0, 1))
        for x in xs:
            body = scad.cut_rsolid(body, scad.translate_shape(tool, (x, 0, 0)))
        return body


def test_translated_copies_of_one_tool_are_told_apart_and_a_removed_one_is_lost():
    base = _copies([-20.0, 0.0, 20.0])
    first, last = _hole_at(base, -20.0), _hole_at(base, 20.0)
    assert scad.ref.of(last, base, hints=False).resolve(base).status == "split"  # one tool, three copies

    ref_first = _roundtrip(scad.ref.of(first, base))
    ref_last = _roundtrip(scad.ref.of(last, base))
    assert ref_last.one(base).get_center().x == pytest.approx(20.0)

    edited = _copies([0.0, 20.0])
    assert ref_last.one(edited).get_center().x == pytest.approx(20.0)
    assert ref_first.resolve(edited).status == "lost"


def test_reordered_loop_instances_keep_their_identity():
    base = _holes([-20.0, 0.0, 20.0])
    ref = _roundtrip(scad.ref.of(_hole_at(base, 20.0), base))
    edited = _holes([20.0, -20.0, 0.0])  # same holes, another order
    assert ref.one(edited).get_center().x == pytest.approx(20.0)


# ---------------------------------------------------------------------------
# Pieces: an anchor that already names several pieces where the face was picked
# ---------------------------------------------------------------------------


def _slotted(width: float, hole: bool = False):
    with scad.GraphSession(namespace="cellS"):
        plate = scad.make_box_rsolid(40, 20, 10, (0, 0, 0))
        if hole:  # an edit inserts a hole upstream of the slot: the cut's output is numbered differently
            plate = scad.cut_rsolid(plate, scad.make_cylinder_rsolid(radius=1.0, height=20, bottom_face_center=(-12, 5, -5), axis=(0, 0, 1)))
        slotted = scad.cut_rsolid(plate, scad.make_box_rsolid(width, 30, 4, (0, 0, 8)))
        return scad.fillet_rsolid(slotted, ql.edges().where(ql.prop("geom.center.z", "<=", 1e-6)).resolve(slotted), 0.5)


def test_a_piece_of_a_split_face_is_named_and_followed():
    base = _slotted(4.0)
    (right,) = [f for f in _plane_faces(base, "z", 10.0) if f.get_center().x > 0]
    plain = scad.ref.of(right, base, hints=False)
    assert plain.topo is not None  # trace_to_birth stops at the split: the piece is named by its position
    moved = plain.resolve(_slotted(4.0, hole=True))
    assert moved.status == "ok" and moved.entities[0].get_center().x < 0  # silently the other piece

    ref = _roundtrip(scad.ref.of(right, base))
    assert ref.hints is not None
    assert ref.one(base) == right
    for edited in (_slotted(10.0), _slotted(4.0, hole=True)):
        face = ref.one(edited)
        assert face.get_center().x > 0 and face.get_center().z == pytest.approx(10.0)


# ---------------------------------------------------------------------------
# Persistence: the hints travel in the reference's record and its code
# ---------------------------------------------------------------------------


def test_hints_round_trip_through_the_record_and_the_code():
    part = _mirrored(6.0)
    (copy_top,) = [f for f in _plane_faces(part, "z", 10.0) if f.get_center().x < 0]
    ref = scad.ref.of(copy_top, part)
    assert ref.hints is not None and ref.hints["v"] == 1
    again = scad.ref.parse(repr(ref))
    assert again == ref and again.hints == ref.hints  # hints are data, not part of equality
    assert _roundtrip(ref).hints == ref.hints
    assert scad.ref.ElementRef.from_dict({k: v for k, v in ref.to_dict().items() if k != "hints"}).hints is None
