"""Preserve source expressions while converting trusted SimpleCAD part programs."""
from __future__ import annotations

import hashlib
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


def notebook_manifest(path):
    """Record a part notebook and retain math only where the recorded geometry agrees."""
    source = Path(path).resolve()
    digest = hashlib.sha256(source.read_bytes()).hexdigest()
    payload = load_notebook_payload(source)
    manifest = dict(model=source.parent.name if source.name == "model.py" else source.stem,
                    source=str(source), source_sha256=digest, graph=payload["graph"],
                    expression_graph=payload.get("expression_graph", {}),
                    tolerance_graph=payload.get("tolerance_graph", {}),
                    frame_graph=payload.get("frame_graph", {}),
                    result_node_ids=payload["leaf_ids"], units=payload.get("owner", {}).get("units", "mm"))
    return preserve_math(manifest)[0]
