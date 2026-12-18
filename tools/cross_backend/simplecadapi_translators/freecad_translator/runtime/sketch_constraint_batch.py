"""Batch native Sketcher constraints when the initialized geometry is already solved."""


def _sketch_geometry_snapshot(sketch):
    def coordinates(vector):
        return (vector.x, vector.y, vector.z)

    snapshot = []
    for geometry in sketch.Geometry:
        if isinstance(geometry, Part.BSplineCurve):
            values = tuple(v for pole in geometry.getPoles() for v in coordinates(pole))
            values += tuple(geometry.getWeights()) + tuple(geometry.getKnots())
        elif isinstance(geometry, Part.Point):
            values = coordinates(geometry.toShape().Point)
        else:
            edge = geometry.toShape()
            values = tuple(
                v for fraction in (0., .25, .5, .75, 1.)
                for v in coordinates(edge.valueAt(
                    edge.FirstParameter + fraction * (edge.LastParameter - edge.FirstParameter),
                ))
            )
        snapshot.append(values)
    return snapshot


def _same_sketch_geometry(before, after):
    return len(before) == len(after) and all(
        len(left) == len(right) and all(math.isclose(a, b, rel_tol=0, abs_tol=1e-7)
                                      for a, b in zip(left, right))
        for left, right in zip(before, after)
    )


def _try_sketch_constraint_batch(sketch, entries):
    """Return native indices only if the whole group solves in the source configuration."""
    document = sketch.Document
    previous_undo_mode = document.UndoMode
    document.UndoMode = 1
    document.openTransaction("Translate Sketcher constraints")
    try:
        before = _sketch_geometry_snapshot(sketch)
        indices = sketch.addConstraint([Sketcher.Constraint(kind, *args)
                                       for _, kind, args, _, _ in entries])
        for index, (_, _, _, reference, _) in zip(indices, entries):
            if reference is not None:
                _bind_expression(sketch, f"Constraints[{index}]", reference)
        if (len(indices) != len(entries) or sketch.solve() != 0
                or not _same_sketch_geometry(before, _sketch_geometry_snapshot(sketch))):
            document.abortTransaction()
            return None
        document.commitTransaction()
        return indices
    except (AttributeError, RuntimeError, TypeError, ValueError):
        document.abortTransaction()
        return None
    finally:
        document.UndoMode = previous_undo_mode


def _apply_sketch_constraint_batch(sketch, status, entries):
    # Preserve the original priority when a group contains competing constraints.
    if not entries:
        return
    if len(entries) == 1:
        source, kind, args, reference, synthetic = entries[0]
        _safe_add_sketch_constraint(sketch, status, source, kind, *args,
                                    expr_ref=reference, synthetic=synthetic)
        return
    indices = _try_sketch_constraint_batch(sketch, entries)
    if indices is None:
        middle = len(entries) // 2
        _apply_sketch_constraint_batch(sketch, status, entries[:middle])
        _apply_sketch_constraint_batch(sketch, status, entries[middle:])
        return
    for index, (source, kind, args, _, synthetic) in zip(indices, entries):
        _sketch_constraint_status_append(status, source, True, freecad_kind=kind,
                                         index=int(index), args=list(args), synthetic=bool(synthetic))
