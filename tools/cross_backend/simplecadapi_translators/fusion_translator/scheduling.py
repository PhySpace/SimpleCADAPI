"""Keep independent sketch edits adjacent in Fusion's parametric timeline."""
from collections import defaultdict


def schedule_face_extrusions(nodes):
    """A detached press/pull takes its section from the boolean's target solid."""
    tools = {n["node_id"]: n for n in nodes if n["op"] == "make_extrude_rsolid" and not n.get("inputs")}
    if not tools:
        return nodes, {}
    sources = {}
    ordered = []
    for node in nodes:
        if node["node_id"] in tools:
            continue
        refs = node.get("params", {}).get("input_refs", [])
        for key in node.get("inputs", []):
            if key not in tools:
                continue
            if (node["op"] in ("make_union_rsolid", "make_cut_rsolid") and len(refs) == 2
                    and refs[1]["node_id"] == key):
                sources[key] = (refs[0]["node_id"], refs[1]["selector_hint"])
            ordered.append(tools.pop(key))
        ordered.append(node)
    ordered.extend(tools.values())
    return ordered, sources


def contiguous_sketches(nodes):
    """Delay private sketch construction until its face or wire is consumed."""
    groups = defaultdict(list)
    first_use = {}
    finished = set()
    for i, n in enumerate(nodes):
        for ref in n.get("inputs", []):
            first_use.setdefault(ref, i)
        p = n.get("params", {})
        if n["op"] in ("make_face_from_sketch_rface", "make_wire_from_sketch_rwire"):
            sid = (p.get("sketch") or {}).get("sketch_id")
            if sid and sid not in finished:
                groups[sid].append(i)
                finished.add(sid)
        elif n["op"].endswith("_rsketch"):
            sid = p.get("sketch_id")
            if sid and sid not in finished:
                groups[sid].append(i)
    if len(finished) < 2:
        return nodes
    move = {}
    for sid in finished:
        group = groups[sid]
        if nodes[group[0]]["op"] != "make_sketch_rsketch":
            continue
        # A branch that consumes an intermediate snapshot must see it in place.
        members = set(group)
        for i in group[:-1]:
            use = first_use.get(nodes[i]["node_id"], len(nodes))
            if use < group[-1] and use not in members:
                break
        else:
            move.update((i, group[-1]) for i in group[:-1])
    ordered = sorted(range(len(nodes)), key=lambda i: move.get(i, i))
    # First use alone does not detect a second consumer of an earlier revision.
    positions = {nodes[i]["node_id"]:j for j,i in enumerate(ordered)}
    if any(positions.get(ref, -1) >= j for j,i in enumerate(ordered) for ref in nodes[i].get("inputs", [])):
        return nodes
    return [nodes[i] for i in ordered]
