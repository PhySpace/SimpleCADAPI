"""Rebind broken native edge references with the shared GSM matcher."""


_FREECAD_EDIT_EDGE_GSM = GSM_DEFAULTS._replace(approximate=8.0, separation=0.35, relative_separation=0.30)


def _repair_edge_faces(shape, edge):
    try:
        faces = shape.ancestorsOfType(edge, Part.Face)
        if len(faces) == 2:
            return [(type(face.Surface).__name__, _candidate_face_normal(face)) for face in faces]
    except (AttributeError, RuntimeError, TypeError, ValueError):
        pass
    return None


def _same_repair_edge_faces(previous, current):
    if previous is None or current is None:
        return False
    for ordering in (current, current[::-1]):
        compatible = True
        for (prior_type, normal), (new_type, new_normal) in zip(previous, ordering):
            if prior_type != new_type:
                compatible = False
            if prior_type == 'Plane' and (
                normal is None or new_normal is None
                or sum(a * b for a, b in zip(normal, new_normal)) < math.cos(math.radians(20))
            ):
                compatible = False
        if compatible:
            return True
    return False


def _translated_repair_edge_signature(signature, delta):
    result = dict(signature)
    for key in ('center', 'start', 'end'):
        if signature.get(key) is not None:
            result[key] = tuple(value + offset for value, offset in zip(signature[key], delta))
    if signature.get('bbox'):
        result['bbox'] = {key: tuple(value + offset for value, offset in zip(point, delta))
                          for key, point in signature['bbox'].items()}
    return result


def _shared_repair_edge_translation(shape, names, entries):
    """Use a rigid translation only when every surviving reference confirms it."""
    candidates = []
    for name, (previous, _) in zip(names, entries):
        if not name.startswith('Edge'):
            continue
        current = _safe_freecad_geometry_signature(shape.getElement(name), {'kind': 'edge'})
        if current is None or current.get('center') is None or previous.get('center') is None:
            return None
        candidates.append((previous, current))
    if len(candidates) < 2:
        return None
    prior, updated = candidates[0]
    if not any(math.dist(prior['center'], other['center']) > 1e-6 for other, _ in candidates[1:]):
        return None
    delta = tuple(after - before for before, after in zip(prior['center'], updated['center']))
    if math.hypot(*delta) <= 1e-7:
        return None
    if all(_gsm_score(current, _translated_repair_edge_signature(previous, delta)) <= GSM_DEFAULTS.exact
           for previous, current in candidates):
        return delta
    return None


def _capture_freecad_edge_references(document):
    references = {}
    for feature in document.Objects:
        if feature.TypeId not in ('PartDesign::Fillet', 'PartDesign::Chamfer'):
            continue
        support, names = feature.Base
        if support is None or not names or any(not name.startswith('Edge') for name in names):
            continue
        shape = support.Shape
        edges = [shape.getElement(name) for name in names]
        entries = [(_safe_freecad_geometry_signature(edge, {'kind': 'edge'}), _repair_edge_faces(shape, edge))
                   for edge in edges]
        if all(signature for signature, _ in entries):
            references[feature.Name] = (support.Name, entries)
    return references


