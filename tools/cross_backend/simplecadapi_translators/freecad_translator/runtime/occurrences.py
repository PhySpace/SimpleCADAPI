OCCURRENCE_LABEL_COUNTS = {}

OCCURRENCE_ROOT_OBJECTS = {}
OCCURRENCE_OBJECTS = []
OCCURRENCE_CLONES_BY_ROOT = {}
OCCURRENCE_SOURCE_OBJECTS = []

_OCCURRENCE_PRODUCT_TYPES = {
    "App::Part",
    "Assembly::AssemblyObject",
    "Assembly::AssemblyLink",
    "App::MaterialObjectPython",
    "Spreadsheet::Sheet",
}


def _occurrence_is_object(value):
    return value is not None and hasattr(value, "Name") and hasattr(value, "TypeId")


def _occurrence_object_key(value):
    try:
        return str(value.Name)
    except Exception:
        return ""


def _occurrence_is_geometry(value):
    if not _occurrence_is_object(value) or not hasattr(value, "Shape"):
        return False
    if str(getattr(value, "TypeId", "")) in _OCCURRENCE_PRODUCT_TYPES:
        return False
    return not any(
        hasattr(value, prop_name)
        for prop_name in (
            "SimpleCADAssemblyId",
            "SimpleCADPartId",
            "SimpleCADComponentId",
            "SimpleCADConnectorId",
            "SimpleCADMaterialId",
        )
    )


def _occurrence_slug(value):
    token = "".join(ch if str(ch).isalnum() else "_" for ch in str(value or ""))
    token = token.strip("_") or "occurrence"
    if token[0].isdigit():
        token = "occurrence_" + token
    return token[:120]


def _occurrence_label(source, labels):
    node_id = str(getattr(source, "SimpleCADNodeId", "") or "")
    base = str(
        getattr(source, "SimpleCADAssignmentName", "")
        or labels.get(node_id)
        or getattr(source, "Label", "")
        or getattr(source, "SimpleCADOp", "")
        or "Operation"
    )
    count = OCCURRENCE_LABEL_COUNTS.get(base, 0) + 1
    OCCURRENCE_LABEL_COUNTS[base] = count
    return base if count == 1 else f"{base} ({count})"


def _occurrence_copy_link(source, clone, attribute, root_token, path, labels):
    value = getattr(source, attribute, None)
    if not _occurrence_is_object(value) or value is source:
        return
    child = _copy_occurrence(
        value,
        root_token=root_token,
        path=path + (attribute,),
        labels=labels,
    )
    if child is None:
        return
    try:
        setattr(clone, attribute, child)
    except Exception:
        pass


def _occurrence_copy_link_list(source, clone, attribute, root_token, path, labels):
    values = getattr(source, attribute, None)
    if not isinstance(values, (list, tuple)):
        return
    if not values or not all(_occurrence_is_object(value) for value in values):
        return
    children = [
        _copy_occurrence(
            value,
            root_token=root_token,
            path=path + (attribute, str(index)),
            labels=labels,
        )
        for index, value in enumerate(values)
    ]
    if any(child is None for child in children):
        return
    try:
        setattr(clone, attribute, children)
    except Exception:
        pass


def _occurrence_copy_faces(source, clone, root_token, path, labels):
    value = getattr(source, "Faces", None)
    if not isinstance(value, (list, tuple)) or len(value) != 2:
        return
    base, names = value
    if not _occurrence_is_object(base):
        return
    copied_base = _copy_occurrence(
        base,
        root_token=root_token,
        path=path + ("Faces",),
        labels=labels,
    )
    if copied_base is None:
        return
    try:
        clone.Faces = (copied_base, names)
    except Exception:
        pass


def _occurrence_copy_support(source, clone, root_token, path, labels):
    value = getattr(source, "Support", None)
    if not isinstance(value, (list, tuple)) or len(value) != 2:
        return
    base, subelements = value
    if not _occurrence_is_object(base):
        return
    copied_base = _copy_occurrence(
        base,
        root_token=root_token,
        path=path + ("Support",),
        labels=labels,
    )
    if copied_base is None:
        return
    try:
        clone.Support = (copied_base, subelements)
    except Exception:
        pass


