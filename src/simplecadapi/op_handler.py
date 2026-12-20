"""Semantic operation identities and the operation-result mixin.

Geometry objects remain geometry objects.  The operation identity is stored on
the immutable :class:`OperationNode`; result classes only expose a read-only
capability that derives an :class:`OperationHandle` from that node.  No handle
is copied into a shape's topology or metadata.
"""

from __future__ import annotations

import contextlib
import dataclasses
import inspect
import re
from abc import ABC
from typing import Any, Callable, Iterator, Optional


_OP_ID_RE = re.compile(r"^[^\x00-\x1f\x7f]+$")


@dataclasses.dataclass(frozen=True)
class OperationHandle:
    """A recorded operation. Explicit ids rebind in the same graph, automatic ids stay node-local."""

    graph_id: str
    node_id: str
    op_id: str
    operation: str

    def __post_init__(self) -> None:
        if not isinstance(self.graph_id, str) or not isinstance(self.node_id, str):
            raise TypeError("graph_id and node_id must be strings")
        if not isinstance(self.operation, str):
            raise TypeError("operation must be a string")
        _validate_op_id(self.op_id)

    @property
    def stable(self) -> bool:
        return not self.op_id.startswith(("node:", "auto:"))

    @property
    def id(self) -> str:
        """The author-facing operation id."""

        return self.op_id

    @property
    def op(self) -> str:
        """The native operation name that produced this result."""

        return self.operation

    def to_dict(self) -> dict[str, str]:
        return {
            "graph_id": self.graph_id,
            "node_id": self.node_id,
            "op_id": self.op_id,
            "operation": self.operation,
        }

    def predicate(self):
        """Return the QL predicate matching direct outputs of this operation."""

        from . import ql

        return ql.from_op(self)

    def output(self, slot: int = 0) -> "OperationOutputHandle":
        return OperationOutputHandle(self, slot)

    def __repr__(self) -> str:
        return f"OperationHandle(op_id={self.op_id!r}, operation={self.operation!r})"


@dataclasses.dataclass(frozen=True)
class OperationOutputHandle:
    """One output slot of an operation, kept separate from the operation identity."""

    operation: OperationHandle
    slot: int = 0

    def __post_init__(self) -> None:
        if not isinstance(self.operation, OperationHandle):
            raise TypeError("operation must be an OperationHandle")
        if isinstance(self.slot, bool) or not isinstance(self.slot, int) or self.slot < 0:
            raise ValueError("operation output slot must be a non-negative integer")

    def predicate(self):
        from . import ql

        return ql.from_op(self)

    def role(self, role: str) -> "OperationRoleHandle":
        if not isinstance(role, str) or not role.strip():
            raise ValueError("operation output role must be a non-empty string")
        return OperationRoleHandle(self, role.strip())


@dataclasses.dataclass(frozen=True)
class OperationRoleHandle:
    """A kernel output role qualified by an operation and output slot."""

    output: OperationOutputHandle
    role: str

    def __post_init__(self) -> None:
        if not isinstance(self.output, OperationOutputHandle):
            raise TypeError("output must be an OperationOutputHandle")
        if not isinstance(self.role, str) or not self.role.strip():
            raise ValueError("operation output role must be a non-empty string")
        object.__setattr__(self, "role", self.role.strip())

    def predicate(self):
        from . import ql

        return ql.and_(self.output.predicate(), ql.output_role(self.role))


