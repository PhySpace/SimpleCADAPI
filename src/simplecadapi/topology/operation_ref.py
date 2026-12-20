"""Translate an author-facing operation handle into a scoped, serializable element key."""

from __future__ import annotations

from typing import Any, Optional, Union

from ..op_handler import OperationHandle, OperationOutputHandle, OperationRoleHandle, _validate_op_id

Operation = Union[str, OperationHandle, OperationOutputHandle, OperationRoleHandle]


def operation_fields(op: Operation, slot: Optional[int], fields: dict[str, Any]) -> tuple[str, int]:
    """Unpack a handle without persisting a runtime node id. A string is the legacy operation type."""
    if isinstance(op, OperationRoleHandle):
        if fields.get("role") is not None:
            raise ValueError("a role handle already specifies role")
        fields["role"] = op.role
        op = op.output
    if isinstance(op, OperationOutputHandle):
        if slot is not None and slot != op.slot:
            raise ValueError("slot conflicts with the operation output handle")
        slot, op = op.slot, op.operation
    if isinstance(op, OperationHandle):
        if not op.stable:
            raise ValueError("a persistent operation reference requires an explicit op_id")
        if fields.get("op_id") is not None or fields.get("graph_id") is not None:
            raise ValueError("an operation handle already specifies graph_id and op_id")
        fields.update(graph_id=op.graph_id, op_id=op.op_id)
        op = op.operation
    return op, 0 if slot is None else slot


def check_operation_key(op_id: Optional[str], graph_id: Optional[str]) -> None:
    if op_id is None and graph_id is None:
        return
    if not isinstance(graph_id, str) or not graph_id.strip() or not isinstance(op_id, str):
        raise ValueError("a named reference requires both graph_id and op_id")
    _validate_op_id(op_id)
    if op_id.startswith(("auto:", "node:")):
        raise ValueError("an automatic or node-local op_id is not a persistent identity")