def _occurrence_copy_link_sub(source, clone, attribute, root_token, path, labels):
    value = getattr(source, attribute, None)
    if not isinstance(value, (list, tuple)) or len(value) != 2:
        return
    linked, subelements = value
    if not _occurrence_is_object(linked):
        return
    copied = _copy_occurrence(
        linked,
        root_token=root_token,
        path=path + (attribute,),
        labels=labels,
    )
    if copied is None:
        return
    try:
        setattr(clone, attribute, (copied, subelements))
    except Exception:
        pass


def _occurrence_copy_link_sub_list(source, clone, attribute, root_token, path, labels):
    values = getattr(source, attribute, None)
    if not values or source.getTypeIdOfProperty(attribute) != 'App::PropertyLinkSubList':
        return
    children = [
        (_copy_occurrence(linked, root_token=root_token, path=path + (attribute, str(index)),
                          labels=labels), subelements)
        for index, (linked, subelements) in enumerate(values)
    ]
    setattr(clone, attribute, children)


def _occurrence_copy_simplecad_properties(source, clone):
    for prop_name in list(getattr(source, "PropertiesList", []) or []):
        if not str(prop_name).startswith("SimpleCAD"):
            continue
        try:
            if prop_name not in list(getattr(clone, "PropertiesList", []) or []):
                clone.addProperty(
                    source.getTypeIdOfProperty(prop_name),
                    prop_name,
                    source.getGroupOfProperty(prop_name),
                )
            setattr(clone, prop_name, getattr(source, prop_name))
        except Exception:
            pass


def _occurrence_copy_expressions(source, clone):
    if not hasattr(clone, "setExpression"):
        return
    for prop_name, expression in list(getattr(source, "ExpressionEngine", []) or []):
        try:
            clone.setExpression(str(prop_name), str(expression))
        except Exception:
            pass


def _prepare_occurrence_definition_label(source):
    assignment = str(getattr(source, "SimpleCADAssignmentName", "") or "").strip()
    if not assignment:
        return source
    marker = " [definition]"
    if not str(getattr(source, "Label", "")).endswith(marker):
        try:
            source.Label = assignment + marker
        except Exception:
            pass
    return source


def _copy_occurrence(source, *, root_token, path, labels):
    if not _occurrence_is_object(source):
        return None
    copies = OCCURRENCE_CLONES_BY_ROOT.setdefault(root_token, {})
    source_name = _occurrence_object_key(source)
    if source_name in copies:
        return copies[source_name]
    is_product_link = bool(
        getattr(source, "SimpleCADComponentId", "")
        or str(getattr(source, "TypeId", "")) == "Assembly::AssemblyLink"
    )
    native_detail = _is_part_design_edge_detail(source)
    try:
        _prepare_occurrence_definition_label(source)
        if native_detail:
            cloned_base = _copy_occurrence(source.BaseFeature, root_token=root_token,
                                           path=path + ('BaseFeature',), labels=labels)
            detail = source.Tip
            kind, _, property_name = _PART_DESIGN_EDGE_DETAILS[source.SimpleCADOp]
            properties = {property_name: getattr(detail, property_name).Value}
            if kind == 'Chamfer':
                properties.update(ChamferType=str(detail.ChamferType), Size2=detail.Size2.Value,
                                  FlipDirection=detail.FlipDirection)
            clone = _make_part_design_edge_detail(
                source.Name, cloned_base, kind, detail.Base[1], properties, dict(detail.ExpressionEngine),
            )
        else:
            clone = doc.copyObject(source, False)
    except Exception as exc:
        raise RuntimeError(
            f'FreeCAD cannot copy occurrence {getattr(source, "Name", "<unknown>")!r}'
        ) from exc
    copies[source_name] = clone
    OCCURRENCE_OBJECTS.append(clone)
    OCCURRENCE_SOURCE_OBJECTS.append(source)
    _occurrence_copy_simplecad_properties(source, clone)
    if not native_detail:
        _occurrence_copy_expressions(source, clone)
    try:
        clone.Label = _occurrence_label(source, labels)
    except Exception:
        pass
    if native_detail:
        return clone

    attributes = (
        "Base",
        "Tool",
        "Source",
        "Spine",
        "BaseFeature",
        "Profile",
        "Path",
    )
    if not is_product_link:
        attributes = attributes + ("LinkedObject",)
    for attribute in attributes:
        _occurrence_copy_link(source, clone, attribute, root_token, path, labels)
    for attribute in ("Sections", "Shapes", "Sources", "Tools", "Links"):
        _occurrence_copy_link_list(source, clone, attribute, root_token, path, labels)
    _occurrence_copy_faces(source, clone, root_token, path, labels)
    _occurrence_copy_support(source, clone, root_token, path, labels)
    if source.TypeId in ("PartDesign::Plane", "Sketcher::SketchObject"):
        _occurrence_copy_link_sub_list(source, clone, "AttachmentSupport", root_token, path, labels)
        if hasattr(source, "MidplaneBase"):
            for attribute in ("MidplaneBase", "MidplaneReference"):
                _occurrence_copy_link(source, clone, attribute, root_token, path, labels)
    for attribute in ("Spine", "Curve1", "Curve2"):
        _occurrence_copy_link_sub(source, clone, attribute, root_token, path, labels)
    if source.TypeId == 'Surface::Filling':
        for attribute in ('BoundaryEdges', 'Points'):
            _occurrence_copy_link_sub_list(source, clone, attribute, root_token, path, labels)
    return clone


