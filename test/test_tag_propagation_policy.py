"""The same topology history can be consumed with different tag propagation policies."""

import json

import pytest

import simplecadapi as s
from simplecadapi import ql
from simplecadapi.topology import tagging


def test_policy_names_preserve_the_v1_binding_schema():
    assert s.HistoryPropagation is s.LineagePolicy
    assert s.ContainmentPropagation is s.TopologyPropagation
    assert s.DerivationKind is s.LineageDerivation
    assert s.TagPropagationPolicy is tagging.TagPropagation
    old = s.TagPropagation(topology="downward", lineage="continuation")
    policy = s.TagPropagationPolicy(containment="downward", history="continuation")
    assert policy == old == s.TagPropagationPolicy.from_dict(old.to_dict())
    assert policy.containment == old.topology == "downward"
    assert policy.history == old.lineage == "continuation"
    assert policy.to_dict() == {"topology": "downward", "lineage": "continuation"}
    assert tagging.history_propagation_allows(policy, "continuation")
    assert not tagging.history_propagation_allows(policy, "fragment")


@pytest.mark.parametrize("history, expected", [
    ("none", (0, 0, 0)),
    ("continuation", (1, 0, 0)),
    ("continuation_fragment", (1, 1, 2)),
    ("explicit", (0, 1, 2)),
])
def test_history_policy_does_not_change_reference_evidence(history, expected):
    derivations = [s.DerivationKind.FRAGMENT] if history == "explicit" else []
    policy = s.TagPropagationPolicy(history=history, explicit_derivations=derivations)
    with s.GraphSession("seats", namespace="plate") as session:
        base = s.make_box_rsolid(40, 20, 10)
        top = ql.faces().where(ql.output_role("box.top")).exactly(1)
        ref = s.ref.of(top.resolve(base)[0], base)
        named = s.apply_tag_rselection(base, top, "seat", propagation=policy, op_id="mark")
        moved = s.translate_shape(named, (0, 0, 1))
        bored = s.cut_rsolid(named, s.make_cylinder_rsolid(2, 14, (-10, 0, -2)))
        cut = s.cut_rsolid(named, s.make_box_rsolid(4, 30, 4, (0, 0, 8)))
    results = [ref.resolve(part) for part in (moved, bored, cut)]
    assert [(r.status, r.hops[-1]["derivation"]) for r in results] == [
        ("ok", "continuation"), ("ok", "fragment"), ("split", "fragment")]
    assert [round(f.get_area()) for f in results[-1].entities] == [360, 360]
    assert tuple(len(ql.faces().where(ql.tag(tag)).resolve(part)) for part, tag in
                 [(moved, "seat"), (bored, "seat"), (cut, "seat.*")]) == expected
    node = next(n for n in json.loads(s.export_model_json(session))["graph"]["nodes"] if n.get("op_id") == "mark")
    assert node["params"]["tag_binding"]["propagation"] == policy.to_dict()


def test_containment_is_independent_and_mixed_argument_styles_are_rejected():
    with s.GraphSession():
        base = s.make_box_rsolid(40, 20, 10)
        top = ql.faces().where(ql.output_role("box.top")).exactly(1)
        policy = s.TagPropagationPolicy(containment="downward", history="none")
        named = s.apply_tag_rselection(base, top, "seat", propagation=policy)
        assert len(ql.edges().where(ql.tag("seat")).resolve(named)) == 4
        with pytest.raises(TypeError, match="propagation"):
            s.apply_tag_rselection(base, top, "seat", lineage_policy="none", propagation=policy)
        with pytest.raises(TypeError, match="propagation"):
            s.apply_tag_rselection(base, top, "seat", "local", propagation=policy)
