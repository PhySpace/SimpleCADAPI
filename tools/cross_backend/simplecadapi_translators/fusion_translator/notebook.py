"""Preserve source expressions while converting trusted SimpleCAD part programs."""
from __future__ import annotations

import hashlib
from contextlib import contextmanager
from pathlib import Path

from ..freecad_translator.source_capture import (
    _same_operation_snapshots, load_notebook_payload, preserve_notebook_math,
)


def same_geometry(original, candidate):
    """Keep frozen selector hints, checking all geometry and order before using formulas."""
    for a,b in zip(original["graph"]["nodes"],candidate["graph"]["nodes"]):
        for field in ("selected_edges","selected_faces"):
            for left,right in zip(a["params"].get(field,[]),b["params"].get(field,[])):
                hint=left.get("selector_hint")
                target=right.get("selector_hint")
                if hint and target and "tags" in hint:
                    target["tags"]=hint["tags"]
    return _same_operation_snapshots(original,candidate)


def preserve_math(manifest):
    source=Path(manifest["source"])
    raw=source.read_bytes()
    if hashlib.sha256(raw).hexdigest()!=manifest["source_sha256"]:
        raise ValueError(f"Source changed: {source}")
    if b"math.sqrt" not in raw:
        return manifest, "no_sqrt"
    baseline=dict(manifest,leaf_ids=manifest["result_node_ids"])
    captured,details=preserve_notebook_math(source,baseline,snapshot_check=same_geometry)
    if details["status"]!="math_retained":
        return manifest,details["status"]
    for original,node in zip(manifest["graph"]["nodes"],captured["graph"]["nodes"]):
        node["params"]=original["params"]
    return dict(manifest,graph=captured["graph"],expression_graph=captured["expression_graph"],
                math_capture=details),details["status"]


def _missing_sections(graph):
    for node in graph["nodes"]:
        op = node["op"]
        if op in {"make_extrude_rsolid", "make_revolve_rsolid", "make_translate_rshape",
                  "make_rotate_rshape"} and not node["inputs"]:
            return True
        if op == "make_loft_rsolid" and len(node["inputs"]) < node["params"].get("profile_count", 0):
            return True
    return False


@contextmanager
def _record_picked_sections():
    """Re-bind detached QL picks in the current cell's recording session."""
    from simplecadapi import ql

    resolve = ql.ShapeSelector.resolve

    def recorded(query, scope, *args, **kwargs):
        picked = resolve(query, scope, *args, **kwargs)
        if len(picked) != 1:
            return picked
        obj = picked[0]
        ref = obj._topo_ref()
        if not ref or ref["kind"] not in ("FACE", "WIRE"):
            return picked
        name = ref["kind"].lower() + "s"
        getter = getattr(scope, "get_" + name, None)
        if not getter:
            return picked
        # Index only within this source snapshot. The exported node carries
        # a full geometry signature and Fusion resolves it against its parent.
        shapes = resolve(getattr(ql, name)(), scope)
        ids = [i for i, item in enumerate(shapes) if obj.same_topology(item)]
        if len(ids) != 1:
            return picked
        selection = getter(ids[0])
        return [selection] if obj.same_topology(selection) else picked

    ql.ShapeSelector.resolve = recorded
    try:
        yield
    finally:
        ql.ShapeSelector.resolve = resolve


def notebook_manifest(path):
    """Record a part notebook and retain math only where the recorded geometry agrees."""
    source = Path(path).resolve()
    digest = hashlib.sha256(source.read_bytes()).hexdigest()
    payload = load_notebook_payload(source)
    if _missing_sections(payload["graph"]):
        with _record_picked_sections():
            recovered = load_notebook_payload(source)
        if not _missing_sections(recovered["graph"]):
            payload = recovered
    manifest = dict(model=source.parent.name if source.name == "model.py" else source.stem,
                    source=str(source), source_sha256=digest, graph=payload["graph"],
                    expression_graph=payload.get("expression_graph", {}),
                    tolerance_graph=payload.get("tolerance_graph", {}),
                    frame_graph=payload.get("frame_graph", {}),
                    result_node_ids=payload["leaf_ids"], units=payload.get("owner", {}).get("units", "mm"))
    return preserve_math(manifest)[0]