def from_op(handle=None, graph_id: str = "", node_id: str = "", output_slot=None, *, op_id=None):
    """Match topology directly produced by an operation handle or operation id.

    ``ql.from_op(result.op_handler)`` scopes explicit ids by graph across rebuilds.
    Automatic ids keep the original node restriction. A plain string may be narrowed
    with ``graph_id`` or ``node_id``. Use ``ql.ref`` to follow an element downstream.
    """

    if handle is not None and op_id is not None:
        raise TypeError("from_op accepts either a handle or op_id, not both")
    if handle is None:
        handle = op_id
    from . import ql

    native = getattr(ql, "_native_from_op", None)
    if native is None:  # pragma: no cover - only an old binary is installed
        raise RuntimeError("the native QL extension does not provide from_op")
    if isinstance(handle, OperationRoleHandle):
        direct = from_op(handle.output, graph_id, node_id, output_slot)
        return ql.and_(direct, ql.output_role(handle.role))
    if isinstance(handle, OperationOutputHandle):
        if output_slot is not None and output_slot != handle.slot:
            raise ValueError("output_slot conflicts with the operation output handle")
        output_slot = handle.slot
        handle = handle.operation
    if isinstance(handle, OperationHandle):
        if (graph_id and graph_id != handle.graph_id) or (node_id and node_id != handle.node_id):
            raise ValueError("graph_id or node_id conflicts with the operation handle")
        return native(handle.op_id, handle.graph_id, node_id if handle.stable else handle.node_id, output_slot)
    if not isinstance(handle, str):
        raise TypeError("from_op expects an OperationHandle or an operation id string")
    return native(handle, graph_id, node_id, output_slot)


class OperationResultMixin(ABC):
    """Capability implemented by values returned from recorded operations.

    The value is still the native result type.  This mixin does not add mutable
    handler state to a shape.  ``op_handler`` reads the producing node and
    constructs an immutable value object on demand.
    """

    @property
    def op_handler(self) -> OperationHandle:
        return operation_handle(self)


# Descriptive alias for callers that think in terms of the handler capability.
OperationHandlerMixin = OperationResultMixin


def _runtime_node(value: Any) -> Any:
    getter = getattr(value, "_get_runtime", None)
    if not callable(getter):
        return None
    return getter("graph.node", None)


def operation_handle(value: Any) -> OperationHandle:
    """Return the handle of the operation that directly produced *value*."""

    node = _runtime_node(value)
    if node is not None:
        op_id = str(getattr(node, "op_id", "") or "")
        if not op_id:
            # Graphs made before op ids existed remain queryable in the current run.
            # Their node id is an explicitly marked fallback, never presented as a
            # durable author identity.
            op_id = f"node:{node.node_id}"
        return OperationHandle(str(node.graph_id), str(node.node_id), op_id, str(node.op))

    # Product values use the same lineage keys but cannot hold a C++ node pointer.
    # ``attach_graph_node`` stores the immutable identity fields alongside them.
    getter = getattr(value, "_get_runtime", None)
    if callable(getter):
        node_id = getter("graph.node_id", None)
        graph_id = getter("graph.id", None)
        operation = getter("graph.op", None)
        op_id = getter("graph.op_id", None)
        if isinstance(node_id, str) and node_id and isinstance(graph_id, str) and graph_id:
            op_id = str(op_id or f"node:{node_id}")
            return OperationHandle(graph_id, node_id, op_id, str(operation or ""))
    raise ValueError("the value was not produced by a recorded operation")


def _validate_op_id(value: Any) -> str:
    if not isinstance(value, str) or not value or not _OP_ID_RE.fullmatch(value):
        raise TypeError("op_id must be a non-empty string without control characters")
    return value


def _source_id() -> Optional[str]:
    try:
        from .recording.source_mapping import capture_source_provenance

        source = capture_source_provenance()
    except Exception:  # source mapping must never make an operation fail
        source = None
    return str(source.get("callsite_id")) if source and source.get("callsite_id") else None


def _default_op_id(session: Any, operation: str) -> str:
    source = _source_id() or operation
    source = "".join(char if ord(char) >= 0x20 and ord(char) != 0x7f else "_" for char in source)
    base = f"auto:{source}"
    counts = getattr(session, "_op_handler_counts", None)
    if counts is None:
        counts = session._op_handler_counts = {}
    count = int(counts.get(base, 0))
    existing = {str(getattr(node, "op_id", "")) for node in session.graph.nodes}
    candidate = base if count == 0 else f"{base}#{count}"
    while candidate in existing:
        count += 1
        candidate = f"{base}#{count}"
    counts[base] = count + 1
    return candidate


