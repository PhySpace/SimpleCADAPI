"""Refresh the offline walkthrough with actual SDK results. Run after rebuilding the native module."""

import json
from pathlib import Path

import simplecadapi as s
from simplecadapi import ql, ref

PAGE = Path(__file__).with_name("index.html")
DATA = '<script type="application/json" id="measurements">'


def ports(edit, named=True):
    def op(key):
        return key if named else None

    inlet = None
    x = 10 if edit == "swap" else -10
    with s.GraphSession("ports", namespace="block") as session:
        if edit == "order":
            s.make_sphere_rsolid(1, op_id=op("aux"))
        part = s.make_box_rsolid(40, 20, 10, op_id=op("base"))
        tools = [s.make_cylinder_rsolid(2, 14, (x, 0, -2), op_id=op("inlet.tool")),
                 s.make_cylinder_rsolid(2, 14, (-x, 0, -2), op_id=op("outlet.tool"))]
        if edit in ("change", "reuse"):
            tools.reverse()
        for i in ((1, 0) if edit == "order" else (0, 1)):
            if i == 0 and edit in ("suppress", "reuse"):
                continue
            part = s.cut_rsolid(part, tools[i], op_id=op(("inlet.cut", "outlet.cut")[i]))
            if i == 0:
                inlet = part
    return session, part, inlet


def picked(part):
    (wall,) = [f for f in ql.faces().resolve(part) if round(f.get_center().x) == -10]
    return ref.of(wall, part)


def measure_ports():
    _, legacy, _ = ports("initial", named=False)
    _, base, cut = ports("initial")
    refs = [picked(legacy), picked(base), ref.face(op=cut.op_handler, from_input="tool", source_role="cylinder.side")]
    result = {"code": [r.code() for r in refs]}
    for edit in ("initial", "swap", "change", "suppress", "reuse", "order"):
        session, part, _ = ports(edit)
        nodes = {node.node_id: node for node in session.graph.nodes}
        steps = []
        for node in nodes.values():
            if not node.op_id.endswith(".cut"):
                continue
            (wall,) = [entry for entry in node.topo_delta.entries if entry.origin_role == "tool"
                       and entry.event.name != "DELETED" and entry.ref.kind.name == "FACE"]
            (parent,) = wall.parent_refs
            tool = nodes[parent.node_id]
            steps.append(dict(cut=node.op_id, node=node.node_id, tool=tool.op_id, parent=parent.topo_id,
                              child=wall.ref.topo_id, event=wall.event.name.lower(), derivation=wall.metadata["derivation"]))
        hits = []
        for r in refs:
            resolved = r.resolve(part)
            entity = resolved.entities[0] if resolved.status == "ok" else None
            hits.append(dict(status=resolved.status, reason=resolved.reason, x=round(entity.get_center().x) if entity else None,
                             hops=[h.get("op_id") for h in resolved.lineage.hops]))
        holes = sorted(round(f.get_center().x) for f in ql.faces().resolve(part) if f._geom_type() == "CYLINDER")
        result[edit] = dict(steps=steps, hits=hits, holes=holes,
                            direct=len(ql.faces().where(ql.from_op(cut.op_handler)).resolve(part)))
    return result


def measure_plate():
    result = {}
    for propagation in ("none", "continuation", "continuation_fragment"):
        with s.GraphSession("contact"):
            stock = s.make_box_rsolid(40, 20, 10, op_id="stock")
            top = ref.face(op=stock.op_handler, role="box.top")
            tagged = s.apply_tag_rselection(stock, top.query(), "seat", op_id="mark",
                                            propagation=s.TagPropagationPolicy(history=propagation))
            groove = s.make_box_rsolid(4, 30, 4, (0, 0, 8), op_id="groove")
            wing = s.make_box_rsolid(20, 20, 10, (25, 0, 0), op_id="wing")
            split = s.cut_rsolid(tagged, groove, op_id="split")
            union = s.union_rsolid(tagged, wing, op_id="extend")
            again = s.cut_rsolid(union, groove, op_id="split.again")
        for name, part in zip(("original", "split", "union", "again"), (tagged, split, union, again)):
            answer = top.resolve(part)
            plane = top.support_plane(part)
            try:
                contact = top.all(part, policy=s.ResolutionPolicy(split="all", merge="reject"))
                use = round(sum(f.get_area() for f in contact))
            except s.ElementRefError as error:
                use = error.rejection
            facts = dict(status=answer.status, areas=[round(f.get_area()) for f in answer.entities],
                         merged=answer.lineage.merged, contact=use, offset=round(plane.offset),
                         hops=[h["op_id"] for h in answer.lineage.hops])
            row = result.setdefault(name, {"facts": facts, "tags": {}})
            assert facts == row["facts"], "Changing tag propagation changed the topology answer"
            row["tags"][propagation] = len(ql.faces().where(ql.or_(ql.tag("seat"), ql.tag("seat.*"))).resolve(part))
    return result


if __name__ == "__main__":
    before, rest = PAGE.read_text(encoding="utf-8").split(DATA)
    _, after = rest.split("</script>", 1)
    data = json.dumps({"ports": measure_ports(), "plate": measure_plate()}, separators=(",", ":")).replace("<", "\\u003c")
    PAGE.write_text(before + DATA + "\n" + data + "\n</script>" + after, encoding="utf-8", newline="\n")
