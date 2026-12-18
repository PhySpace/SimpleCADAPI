import unittest
from simplecadapi_translators.fusion_translator.scheduling import contiguous_sketches, schedule_face_extrusions


def profiles():
    return [
        dict(node_id="a", op="make_sketch_rsketch", params=dict(sketch_id="a")),
        dict(node_id="b", op="make_sketch_rsketch", params=dict(sketch_id="b")),
        dict(node_id="c", op="make_cylinder_rsolid"),
        dict(node_id="p", op="add_point_rsketch", params=dict(sketch_id="a"), inputs=["a"]),
        dict(node_id="f", op="make_face_from_sketch_rface", params=dict(sketch=dict(sketch_id="a")), inputs=["p"]),
        dict(node_id="w", op="make_wire_from_sketch_rwire", params=dict(sketch=dict(sketch_id="b")), inputs=["b"]),
    ]


class TestScheduling(unittest.TestCase):
    def test_detached_extrusions_wait_for_their_target(self):
        data = [dict(node_id=k, op="make_extrude_rsolid", inputs=[]) for k in ("a", "b")]
        data.append(dict(node_id="coil", op="make_sweep_rsolid"))
        for target, tool in (("coil", "a"), ("first", "b")):
            refs = [dict(node_id=target), dict(node_id=tool, selector_hint={"kind":"solid"})]
            data.append(dict(node_id="first" if tool == "a" else "last", op="make_union_rsolid",
                             params=dict(input_refs=refs), inputs=[target, tool]))
        ordered, tools = schedule_face_extrusions(data)
        self.assertEqual([n["node_id"] for n in ordered], ["coil", "a", "first", "b", "last"])
        self.assertEqual(tools["a"][0], "coil")
        self.assertEqual(tools["b"][0], "first")

    def test_profiles_are_contiguous(self):
        self.assertEqual([n["node_id"] for n in contiguous_sketches(profiles())], list("capfbw"))

    def test_preexisting_dependencies_are_kept(self):
        nodes = profiles()
        nodes.insert(4,dict(node_id="early", op="tag", inputs=["a"]))
        order = [n["node_id"] for n in contiguous_sketches(nodes)]
        self.assertLess(order.index("a"),order.index("early"))
