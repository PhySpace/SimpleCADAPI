"""Operation identity handles and QL's direct-producing-operation predicate."""

from __future__ import annotations

import inspect

import pytest

import simplecadapi as scad
from simplecadapi.topology.model import OperationGraph


def test_recorded_result_exposes_semantic_operation_handle_and_ql_from_op():
    with scad.GraphSession("op_handle_query") as session:
        body = scad.make_box_rsolid(10.0, 20.0, 30.0, op_id="body.feature")
        other = scad.make_box_rsolid(5.0, 5.0, 5.0, op_id="other.feature")

    assert isinstance(body.op_handler, scad.OperationHandle)
    assert isinstance(body, scad.OperationResultMixin)
    assert body.op_handler.to_dict() == {
        "graph_id": "op_handle_query",
        "node_id": body._get_runtime("graph.node_id"),
        "op_id": "body.feature",
        "operation": "make_box_rsolid",
    }
    assert scad.ql.from_op(body.op_handler).to_dict()["kind"] == "from_op"
    assert len(scad.ql.faces().where(scad.ql.from_op(body.op_handler)).resolve(body)) == 6
    assert scad.ql.faces().where(scad.ql.from_op(body.op_handler)).resolve(other) == []

    node = next(node for node in session.graph.nodes if node.op_id == "body.feature")
    assert session.graph.to_dict()["nodes"][0]["op_id"] == "body.feature"
    restored = OperationGraph.from_dict(session.graph.to_dict())
    assert restored.get_node(node.node_id).op_id == "body.feature"


def test_operation_signatures_have_optional_keyword_only_op_id():
    for function in (scad.make_box_rsolid, scad.cut_rsolid, scad.make_material_rmaterial):
        parameter = inspect.signature(function).parameters["op_id"]
        assert parameter.kind is inspect.Parameter.KEYWORD_ONLY
        assert parameter.default is None


def test_default_operation_id_is_generated_and_duplicate_ids_are_rejected():
    with scad.GraphSession("op_handle_defaults") as session:
        first = scad.make_box_rsolid(1.0, 1.0, 1.0)
        assert first.op_handler.op_id.startswith("auto:")
        with pytest.raises(ValueError, match="already used"):
            scad.make_box_rsolid(2.0, 2.0, 2.0, op_id=first.op_handler.op_id)


def test_composite_native_operation_marks_the_returned_node():
    with scad.GraphSession("op_handle_composite"):
        face = scad.create_rectangle_face(2.0, 3.0, op_id="rectangle")

    assert face.op_handler.op_id == "rectangle"
    assert face.op_handler.operation == "make_face_from_wire_rface"
    assert len(scad.ql.faces().where(scad.ql.from_op("rectangle")).resolve(face)) == 1


def test_operation_handle_output_and_role_are_explicit_qualifiers():
    with scad.GraphSession("op_handle_roles"):
        body = scad.make_box_rsolid(1.0, 2.0, 3.0, op_id="body")

    output = body.op_handler.output(0)
    role = output.role("primary")
    assert output.operation == body.op_handler
    assert role.output == output
    assert role.role == "primary"
    assert scad.ql.from_op(output).to_dict()["data"] == {
        "op_id": "body",
        "graph_id": "op_handle_roles",
        "node_id": "",  # an explicit id can be re-evaluated under a different node number
        "output_slot": 0,
    }


def test_product_result_uses_the_same_capability_without_shape_metadata():
    with scad.GraphSession("op_handle_product") as session:
        material = scad.make_material_rmaterial("steel", op_id="steel.material")

    assert isinstance(material, scad.OperationHandlerMixin)
    assert material.op_handler.to_dict() == {
        "graph_id": "op_handle_product",
        "node_id": material.op_handler.node_id,
        "op_id": "steel.material",
        "operation": "make_material_rmaterial",
    }
    assert "op_handler" not in material._runtime_dict()
    assert session.graph.to_dict()["nodes"][0]["op_id"] == "steel.material"