@contextlib.contextmanager
def operation_scope(operation: str, supplied: Any = None) -> Iterator[Optional[str]]:
    """Give the next native record a validated identity."""

    try:
        from ._cpp import get_active_session, recording_active

        active = bool(recording_active())
        session = get_active_session() if active else None
    except Exception:
        session = None
    if session is None:
        if supplied is not None:
            _validate_op_id(supplied)
        yield supplied
        return

    op_id = _validate_op_id(supplied) if supplied is not None else _default_op_id(session, operation)
    existing = {str(getattr(node, "op_id", "")) for node in session.graph.nodes}
    if op_id in existing:
        raise ValueError(f"op_id {op_id!r} is already used in this graph")
    # The native implementation can record helper nodes before its public
    # result node.  The wrapper therefore assigns the id after the call to the
    # session's final node instead of letting a pending id stick to the first
    # helper.  `_set_next_op_id` remains available for low-level recorders that
    # need to identify one directly emitted node.
    yield op_id


def _active_session() -> Any:
    try:
        from ._cpp import get_active_session, recording_active

        if recording_active():
            return get_active_session()
    except Exception:
        pass
    return None


def _finalize_operation(session: Any, before: Any, op_id: Optional[str]) -> None:
    if session is None or op_id is None:
        return
    after = getattr(session, "last_node", None)
    after = after() if callable(after) else after
    if after is None or after is before:
        return
    if getattr(after, "op_id", "") == op_id:
        return
    if str(op_id).startswith("auto:"):
        existing = {str(getattr(node, "op_id", "")) for node in session.graph.nodes}
        candidate = op_id
        suffix = 1
        while candidate in existing:
            candidate = f"{op_id}#{suffix}"
            suffix += 1
        op_id = candidate
    setter = getattr(session, "_set_last_op_id", None)
    if callable(setter):
        setter(op_id)


def add_op_id_parameter(signature: inspect.Signature) -> inspect.Signature:
    """Add the common optional keyword to a public operation signature."""

    if "op_id" in signature.parameters:
        return signature
    parameters = list(signature.parameters.values())
    insert = next((i for i, p in enumerate(parameters) if p.kind == inspect.Parameter.VAR_KEYWORD), len(parameters))
    parameters.insert(
        insert,
        inspect.Parameter("op_id", inspect.Parameter.KEYWORD_ONLY, default=None, annotation=Optional[str]),
    )
    return signature.replace(parameters=parameters)


def invoke(operation: str, function: Callable[..., Any], args: tuple[Any, ...], kwargs: dict[str, Any]) -> Any:
    values = dict(kwargs)
    supplied = values.pop("op_id", None)
    session = _active_session()
    before = getattr(session, "last_node", None) if session is not None else None
    with operation_scope(operation, supplied) as effective:
        result = function(*args, **values)
        _finalize_operation(session, before, effective)
        return result


def install(native: Any) -> None:
    """Install the result capability on native result classes, once."""

    def handler(value: Any) -> OperationHandle:
        return operation_handle(value)

    for name in (
        "AnyShape", "Vertex", "Edge", "Wire", "Face", "Shell", "Solid", "Compound",
        "Sketch", "Workplane", "Placement", "Part", "Assembly", "Connector", "Material",
    ):
        cls = getattr(native, name, None)
        if cls is None:
            continue
        try:
            if not hasattr(cls, "op_handler"):
                setattr(cls, "op_handler", property(handler))
            OperationResultMixin.register(cls)  # type: ignore[attr-defined]
        except (AttributeError, TypeError):
            # A result class owned by an optional extension may be immutable.
            # It still receives the standalone operation_handle() API.
            continue


__all__ = [
    "OperationHandle", "OperationOutputHandle", "OperationRoleHandle", "OperationResultMixin",
    "OperationHandlerMixin",
    "operation_handle", "from_op", "operation_scope", "add_op_id_parameter", "invoke", "install",
]
