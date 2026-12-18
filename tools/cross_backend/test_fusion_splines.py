"""Control-point dimensions and knot insertion outside the Fusion process."""
import hashlib
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from types import ModuleType

from simplecadapi_translators.fusion_translator.source_frames import bind_rotations

with patch.dict(sys.modules,{key:ModuleType(key) for key in ("adsk","adsk.core","adsk.fusion")}):
    from simplecadapi_translators.fusion_translator import curves
    from simplecadapi_translators.fusion_translator.curves import end_spans, bezier_spans


class SplineTests(unittest.TestCase):
    def test_small_end_spans_keep_their_nurbs(self):
        self.assertFalse(curves.stable_end_spans([0]*6 + [.001, .1, .2] + [.3]*6))
        self.assertFalse(curves.stable_end_spans([0]*6 + [.1, .2] + [.201]*6))
        self.assertTrue(curves.stable_end_spans([0]*6 + [.1, .2] + [.3]*6))

    def test_sweep_segments_keep_knots_and_shared_pole(self):
        knots = [0]*4 + [1]*2 + [2]*3 + [3]*4
        spans = list(curves.sweep_segments(list(range(9)), 3, knots, list(range(1, 10))))
        self.assertEqual(spans, [
            ([0,1,2,3,4,5], [0]*4 + [1]*2 + [2]*4, [1,2,3,4,5,6]),
            ([5,6,7,8], [2]*4 + [3]*4, [6,7,8,9]),
        ])

    def test_clamp_period(self):
        from types import SimpleNamespace as NS
        def point(*xyz):
            return NS(asArray=lambda: xyz)
        with patch.object(curves.adsk, "core", NS(Point3D=NS(create=point)), create=True):
            controls = [point(i, i*i, 0.) for i in range(5)]
            result, knots, weights = curves.closed_period(controls, 3, list(range(6)), [])
            self.assertEqual(weights, [])
            self.assertEqual(knots, [0]*4 + [1, 2, 3, 4] + [5]*4)
            for a,b in zip(result[0].asArray(), result[-1].asArray()):
                self.assertAlmostEqual(a, b)
            self.assertAlmostEqual(result[0].asArray()[1], 8/6)
            self.assertEqual(len(result) + 4, len(knots))

    def test_split_clamped_spline(self):
        for degree in (3,5):
            for interior in ([], [.5], [.3,.5,.5,.9]):
                knots=[0]*(degree+1)+interior+[1]*(degree+1)
                points=[[i,i*i] for i in range(len(knots)-degree-1)]
                spans=end_spans(points,knots,degree)
                reconstructed=[]
                for part,local in spans:
                    self.assertEqual(len(local),len(part)+degree+1)
                    self.assertEqual(local.count(local[0]),degree+1)
                    self.assertEqual(local.count(local[-1]),degree+1)
                    if reconstructed:
                        self.assertEqual(part[0],reconstructed[-1][-1])
                    reconstructed.extend(bezier_spans(part,local,degree))
                reference=bezier_spans(points,knots,degree)
                self.assertEqual(len(reconstructed),len(reference))
                for left,right in zip(reconstructed,reference):
                    for a,b in zip(left,right):
                        for x,y in zip(a,b):
                            self.assertAlmostEqual(x,y,places=10)

    def _graph(self, *, change_file=False, middle=3):
        raw=b"""def params():
    H = cad.var("height", 6, unit="mm")
def make(H):
    uv = [(0,0),(1,.5),(3,1)]
    poles = [(u,v*H) for u,v in uv]
    s = cad.add_bspline_rsketch(control_points=poles)
"""
        with tempfile.TemporaryDirectory() as temp:
            file=Path(temp)/"part.py"
            file.write_bytes(raw + (b"\n" if change_file else b""))
            params=dict(start="p",end="q",degree=2,control_points=[[0,0],[1,middle],[3,6]])
            node=dict(op="add_bspline_rsketch",params=params,source=dict(line=6))
            var=dict(kind="var",expr_id="h",default=6,unit="mm",name="height")
            bind_rotations(dict(source=str(file),source_sha256=hashlib.sha256(raw).hexdigest(),
                                expression_graph=dict(nodes=[var]),graph=dict(nodes=[node])))
            return node.get("pole_formulas")

    def test_affine_control_coordinates(self):
        self.assertEqual(self._graph()[1],[{},{"h":.5}])

    def test_file_mismatch(self):
        self.assertIsNone(self._graph(change_file=True))

    def test_coordinate_mismatch(self):
        self.assertIsNone(self._graph(middle=4))


if __name__=="__main__":
    unittest.main()
