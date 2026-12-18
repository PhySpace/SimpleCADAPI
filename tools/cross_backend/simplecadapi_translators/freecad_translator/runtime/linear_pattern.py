"""Editable Part Design construction for a periodic extruded profile."""


def _make_linear_profile_pattern(name, plan):
    unavailable = {'op': 'make_extrude_rsolid', 'reason': 'Native repeat count was not translated'}
    if Sketcher is None:
        GRAPH_LIMITATIONS[plan['extrusion']] = unavailable
        return None
    formulas = {}
    for key in ('length', 'pitch', 'base', 'top', 'depth'):
        reference = _expr_ref_to_freecad_expr({'expr_id': plan[key + '_id']})
        if reference is None and key != 'depth':
            GRAPH_LIMITATIONS[plan['extrusion']] = unavailable
            return None
        formulas[key] = reference or repr(float(plan['depth']))
    body = doc.addObject('PartDesign::Body', name)
    try:
        body.Placement.Base = _vec(plan['origin'])
        plate = body.newObject('PartDesign::AdditiveBox', f'{name}_BasePlate')
        plate.setExpression('Length', f"({formulas['length']}) * 1 mm")
        plate.setExpression('Width', f"({formulas['base']}) * 1 mm")
        plate.setExpression('Height', f"({formulas['depth']}) * 1 mm")
        doc.recompute()

        profile = body.newObject('Sketcher::SketchObject', f'{name}_RepeatProfile')
        outline = plan['outline']
        vertices = [outline[index] for index in (5, 4, 3, 2)]
        for start, end in zip(vertices, vertices[1:] + vertices[:1]):
            profile.addGeometry(Part.LineSegment(App.Vector(*start, 0), App.Vector(*end, 0)), False)
        for index in range(len(vertices)):
            profile.addConstraint(Sketcher.Constraint('Coincident', index, 2, (index + 1) % len(vertices), 1))
        length, pitch, base, top = (formulas[key] for key in ('length', 'pitch', 'base', 'top'))
        first, second = plan['peak_offsets']
        for index, ((x, y), (u, v)) in enumerate(zip(vertices, (
            (f'{length} - {pitch}', base), (f'{length} - {second!r}', top),
            (f'{length} - {first!r}', top), (length, base),
        ))):
            for kind, value, formula in (('DistanceX', x, u), ('DistanceY', y, v)):
                dim = profile.addConstraint(Sketcher.Constraint(kind, index, 1, value))
                profile.setExpression(f'Constraints[{dim}]', f'({formula}) * 1 mm')

        pad = body.newObject('PartDesign::Pad', f'{name}_RepeatPad')
        pad.Profile = profile
        pad.setExpression('Length', f"({formulas['depth']}) * 1 mm")
        doc.recompute()
        pattern = body.newObject('PartDesign::LinearPattern', f'{name}_LinearPattern')
        pattern.Originals = [pad]
        pattern.Direction = (profile, ['H_Axis'])
        pattern.Reversed = True
        pattern.Mode = 'Spacing'
        pattern.setExpression('Offset', f'({pitch}) * 1 mm')
        ratio = f'({length}) / ({pitch})'
        pattern.setExpression('Occurrences', f'max(1; floor({ratio}))')
        for feature in (pad, pattern):
            feature.setExpression('Suppressed', f'({ratio}) < 1')
        body.Tip = pattern
        doc.recompute()

        baseline_outline = Part.makePolygon([body.Placement.multVec(App.Vector(*p, 0))
                                             for p in outline + outline[:1]])
        expected = Part.Face(baseline_outline).extrude(App.Vector(0, 0, plan['depth']))
        result = body.Shape
        if (not profile.FullyConstrained or pattern.Occurrences != plan['count']
                or result.isNull() or len(result.Solids) != 1 or not result.isValid()
                or any({'Error', 'Invalid'}.intersection(feature.State) for feature in body.Group)):
            raise ValueError('Native linear pattern did not match the original repeat count or rebuild')
        allowance = max(1e-9, expected.Volume * 1e-8)
        common = expected.common(result).Volume
        if abs(expected.Volume - common) > allowance or abs(result.Volume - common) > allowance:
            raise ValueError('Native linear pattern did not match the original profile extrusion')
    except Exception as error:
        for child in reversed(body.Group):
            doc.removeObject(child.Name)
        doc.removeObject(body.Name)
        GRAPH_LIMITATIONS[plan['extrusion']] = {
            **unavailable, 'reason': f"{unavailable['reason']}: {error}",
        }
        return None
    for feature in (plate, profile, pad):
        _set_visibility(feature, False)
    return body
