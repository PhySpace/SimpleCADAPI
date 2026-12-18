import unittest
from simplecadapi_translators.fusion_translator.patterns import circular_copies


def pattern():
    nodes = [dict(node_id="copy", op="make_translate_rshape", inputs=["seed"], params=dict(vector=[0,0,0]))]
    nodes.extend(dict(node_id=str(i), op="make_rotate_rshape", inputs=["seed"],
                      params=dict(angle=90*i, axis=[0,0,1], origin=[0,0,10])) for i in (1,2,3))
    nodes.append(dict(node_id="all", op="make_cut_rsolid", inputs=["base","copy","1","2","3"], params={}))
    return nodes


class CircularCopies(unittest.TestCase):
    def test_fixed_identity_and_constant_angles(self):
        self.assertEqual(set(circular_copies(pattern(), [])), {"1","2","3"})
        nodes = pattern()
        nodes[0]["param_exprs"] = dict(vector=[{"expr_id":"x"}, None, None])
        self.assertFalse(circular_copies(nodes, []))

    def test_independent_angles_are_not_tied(self):
        nodes = pattern()
        nodes[1]["param_exprs"] = dict(angle={"expr_id":"a"})
        self.assertFalse(circular_copies(nodes, []))

    def test_no_shared_or_individually_referenced_copies(self):
        nodes = pattern()
        self.assertFalse(circular_copies(nodes, ["2"]))
        nodes.append(dict(node_id="tag", op="tag", inputs=["1"]))
        self.assertFalse(circular_copies(nodes, []))