def _occurrence_remove_object(obj):
    if not _occurrence_is_object(obj):
        return
    owned = [child.Name for child in obj.Group] if _is_part_design_edge_detail(obj) else []
    try:
        doc.removeObject(str(obj.Name))
        for name in reversed(owned):
            if doc.getObject(name) is not None:
                doc.removeObject(name)
    except Exception:
        pass


def _occurrence_protected_objects():
    protected = {
        id(root) for root in OCCURRENCE_ROOT_OBJECTS.values() if root is not None
    }

    def protect(obj):
        if not _occurrence_is_object(obj) or id(obj) in protected:
            return
        protected.add(id(obj))
        for child in list(getattr(obj, "Group", []) or []):
            protect(child)

    for value in list(PRODUCT_VALUES.values()):
        if not isinstance(value, dict):
            continue
        for key in ("container", "body", "material_object"):
            protect(value.get(key))
        for component in list(value.get("components", []) or []):
            if isinstance(component, dict):
                protect(component.get("link"))
    return protected


def _occurrence_cleanup_originals(plan):
    global CONSTRUCTION_GROUP
    protected = _occurrence_protected_objects()
    clone_ids = {id(obj) for obj in OCCURRENCE_OBJECTS if obj is not None}
    node_order = {
        str(node_id): index
        for index, node_id in enumerate(
            [
                str(value)
                for root in list((plan or {}).get("roots") or [])
                for value in list(root.get("managed_node_ids") or [])
            ]
        )
    }
    candidates = []
    for root in list((plan or {}).get("roots") or []):
        if not isinstance(root, dict):
            continue
        for node_id in list(root.get("managed_node_ids") or []):
            for obj in list(GRAPH_OUTPUTS.get(str(node_id), []) or []):
                if not _occurrence_is_object(obj):
                    continue
                if id(obj) in protected or id(obj) in clone_ids:
                    continue
                candidates.append((node_order.get(str(node_id), -1), obj))
    seen = set()
    for _index, obj in sorted(candidates, key=lambda item: item[0], reverse=True):
        marker = id(obj)
        if marker in seen:
            continue
        seen.add(marker)
        _occurrence_remove_object(obj)
    for obj in list(GRAPH_SPINE_OBJECTS.values()):
        if id(obj) not in protected and id(obj) not in clone_ids:
            _occurrence_remove_object(obj)
    for obj in list(OCCURRENCE_SOURCE_OBJECTS):
        marker = id(obj)
        if marker in seen or marker in protected or marker in clone_ids:
            continue
        seen.add(marker)
        _occurrence_remove_object(obj)
    doc.recompute()
    if CONSTRUCTION_GROUP is not None:
        try:
            if not list(getattr(CONSTRUCTION_GROUP, "Group", []) or []):
                _occurrence_remove_object(CONSTRUCTION_GROUP)
                CONSTRUCTION_GROUP = None
        except Exception:
            pass


