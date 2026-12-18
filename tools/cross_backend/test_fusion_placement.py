"""Whole-part motion must not swallow dimension changes or anchor a fixed tool."""
import unittest

from simplecadapi_translators.fusion_translator.placement import datums


def ref(key):
    return {"expr_id":key}


class FusionPlacementTests(unittest.TestCase):
    def setUp(self):
        self.graph={"nodes":[
            dict(kind="var",expr_id="base",unit="mm"),
            dict(kind="var",expr_id="length",unit="mm"),
            dict(kind="expr",expr_id="end",op="add",args=["base","length"]),
            dict(kind="expr",expr_id="scaled",op="mul",args=["base","length"]),
        ]}
        self.box=dict(op="make_box_rsolid",param_exprs={"bottom_face_center":[None,ref("base"),None],
                                                       "height":ref("length")})
        self.sphere=dict(op="make_sphere_rsolid",param_exprs={"center":[None,ref("end"),None]})
        self.nodes=[self.box,self.sphere,dict(op="make_fillet_rsolid",param_exprs={})]

    def test_additive_placement(self):
        self.assertEqual(datums(self.nodes,self.graph),{"base":1})

    def test_fixed_tool(self):
        self.sphere["param_exprs"]={}
        self.assertFalse(datums(self.nodes,self.graph))

    def test_dimension_coupled(self):
        self.sphere["param_exprs"]["radius"]=ref("base")
        self.assertFalse(datums(self.nodes,self.graph))

    def test_scaled_motion(self):
        self.sphere["param_exprs"]["center"][1]=ref("scaled")
        self.assertFalse(datums(self.nodes,self.graph))

    def test_local_length_cancels_datum(self):
        self.graph["nodes"].append(dict(kind="expr",expr_id="span",op="sub",args=["end","base"]))
        self.sphere["param_exprs"]["radius"]=ref("span")
        self.assertEqual(datums(self.nodes,self.graph),{"base":1})
        self.graph["nodes"][-1]["op"]="add"
        self.assertFalse(datums(self.nodes,self.graph))

    def test_nonlinear_local_dimension_disqualifies_datum(self):
        self.sphere["param_exprs"]["radius"]=ref("scaled")
        self.assertFalse(datums(self.nodes,self.graph))

    def test_all_spline_poles_move(self):
        self.nodes.append(dict(op="make_spline_redge",params={"control_points":[[1,2,3],[4,5,6]]},
                               param_exprs={"control_points":[[None,ref("base"),None],[None,ref("end"),None]]}))
        self.assertEqual(datums(self.nodes,self.graph),{"base":1})
        self.nodes[-1]["param_exprs"]["control_points"][1]=None
        self.assertFalse(datums(self.nodes,self.graph))

    def test_fixed_mirror_plane(self):
        self.nodes.append(dict(op="make_mirror_rshape",params={"plane_normal":[1,0,0]}))
        self.assertEqual(datums(self.nodes,self.graph),{"base":1})
        self.nodes[-1]["params"]["plane_normal"]=[0,1,0]
        self.assertFalse(datums(self.nodes,self.graph))

    def test_unknown_operation(self):
        self.nodes.append(dict(op="make_unknown_rsolid"))
        self.assertFalse(datums(self.nodes,self.graph))


if __name__=="__main__":
    unittest.main()
