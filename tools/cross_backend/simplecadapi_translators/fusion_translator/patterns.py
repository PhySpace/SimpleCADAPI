"""Recognize complete circular copies consumed as an unordered Boolean tool set."""
from collections import defaultdict
import math


def circular_copies(nodes, results):
    children = defaultdict(list)
    rotations = defaultdict(list)
    identities = {}
    for node in nodes:
        inputs = node.get("inputs", [])
        for key in inputs:
            children[key].append(node)
        if (node["op"] == "make_translate_rshape" and len(inputs) == 1
                and not node.get("param_exprs", {}).get("vector")
                and node["params"].get("vector") == [0,0,0]):
            identities[node["node_id"]] = inputs[0]
        if node["op"] != "make_rotate_rshape" or len(inputs) != 1:
            continue
        p = node["params"]
        refs = node.get("param_exprs", {})
        if refs.get("axis") or refs.get("angle"):
            continue
        direction = p.get("axis", [0,0,1])
        if not isinstance(direction, (list,tuple)) or direction.count(0) != 2:
            continue
        axis = next(i for i,v in enumerate(direction) if v)
        origin = p.get("origin", [0,0,0])
        offsets = refs.get("origin") or [None]*3
        if any(origin[i] or offsets[i] for i in range(3) if i != axis):
            continue
        angle = math.copysign(1, direction[axis]) * p["angle"]
        rotations[inputs[0],axis].append((angle % 360, node["node_id"]))
    groups = {}
    for (seed,axis), members in rotations.items():
        count = len(members) + 1
        if count < 4:
            continue
        members.sort()
        if any(not math.isclose(a,360*i/count,abs_tol=1e-7) for i,(a,_) in enumerate(members,1)):
            continue
        keys = tuple(k for _,k in members)
        if any(k in results or len(children[k]) != 1 for k in keys):
            continue
        target = children[keys[0]][0]
        if any(children[k][0] is not target for k in keys):
            continue
        if target["op"] not in ("make_union_rsolid", "make_cut_rsolid"):
            continue
        if seed not in (identities.get(k,k) for k in target["inputs"]):
            continue
        tools = target["params"].get("input_refs", [])
        if tools and any(t.get("kind") != "SOLID" or t.get("output_slot",0) for t in tools):
            continue
        first = tools[0]["node_id"] if tools else target["inputs"][0]
        if first in keys:
            continue
        for k in keys:
            groups[k] = (seed, axis, keys)
    return groups
