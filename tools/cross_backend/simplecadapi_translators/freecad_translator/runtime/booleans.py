"""Native Boolean history for intersections with rounded envelopes."""


def _mirror_input(source):
    if source.TypeId != 'App::Link':
        return source
    # Mirroring dereferences links without applying their individual placements.
    placed = doc.addObject('Part::Compound', source.Name + '_Placed')
    placed.Links = [source]
    return placed


def _multi_union(name, inputs):
    # Copying a tangent MultiFuse into the final tree can drop the rounded base.
    sequential = (_is_part_design_edge_detail(inputs[0])
                  and any(tool.TypeId == 'Part::Mirroring' for tool in inputs[1:]))
    largest = max(abs(part.Shape.Volume) for part in inputs)
    if not sequential:
        obj = doc.addObject('Part::MultiFuse', name)
        obj.Shapes = inputs
        doc.recompute()
        if abs(obj.Shape.Volume) >= largest * (1. - 1.e-6):
            return obj
        doc.removeObject(obj.Name)
    result = inputs[0]
    for i, tool in enumerate(inputs[1:], 1):
        part = doc.addObject('Part::Fuse', name if i == len(inputs)-1 else f'{name}_step_{i}')
        part.Base, part.Tool = result, tool
        result = part
    doc.recompute()
    if abs(result.Shape.Volume) < largest * (1. - 1.e-6):
        raise RuntimeError(f'{name} lost input volume during fusion')
    return result


def _has_contacting_boxes(tools):
    if not all(t.TypeId == 'Part::Box' for t in tools):
        return False
    bounds = [t.Shape.BoundBox for t in tools]
    for i, a in enumerate(bounds):
        for b in bounds[:i]:
            overlap = (min(a.XMax, b.XMax) - max(a.XMin, b.XMin),
                       min(a.YMax, b.YMax) - max(a.YMin, b.YMin),
                       min(a.ZMax, b.ZMax) - max(a.ZMin, b.ZMin))
            if min(overlap) >= -1e-7 and sum(length > 1e-7 for length in overlap) >= 2:
                return True
    return False


def _multi_tool_cut(name, base, tools):
    # Adjacent boxes can leave self-intersections in intermediate sequential cuts.
    if _has_contacting_boxes(tools):
        combined = doc.addObject('Part::MultiFuse', name + '_tools')
        combined.Shapes = tools
        combined.Refine = True
        _set_visibility(combined, False)
        tools = [combined]
    for index, tool in enumerate(tools, start=1):
        final = index == len(tools)
        cut = doc.addObject('Part::Cut', name if final else f'{name}_step_{index}')
        cut.Base = base
        cut.Tool = tool
        if not final:
            _set_visibility(cut, False)
        base = cut
    return base


def _is_driven_round_envelope(obj):
    return obj.TypeId == 'Part::MultiFuse' and any(
        _is_part_design_edge_detail(part)
        and part.Tip.TypeId == 'PartDesign::Fillet'
        and any(path == 'Radius' for path, _ in part.Tip.ExpressionEngine)
        for part in obj.Shapes
    )


def _is_valid_single_solid(shape):
    return not shape.isNull() and len(shape.Solids) == 1 and shape.isValid() and shape.Volume > 0


def _same_solid_region(left, right):
    if not (_is_valid_single_solid(left) and _is_valid_single_solid(right)):
        return False
    overlap = left.common(right)
    if not _is_valid_single_solid(overlap):
        return False
    return all(math.isclose(shape.Volume, overlap.Volume, rel_tol=1e-7, abs_tol=1e-9)
               for shape in (left, right))


def _make_solid_common(name, base, tool):
    common = doc.addObject('Part::Common', name)
    common.Base = base
    common.Tool = tool
    if _is_driven_round_envelope(tool):
        target, envelope = base, tool
    elif _is_driven_round_envelope(base):
        target, envelope = tool, base
    else:
        return common

    # OCCT can produce an invalid boundary when clipping through the seams
    # of a union containing a parametric round. Clip the members separately,
    # then fuse them to represent the same intersection.
    generated = []
    try:
        for index, member in enumerate(envelope.Shapes, start=1):
            clip = doc.addObject('Part::Common', f'{common.Name}_clip_{index}')
            generated.append(clip)
            clip.Base = target
            clip.Tool = member
            clip.Refine = False
        fused = doc.addObject('Part::MultiFuse', f'{common.Name}_distributed')
        generated.append(fused)
        fused.Shapes = generated[:-1]
        fused.Refine = common.Refine
        doc.recompute()
        if (all(not clip.Shape.isNull() and clip.Shape.Solids and clip.Shape.isValid()
                for clip in generated[:-1])
                and _same_solid_region(common.Shape, fused.Shape)):
            doc.removeObject(common.Name)
            for clip in generated[:-1]:
                _set_visibility(clip, False)
            return fused
    except (Part.OCCError, RuntimeError, ValueError):
        # An unsuccessful candidate must leave the ordinary intersection intact.
        pass
    for candidate in reversed(generated):
        doc.removeObject(candidate.Name)
    return common
