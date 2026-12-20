# Operation identity and semantic result handles

> Update, 2026-12-20. The [operation reference decision](operation-anchored-references.md) extends this contract with graph-scoped rebinding, persistent input contributions and consumer policies.

Decision record for branch `feat/ophandler` (2026-12-20).

## Problem

The graph already records an `OperationNode` and attaches that node to the
resulting shape.  `node_id` identifies a node inside one graph, while
`lineage` tells us which node made a value.  Neither field is an author-facing
identity for the operation instance.  Consequently code can ask where a value
came from, but it cannot express the useful query "the faces produced by the
operation I named `inlet`" without reaching into implementation metadata.

Putting a mutable `handle` field on `Shape` would make geometry carry an
unrelated application concept.  It also fails for product values and makes
copying or topology views look as if the handle were part of geometric
identity.

## Decision

`OperationNode` owns one optional author-facing `op_id`.  It is part of node
content, survives graph serialization, and is never stored in topology
metadata.  An explicit id must be a non-empty string without control
characters and must be unique in the active graph.

Every public modeling operator receives a keyword-only `op_id` parameter.  A
missing id is assigned an `auto:<source-callsite>` value with a deterministic
per-session suffix for repeated calls at the same callsite.  Automatic ids are
useful for diagnostics and replay, but `OperationHandle.stable` is false for
automatic and legacy `node:<node_id>` fallbacks.  Callers that need a durable
cross-edit identity provide an explicit id.

Result types implement the `OperationResultMixin` capability, also exported as
`OperationHandlerMixin`.  Its read-only `op_handler` property derives an
immutable `OperationHandle` from the producing node.  The mixin does not add
handler state to a shape or change shape equality, topology, or metadata.
Product values use the same graph lineage identity fields and therefore expose
the same capability.  When a public operator records helper nodes internally,
the wrapper assigns the id to the final result node after the call completes.

`OperationHandle` carries `graph_id`, `node_id`, `op_id`, and the native
operation name.  `OperationOutputHandle` can additionally qualify an output
slot, and `OperationRoleHandle` composes that output with an output-role
predicate.  These are value objects, so they can be passed through query and
editor code without retaining the result object.

## Query contract

QL adds `from_op(handle)` as a serializable predicate.  It matches the direct
outputs of the operation node attached to the candidate's root shape.  It can
also accept a plain id for graph tooling, with optional graph, node, and output
slot witnesses.  `OperationHandle.predicate()` is the preferred spelling.

`from_op` deliberately differs from `operation_event` and `lineage`.  The
former reads operation-event tracking evidence and may describe propagated
history.  The latter identifies a value's producing node.  `from_op` is a
direct-output predicate keyed by the operation identity.

## Compatibility and persistence

The graph JSON field `op_id` is optional.  Old graphs load with an empty id and
remain queryable through an explicitly marked `node:<node_id>` fallback.  New
graphs omit the field when no id exists, preserving old payload shape.  Replay
attaches the original node to outputs, so an explicit handle remains available
after a graph round trip.

## Alternatives considered and rejected

* **Store `handle` on every shape.** Rejected because operation identity is
  provenance, not geometry.  It duplicates state across topology views and
  makes the semantic boundary unclear.
* **Use `node_id` as the public operation id.** Rejected because node ids are
  graph-local allocation details and change when histories are rebuilt.
* **Wrap every return value in a new result object.** Rejected because it
  breaks native type identity, product APIs, and existing operator composition.
* **Use only tags or `operation_event`.** Rejected because those predicates
  describe evidence or propagated history and do not identify one operation
  instance.
* **Keep a process-global map from strings to operations.** Rejected because
  it is not serializable, is unsafe across sessions, and gives no graph-local
  validation.

## Invariants

1. A shape remains a shape.  Its geometric and topological identity does not
   include `op_id`.
2. A handle is immutable and names one operation node.  It is not a topology
   reference and cannot be used as one.
3. Duplicate explicit ids fail before a new operation is recorded when the
   active graph already contains the id.  A duplicate introduced by shared
   lineage is rejected when the final result identity is assigned.
4. `from_op` is deterministic, serializable, and evaluates sub-shapes through
   their shared producing root.
5. Empty or control-character ids are rejected at Python and native recording
   boundaries.

## Checked

* `uv pip install --python .venv/Scripts/python.exe -e . --no-deps`
  (C++ build succeeded; the editable install could not replace a locked
  Windows extension, so the freshly built extension was copied into the
  checkout's development package for verification.)
* `.venv/Scripts/python.exe -m pytest -q test/test_op_handler.py`
  (6 passed)
* `.venv/Scripts/python.exe -m pytest -q test/test_op_handler.py test/test_ql.py
  test/test_graph_lineage.py src/cpp/tests/python/test_product_graph.py
  src/cpp/tests/python/test_ql_api.py`
  (91 passed)
* `.venv/Scripts/python.exe -m pytest -q test/test_graph_model_api.py
  test/test_serialization.py src/cpp/tests/python/test_reactive_session.py`
  (97 passed)
* Manual box-face and product-value checks for `op_handler` and `ql.from_op`.