def _occurrence_complete_root(container, root, root_token, labels):
    copies = OCCURRENCE_CLONES_BY_ROOT.setdefault(root_token, {})
    for node_id in list(root.get("managed_node_ids") or []):
        for index, source in enumerate(list(GRAPH_OUTPUTS.get(str(node_id), []) or [])):
            source_name = _occurrence_object_key(source)
            if (
                not source_name
                or source_name in copies
                or not _occurrence_is_geometry(source)
            ):
                continue
            clone = _copy_occurrence(
                source,
                root_token=root_token,
                path=("managed", str(node_id), str(index)),
                labels=labels,
            )
            if clone is None:
                continue
            try:
                container.addObject(clone)
            except Exception as exc:
                raise RuntimeError(
                    f"FreeCAD could not attach upstream occurrence {clone.Name!r}"
                ) from exc
            _set_visibility(clone, False)


def _occurrence_make_root(root, source, labels):
    root_id = str(root.get("root_id") or "model")
    root_token = _occurrence_slug(root_id)
    container_name = "SimpleCADModel_" + root_token
    container = doc.getObject(container_name)
    if container is None:
        container = doc.addObject("App::Part", container_name)
    container.Label = str(root.get("label") or "Model")
    clone = _copy_occurrence(
        source,
        root_token=root_token,
        path=("result",),
        labels=labels,
    )
    if clone is None:
        return None
    try:
        if not str(getattr(clone, "SimpleCADAssignmentName", "") or "").strip():
            result_label = root.get("result_label")
            if result_label:
                clone.Label = str(result_label)
    except Exception:
        pass
    _ensure_string_property(clone, "SimpleCADSemanticRole", "SimpleCAD Semantic")
    clone.SimpleCADSemanticRole = "result"
    _attach_tag_metadata_for_node(clone, str(root.get("result_node_id") or ""))
    try:
        container.addObject(clone)
    except Exception as exc:
        raise RuntimeError(
            f"FreeCAD could not attach result occurrence {clone.Name!r} to {container.Name!r}"
        ) from exc
    _set_visibility(container, True)
    _set_expanded(container, True)
    _occurrence_complete_root(container, root, root_token, labels)
    _set_visibility(clone, True)
    _set_expanded(clone, True)
    _hide_origin_tree(container)
    return container


def _occurrence_make_part_root(root, source, labels):
    product = PRODUCT_VALUES.get(str(root.get("product_node_id") or ""))
    if not isinstance(product, dict):
        return None
    container = product.get("container")
    body = product.get("body")
    if not _occurrence_is_object(container) or not _occurrence_is_object(body):
        return None
    container.Label = str(root.get("label") or container.Label)
    if not str(getattr(body, "SimpleCADAssignmentName", "") or "").strip():
        body.Label = str(root.get("result_label") or _occurrence_label(body, labels))
    _attach_tag_metadata_for_node(body, str(root.get("result_node_id") or ""))
    material = product.get("material")
    if material:
        _apply_material_to_object(body, material)
    _set_visibility(container, True)
    _set_expanded(container, True)
    for child in list(getattr(container, "Group", []) or []):
        if _is_origin_object(child) or _is_connector_object(child):
            _set_visibility(child, False)
        else:
            _set_visibility(child, child is body)
            _set_tree_visibility(child, True)
    _hide_origin_tree(container)
    return container