def _repair_freecad_edge_references(document, references, *, in_transaction=False):
    """After recomputing an edit, repair lost links in dependency order.

    Only replace links marked missing by FreeCAD. Surviving native links are
    authoritative. Commit a feature's replacements together and retain logs
    when GSM cannot resolve the entire selection or the kernel rejects it.
    """
    repairs = []
    for feature in reversed(document.TopologicalSortedObjects):
        if feature.Name not in references or not {'Invalid', 'Error'}.intersection(feature.State):
            continue
        support, names = feature.Base
        support_name, signatures = references[feature.Name]
        if (support is None or support.Name != support_name or len(names) != len(signatures)
                or not any(name.startswith('?Edge') for name in names)):
            continue
        record = {'feature': feature.Name, 'support': support.Name, 'before': list(names)}
        repairs.append(record)
        shape = support.Shape
        try:
            reserved = {int(name[4:]) - 1 for name in names if name.startswith('Edge')}
            candidates = [(index, signature) for index, signature in _selector_candidates(shape, {'kind': 'edge'})
                          if index not in reserved]
            proposals = {}
            matching_modes = {}
            adjacent_faces = {}
            translation = _shared_repair_edge_translation(shape, names, signatures)
            for position, (name, (source, previous_faces)) in enumerate(zip(names, signatures)):
                if not name.startswith('?Edge'):
                    continue
                # Evaluate each source against the same candidates. A shared
                # best match is ambiguous, irrespective of iteration order.
                label = f'{feature.Name}.{name}'
                try:
                    proposals[position] = _resolve_gsm_indices(candidates, source, label)
                    matching_modes[name] = 'gsm'
                except GSMMatchError as original_error:
                    if previous_faces is None:
                        raise
                    constrained = []
                    for index, signature in candidates:
                        if not _gsm_compatible(signature, source):
                            continue
                        if index not in adjacent_faces:
                            adjacent_faces[index] = _repair_edge_faces(shape, shape.Edges[index])
                        if _same_repair_edge_faces(previous_faces, adjacent_faces[index]):
                            constrained.append((index, signature))
                    if not constrained:
                        raise original_error
                    if translation is not None:
                        moved = _translated_repair_edge_signature(source, translation)
                        try:
                            proposals[position] = _resolve_gsm_indices(constrained, moved, label)
                        except GSMMatchError:
                            pass
                        else:
                            matching_modes[name] = 'gsm_with_reference_translation'
                            continue
                    proposals[position] = [_gsm_select(constrained, source, label, _FREECAD_EDIT_EDGE_GSM)]
                    matching_modes[name] = 'gsm_with_adjacent_faces'
            flattened = [candidate for group in proposals.values() for candidate in group]
            if len(flattened) != len(set(flattened)):
                raise GSMMatchError('GSM: multiple lost references resolve to the same edge')
            rebound = [item for pos, name in enumerate(names)
                       for item in ([f'Edge{index + 1}' for index in proposals[pos]]
                                    if pos in proposals else [name])]
            record['matching_modes'] = matching_modes
        except (GSMMatchError, RuntimeError, TypeError, ValueError) as error:
            record.update(status='unresolved', error=str(error))
            continue
        # FreeCAD disables undo in a headless document by default. A failed
        # candidate must leave the unresolved native reference intact.
        if not in_transaction:
            previous_undo_mode = document.UndoMode
            document.UndoMode = 1
            document.openTransaction('Repair FreeCAD edge references')
        try:
            feature.Base = (support, rebound)
            document.recompute()
            if ({'Invalid', 'Error'}.intersection(feature.State) or feature.Shape.isNull()
                    or not feature.Shape.isValid()):
                raise RuntimeError(feature.getStatusString())
        except Exception as error:
            if in_transaction:
                raise
            document.abortTransaction()
            document.recompute()
            record.update(status='rebuild_failed', proposed=rebound, error=str(error))
        else:
            if not in_transaction:
                document.commitTransaction()
            record.update(status='rebound', after=list(feature.Base[1]))
        finally:
            if not in_transaction:
                document.UndoMode = previous_undo_mode
    return repairs


def edit_freecad_parameter(sheet, cell, value, result):
    """Update a generated spreadsheet cell in native units, repairing lost edge links if needed."""
    document = sheet.Document
    if result.Document != document or not math.isfinite(float(value)):
        raise ValueError('Invalid document or parameter value')
    references = _capture_freecad_edge_references(document)
    undo = document.UndoMode
    document.UndoMode = 1
    document.openTransaction('Edit SimpleCAD parameter')
    try:
        sheet.set(cell, str(value))
        document.recompute()
        repairs = _repair_freecad_edge_references(document, references, in_transaction=True)
        invalid = [obj.Name for obj in document.Objects if {'Invalid', 'Error'}.intersection(obj.State)]
        if invalid or result.Shape.isNull() or not result.Shape.isValid() or len(result.Shape.Solids) != 1:
            raise RuntimeError(f'Invalid result after parameter edit: {invalid}')
        if not math.isclose(float(sheet.get(cell)), float(value), rel_tol=1e-8, abs_tol=1e-9):
            raise RuntimeError(f'FreeCAD value did not persist in {cell}')
        document.commitTransaction()
        return repairs
    except Exception:
        document.abortTransaction()
        document.recompute()
        raise
    finally:
        document.UndoMode = undo
