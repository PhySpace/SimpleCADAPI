# Operation identity, topology history and propagation

Decision record for the 2026-12-20 TNP discussion, following
[operation handles](operation-handler-mixin.md). The owner asked how a stable operation identity
can improve persistent selection, and suggested reserving propagation policy for the rules that
carry labels. We agreed to separate the facts of an evaluation, the operation or input the author
means, and what the consuming feature accepts. This extends the stable reference design.

## Why this matters

We ran two radius 2 holes at x = -10 and +10 through a 40 by 20 by 10 plate. The initial
left wall was selected. The legacy reference stored the cylinder role, feature, occurrence
and parameter digest. Swapping positions preserved the exact final B-rep. The digest still
found the left cylinder, now the outlet. Suppressing the inlet left the outlet as the only
candidate. Both edits returned `ok`. A geometry guard cannot tell port functions apart.

There are two legitimate dependencies. A reference to the cylinder side follows that tool.
A reference to the part of the tool side contributed at `inlet.cut` follows the cut even
if the author substitutes the tool. Picking alone cannot distinguish the two. Keep the birth
semantics of `ref.of` and make the second dependency directly expressible. A cut can record
the wall as modified, with a fragment derivation, even when only one wall survives.

## Audit and decisions

| Existing mechanism | Decision | Observable contract |
| --- | --- | --- |
| Shape `Lineage` and `ValueLineage` | Share `NodeOutputRef` and preserve the old type aliases | One evaluation address consists of graph, node and slot. A tag view can still have a separate topology owner. |
| `TopoDelta`, `TopoRef` | Keep one record of each step and derive lineage from the recorded relations | A path can branch and merge. Recording history and propagating a tag are independent. |
| `TagPropagation` and `LineagePolicy` | Expose `TagPropagationPolicy` with containment and history axes | The wire keys remain `topology` and `lineage` for schema 1.0. Reject conflicting public arguments. |
| `OperationHandle`, `ql.from_op` | Scope explicit ids by graph and allow renumbering. Preserve direct output semantics, slot and role | Automatic ids stay node-local. Explicit node restrictions in already serialized queries still apply. |
| `StableNodeKey` | Persist an explicit `op_id` along with a reusable `graph_id` and optional operation type check | A missing, ambiguous, foreign or incompatible named operation cannot fall back to a similar operation. Use the same graph id across builds of one model. |
| Legacy keys | Keep feature, type, upstream occurrence and optional digest for v1 and automatic nodes | Existing records retain their semantics and known limitations. No inference of a new id from a digest. |
| `ElementRef` | Qualify the result by role, position, incident faces or input relation. Resolve at the operation and then walk later deltas | A named role must be unique unless the author supplies an ordinal. Input evidence must be present. A positional sub-element or output slot remains sensitive to reordering. |
| `FollowMode` | Keep the distinction between identity and derived traversal | This determines which relations are traversed. |
| Consumption | Keep factual resolution separate from acceptance of splits and merges, and from extracting an oriented support plane | A contact can accept all fragments and reject growth. A plane consumer must check coplanarity and orientation. A plane alone has no in-plane frame. |

## Alternatives

A global operation lookup risks crossing model boundaries. The target upstream closure already
provides a bounded search space. Replacing a missing named operation with a geometrically similar
one repeats the two-hole failure. Treating every face of the result of a cut as a new wall includes
unchanged plate faces. Storing a second independently updated history risks disagreement with the
kernel evidence. Driving reference acceptance from tag settings would make removing a label change
what geometry a downstream feature consumes.

## Using the implementation

See the [executable examples](../docs/skill/references/ql-recipes.md#stable-references-across-rebuilds)
and [offline walkthrough](../tools/research/operation_refs/index.html). Run
`python tools/research/operation_refs/capture.py` with the built SDK to refresh the measurements.
The comparison evaluates an existing v1 pick and two explicit dependencies against the same six builds.
`test/test_operation_references.py` also checks all 32 combinations of reversing tool position,
swapping the cutter assignment, suppressing the inlet cut, reversing the cut order and inserting an
unrelated operation. A single cut with two tools needs a source identifying the intended contribution.

The native walk records a named step's `op_id` in the hop. A missing positional target produces
`lost` with `target_missing`. `anchor_ambiguous` means the initial question has multiple answers.
A `split` means there was a definite anchor with multiple descendants. Accepting all fragments
only applies to the latter. An earlier merge remains visible to consumers through `lineage.merged`.
`ResolutionPolicy` belongs to the consuming query. The default record stays unchanged. The optional
policy travels beside the reference in a query, including through export and replay.

The wrappers handle `op_id` before dispatch to C++. The SDK catalog therefore reads the geometry
types from the native binding and the extra keyword from each wrapper's public signature. It reports
the tag propagation parameter separately. No extra parameter is implied on an unwrapped callable.

## Commit series

- DECISION: Separate node output addresses and tag propagation from topology history
- DECISION: Rebind named topology references at the operation and its input witnesses
- DECISION: Let consumers choose split and merge acceptance independently of history
- DECISION: Expose named history steps and report missing output topology as lost
- DECISION: Expose operation identity and propagation in the SDK catalog
- DECISION: Check the public operation contract and disambiguate two tools at one cut
- DECISION: Exercise operation references and document their limits across rebuilds
