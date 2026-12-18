"""Exercise Fusion's unit conversion and dispatch without a running Fusion process."""
import itertools
import math
import sys
import unittest
from types import SimpleNamespace as NS
from unittest.mock import patch

from simplecadapi_translators import geometry_signature as gsm
from test_gsm import edge

sdk = NS(core=NS(), fusion=NS())
with patch.dict(sys.modules, {"adsk":sdk, "adsk.core":sdk.core, "adsk.fusion":sdk.fusion}):
    from simplecadapi_translators.fusion_translator import runtime


def point(x, y=0, z=0):
    return NS(x=x, y=y, z=z, asArray=lambda: [x, y, z])


def line(start, end, token):
    p, q = point(start/10), point(end/10)
    return NS(geometry=NS(objectType="adsk::core::Line3D"), length=abs(end-start)/10,
              entityToken=token, boundingBox=NS(minPoint=point(min(start,end)/10),
                                              maxPoint=point(max(start,end)/10)),
              startVertex=NS(geometry=p), endVertex=NS(geometry=q))


def body(*edges):
    return NS(edges=NS(count=len(edges),item=edges.__getitem__))


class FusionSelectionTests(unittest.TestCase):
    def setUp(self):
        self.runtime = runtime.FusionGraphRebuilder.__new__(runtime.FusionGraphRebuilder)
        self.runtime.selection_errors = []

    def test_dimension_label_selects_the_intended_sector(self):
        rays = point(21,12), point(25,12), point(24,12), point(27,9)
        x,y = runtime._angle_label(*rays,45)
        self.assertGreater(x,24)
        self.assertLess(y,12)
        x,y = runtime._angle_label(*rays,135)
        self.assertGreater(x,24)
        self.assertGreater(y,12)

    def test_tangency_uses_spline_derivative_instead_of_chord(self):
        ev = NS(getParameterExtents=lambda: (True, 0, 1),
                getPointAtParameter=lambda t: (True, point(t, t * t)),
                getTangent=lambda t: (True, point(1, 2 * t)))
        spline = NS(objectType="SketchFixedSpline", geometry=NS(evaluator=ev))
        segment = NS(objectType="SketchLine", startSketchPoint=point(-1), endSketchPoint=point(0))
        satisfied = self.runtime._constraint_already_satisfied
        self.assertTrue(satisfied("tangent", [spline, segment], {}))
        segment.startSketchPoint = point(-1, -1)
        self.assertFalse(satisfied("tangent", [spline, segment], {}))

    def test_planar_ruled_side_requires_a_unique_exact_match(self):
        source = dict(kind="face", geom_type="BSPLINE", area=2, center=[1, .5, 0],
                      bbox=dict(min=[0, 0, 0], max=[2, 1, 0]), normal=[0, 0, 1])
        plane = dict(source, geom_type="PLANE", normal=[0, 0, -1])
        resolve = self.runtime._select_ruled_face
        self.assertEqual(resolve([("a", plane)], source, "test"), ["a"])
        for invalid in (dict(plane, normal=[1, 0, 0]), dict(plane, area=2.01),
                        dict(plane, bbox=None), dict(plane, center=[1, .51, 0])):
            with self.assertRaises(gsm.GSMMatchError):
                resolve([("a", invalid)], source, "test")
        with self.assertRaises(gsm.GSMMatchError):
            resolve([("a", plane), ("b", source)], source, "test")
        with self.assertRaises(gsm.GSMMatchError):
            self.runtime._resolve_signature_matches([("a", plane)], source, "face", "test")

    def test_only_exact_unique_conic_aliases(self):
        source = dict(edge(0, 2), geom_type="BSPLINE", length=3.5)
        ellipse = dict(source, start=source["end"], end=source["start"], geom_type="ELLIPSE")
        resolve = self.runtime._resolve_signature_matches
        self.assertEqual(resolve([("a", ellipse)], source, "edge", "test"), ["a"])
        with self.assertRaises(gsm.GSMMatchError):
            resolve([("a", ellipse), ("b", ellipse)], source, "edge", "test")
        with self.assertRaises(gsm.GSMMatchError):
            resolve([("a", dict(ellipse, length=3.6))], source, "edge", "test")
        self.assertEqual(ellipse["geom_type"], "ELLIPSE")

    def test_conic_intersections_keep_exact_match_gate(self):
        resolve = self.runtime._resolve_signature_matches
        for original, target, size in (("BSPLINE", "CIRCLE", 3.25), ("ELLIPSE", "LINE", 2.0)):
            source = dict(edge(0, 2), geom_type=original, length=size)
            other = dict(source, geom_type=target)
            self.assertEqual(resolve([("edge", other)], source, "edge", "test"), ["edge"])
            with self.assertRaises(gsm.GSMMatchError):
                resolve([("edge", dict(other, center=[1, 0, .2]))], source, "edge", "test")
            self.assertEqual(other["geom_type"], target)

    def test_merged_conic_segments(self):
        whole = NS(entityToken="one")
        parts = [dict(edge(i, i+1), geom_type="HYPERBOLA", length=1.1) for i in (0, 1)]
        target = dict(edge(0, 2), geom_type="BSPLINE", length=2.2)
        self.runtime._fusion_signature = lambda entity, kind: target
        self.assertEqual(self.runtime._resolve_edges(body(whole), parts, {}), [whole])
        self.assertEqual(parts[0]["geom_type"], "HYPERBOLA")
        target["length"] = 2.4
        with self.assertRaises(gsm.GSMMatchError):
            self.runtime._resolve_edges(body(whole), parts, {})

    def test_straight_fragment_of_spline(self):
        first = dict(edge(0,1), geom_type="BSPLINE")
        second = dict(edge(1,2), geom_type="BSPLINE", length=1.25)
        whole = dict(edge(0,2), geom_type="BSPLINE", length=2.25, center=[2.375/2.25,0,0])
        candidates = [("a",first),("b",second)]
        self.assertIsNone(gsm._gsm_split(candidates,whole))
        self.assertEqual(self.runtime._resolve_signature_matches(candidates,whole,"edge","test"),["a","b"])
        second["length"] += .05
        self.assertIsNone(gsm._gsm_split(candidates,whole,preserve_spline_type=True))

    def test_shared_settings_and_methods(self):
        for name in ("GSM_DEFAULTS","_gsm_select","_gsm_score","_gsm_split","_gsm_merge"):
            self.assertIs(getattr(runtime,name),getattr(gsm,name))

    def test_arc_recognition(self):
        points = [[math.cos(i/10), 5., math.sin(i/10)] for i in range(20)]
        self.assertTrue(runtime._circular_strokes(points, 1e-7))
        self.assertFalse(runtime._circular_strokes([[2*x,y,z] for x,y,z in points], 1e-7))
        self.assertFalse(runtime._circular_strokes([[x,y+i*.01,z] for i,(x,y,z) in enumerate(points)], 1e-7))
        self.assertFalse(runtime._circular_strokes([[i,0.,0.] for i in range(20)], 1e-7))

    def test_repeated_boolean_operand(self):
        part = NS(isValid=True)
        self.runtime.values = {"part":{"body":part}}
        self.runtime.bodies = {}
        self.runtime.remaining = {"part":0}
        ref = dict(kind="SOLID", node_id="part", output_slot=0)
        node = dict(node_id="output",inputs=["part"],params={"input_refs":[ref,dict(ref)]})
        single = dict(node, op="make_union_rsolid", params={"input_refs":[ref]})
        self.assertIs(self.runtime._emit_combine(single,[])["body"],part)
        for op in ("make_union_rsolid","make_intersect_rsolid"):
            self.assertIs(self.runtime._emit_combine(dict(node,op=op),[])["body"],part)
        with self.assertRaises(RuntimeError):
            self.runtime._emit_combine(dict(node,op="make_cut_rsolid"),[])

    def test_full_circle_start_is_arbitrary(self):
        source = dict(kind="edge",geom_type="CIRCLE",length=2*math.pi,
                      center=[0.,0.,0.],start=[1.,0.,0.],end=[1.,0.,0.])
        other = dict(source, start=[-1.,0.,0.], end=[-1.,0.,0.])
        select = self.runtime._resolve_signature_matches
        self.assertEqual(select([("full",other)], source, "edge", "test"), ["full"])
        arc = dict(other,end=[0.,1.,0.],length=math.pi/2)
        with self.assertRaises(gsm.GSMMatchError):
            select([("arc",arc)], source, "edge", "test")
        with self.assertRaises(gsm.GSMMatchError):
            select([("a",other),("b",source)], source, "edge", "test")

    def test_centimetres_and_reversed_edges(self):
        match, other = line(10,0,"right"), line(11,0,"other")
        for edges in ((match,other),(other,match)):
            result=self.runtime._resolve_edges(body(*edges),[edge(0,10)],{})
            self.assertEqual(result,[match])
        self.assertEqual(gsm._gsm_score(self.runtime._fusion_signature(match,"edge"),edge(0,10)),0)

    def test_planar_faces(self):
        f=NS(centroid=point(1,.5), pointOnFace=point(1,.5),area=2,
             evaluator=NS(getNormalAtPoint=lambda pt: (True,point(0,0,-1))),
             boundingBox=NS(minPoint=point(0),maxPoint=point(2,1)), geometry=NS(objectType="adsk::core::Plane"))
        expected=dict(kind="face",area=200,center=[10,5,0],normal=[0,0,1],geom_type="PLANE")
        actual=self.runtime._fusion_signature(f,"face")
        self.assertEqual(actual["area"],200)
        self.assertEqual(actual["center"],[10,5,0])
        self.assertEqual(gsm._gsm_score(actual,expected),0)
        with self.assertRaises(gsm.GSMMatchError):
            self.runtime._select_geometry([f,f],expected,"face","test")

    def test_group_matching_is_order_independent(self):
        pieces=[line(0,4,"a"),line(8,4,"b"),line(8,10,"c")]
        for order in itertools.permutations(pieces):
            result=self.runtime._resolve_edges(body(*order),[edge(0,10)],{})
            self.assertEqual({e.entityToken for e in result},{"a","b","c"})
        large=line(0,10,"combined")
        self.assertEqual(self.runtime._resolve_edges(body(large),[edge(0,4),edge(4,10)],{}),[large])

    def test_reject_empty_ambiguous_and_disconnected(self):
        for candidate in (body(),body(line(0,10,"a"),line(0,10,"b")),body(line(0,3,"a"),line(4,10,"b"))):
            with self.assertRaises(gsm.GSMMatchError):
                self.runtime._resolve_edges(candidate,[edge(0,10)],{})


if __name__=="__main__":
    unittest.main()