def _apply_occurrence_tree(plan):
    global OCCURRENCE_LABEL_COUNTS
    if not isinstance(plan, dict):
        return {}
    labels = dict(plan.get("node_labels") or {})
    OCCURRENCE_LABEL_COUNTS = {}
    OCCURRENCE_CLONES_BY_ROOT.clear()
    OCCURRENCE_OBJECTS[:] = []
    OCCURRENCE_SOURCE_OBJECTS[:] = []
    created = {}
    for root in list(plan.get("roots") or []):
        if not isinstance(root, dict):
            continue
        result_node_id = str(root.get("result_node_id") or "")
        outputs = list(GRAPH_OUTPUTS.get(result_node_id, []) or [])
        source = outputs[0] if outputs else None
        if not _occurrence_is_object(source):
            continue
        if str(root.get("kind") or "") == "part":
            container = _occurrence_make_part_root(root, source, labels)
        else:
            container = _occurrence_make_root(root, source, labels)
        if container is not None:
            created[str(root.get("root_id") or container.Name)] = container
    _occurrence_cleanup_originals(plan)
    OCCURRENCE_ROOT_OBJECTS.clear()
    OCCURRENCE_ROOT_OBJECTS.update(created)
    if created:
        active = next(iter(created.values()))
        try:
            doc.ActiveObject = active
        except Exception:
            pass
    return created


def _place_common_result(placement):
    container, = OCCURRENCE_ROOT_OBJECTS.values()
    source, = (obj for obj in container.Group
               if getattr(obj, "SimpleCADSemanticRole", "") == "result")
    link = doc.addObject("App::Link", f"{source.Name}_Placement")
    link.LinkedObject = source
    link.LinkTransform = True
    link.Label = source.Label + " placement"
    container.addObject(link)
    for index, axis in enumerate("xyz"):
        terms = [
            f"({vector[index]}) * (<<{SIMPLECAD_EXPRESSION_SHEET}>>.{EXPR_ALIAS_BY_ID[ref]} - ({origin!r}))"
            for ref, (origin, vector) in placement.items() if vector[index]
        ]
        if terms:
            link.setExpression(f"Placement.Base.{axis}", f"({' + '.join(terms)}) * 1 mm")
    _ensure_string_property(link, "SimpleCADSemanticRole", "SimpleCAD Semantic")
    link.SimpleCADSemanticRole = "result"
    _ensure_string_property(link, "SimpleCADCommonTranslation", "SimpleCAD Semantic")
    link.SimpleCADCommonTranslation = json.dumps(placement, sort_keys=True)
    source.SimpleCADSemanticRole = "definition"
    _set_visibility(source, False)
    _set_visibility(link, True)
    doc.recompute()
    return link


def _set_user_tree_branch(obj, shown, seen=None):
    if not _occurrence_is_object(obj):
        return
    seen = seen if isinstance(seen, set) else set()
    marker = id(obj)
    if marker in seen:
        return
    seen.add(marker)
    _set_tree_visibility(obj, shown)
    for child in list(getattr(obj, "Group", []) or []):
        _set_user_tree_branch(child, shown, seen)


def _enforce_user_tree_roots():
    for obj in list(getattr(doc, "Objects", []) or []):
        _set_tree_visibility(obj, False)
    allowed = []
    for node_id in list((SEMANTIC_PLAN or {}).get("display_product_node_ids") or []):
        product = PRODUCT_VALUES.get(str(node_id))
        container = product.get("container") if isinstance(product, dict) else None
        if _occurrence_is_object(container):
            allowed.append(container)
    for root in list((SEMANTIC_PLAN or {}).get("roots") or []):
        if not isinstance(root, dict) or str(root.get("kind") or "") != "geometry":
            continue
        container = OCCURRENCE_ROOT_OBJECTS.get(str(root.get("root_id") or ""))
        if _occurrence_is_object(container):
            allowed.append(container)
    seen = set()
    for container in allowed:
        _set_user_tree_branch(container, True, seen)


def _restore_occurrence_tree_visibility():
    for container in OCCURRENCE_ROOT_OBJECTS.values():
        _set_visibility(container, bool(getattr(container, "Visibility", True)))
        _set_expanded(container, True)
        _hide_origin_tree(container)
    _enforce_user_tree_roots()
