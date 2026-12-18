"""Resolve operand slots in Boolean graphs recorded before ordered references."""

from __future__ import annotations

from simplecadapi._cpp import OperationNode


SINGLE_BODY_BOOLEANS = frozenset({
    "make_union_rsolid", "make_cut_rsolid", "make_intersect_rsolid",
})


def boolean_operand_count(node: OperationNode) -> int | None:
    if node.op in {"make_cut_rsolid", "make_cut_rsolid_list"}:
        tools = node.params.get("tool_count")
        return int(tools) + 1 if tools is not None else None
    count = node.params.get("input_count")
    return int(count) if count is not None else None


def legacy_boolean_operand_slots(node: OperationNode) -> list[tuple[str, int]]:
    count = boolean_operand_count(node)
    if all(parent.output_count == 1 for parent in node.inputs):
        if count is None or len(node.inputs) == count:
            return [(parent.node_id, 0) for parent in node.inputs]
    elif node.op in {"make_union_rsolid", "make_intersect_rsolid"} and count == sum(
        parent.output_count for parent in node.inputs
    ):
        return [(parent.node_id, slot) for parent in node.inputs for slot in range(parent.output_count)]
    parents = ", ".join(f"{parent.node_id} ({parent.output_count} outputs)" for parent in node.inputs)
    raise ValueError(
        f"Graph node '{node.node_id}' ({node.op}) cannot resolve {count} Boolean operands "
        f"from {parents or 'no recorded parents'} without ordered input_refs. Re-record the source."
    )
