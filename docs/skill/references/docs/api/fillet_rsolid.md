# fillet_rsolid

## API Definition

```python
def fillet_rsolid(solid, edges, radius, *, result_tag=None, generated_faces_tag=None, strategy_auto_y_patch=False, end_radius=None, op_id: Optional[str] = None)
```

*Source: operators/features.py*

## Import Surface

- top-level: `from simplecadapi import fillet_rsolid`

## Description

Apply fillets, with optional tagging of kernel-proven patch faces. Set end_radius to vary the radius from the start to the end in increasing curve parameter order on each independent open edge. Tangent chains and strategy_auto_y_patch require a constant radius.

``solid`` may also be the list of pieces a cut that split a body returns: each piece gets the picked edges that lie on it, a piece with none is kept as it is, and the result is the list of pieces in the same order. A selector is resolved on every piece and its cardinality (``exactly``/``at_least``/``at_most``) is checked on the edges of all of them.

Where a concave and a convex selected edge meet tangentially or nearly so (a post flush with a plate side, a wall a few degrees off it), two rolling-ball bands cannot meet: one ball lies outside the material, the other inside. By default the kernel runs its standard algorithm first and, only at such a junction and only when the standard result fails or is invalid or self-intersecting, closes the junction with the pinch corner: both bands taper along one shared curve on the common face to a single point at the junction vertex (each band an exact variable-radius rolling-ball surface, G1 to its supports and along the shared curve; at the section where the taper starts the convex band continues G1, as in Plasticity, and the concave band meets its constant-radius band with a crease, about 17 degrees at r = 5 on a post flush with a plate side; where that layout does not fit or would crease more than 30 degrees, the crease is shared between both sides). If the pinch fails its checks, the Y transition is tried: both bands stop where they touch the shared face and two G1 ribbons join them. A valid standard result is kept. ``strategy_auto_y_patch=True`` takes the Y transition first wherever there is such a junction. Every other edge, and both bands away from the junction, use the standard algorithm; the ribbons are tagged like the bands (``fillet.patch``). The SDK includes this strategy in its OCCT 8.0.2 kernel.
