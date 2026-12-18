"""Regression tests for the published GSM stages and shared CAD runtime."""

import math
import unittest

from simplecadapi_translators.freecad_translator.runtime import assemble_runtime_source as freecad
from simplecadapi_translators.solidworks_translator.runtime import assemble_runtime_source as solidworks
from simplecadapi_translators.geometry_signature import (
    GSMMatchError, GSMParameters, _gsm_merge, _gsm_score, _gsm_select, _gsm_split,
)


def edge(start, end, geom='LINE'):
    return {'kind': 'edge', 'geom_type': geom, 'bbox': {'min': (start, 0, 0), 'max': (end, 0, 0)},
            'start': (start, 0, 0), 'end': (end, 0, 0), 'center': ((start + end) / 2, 0, 0),
            'length': end - start}


class GeometrySignatureTests(unittest.TestCase):
    def test_distance_formula_and_type_filter(self):
        source = edge(0, 10)
        candidate = edge(1, 13)
        candidate['start'], candidate['end'] = candidate['end'], candidate['start']
        self.assertAlmostEqual(_gsm_score(candidate, source), 4 + 2 + 2 + 4 / 12)
        self.assertTrue(math.isinf(_gsm_score(edge(0, 10, 'CIRCLE'), source)))
        self.assertTrue(math.isinf(_gsm_score(dict(candidate, kind='face'), source)))

    def test_normal_is_unoriented_and_only_applies_to_planes(self):
        first = {'kind': 'face', 'geom_type': 'PLANE', 'area': 7, 'normal': (0, 0, 1)}
        second = dict(first, normal=(0, 0, -2))
        self.assertEqual(_gsm_score(second, first), 0)
        self.assertAlmostEqual(_gsm_score(dict(second, normal=(1, 0, 0)), first), math.sqrt(2))
        self.assertEqual(_gsm_score(dict(second, geom_type='CYLINDER', normal=(1, 0, 0)),
                                    dict(first, geom_type='CYLINDER')), 0)

    def test_unique_exact_approximate_and_ambiguous(self):
        source = edge(0, 10)
        self.assertEqual(_gsm_select([('other', edge(0.005, 10.005)), ('exact', source)], source), 'exact')
        self.assertEqual(_gsm_select([('near', edge(0.10, 10.10)), ('far', edge(1, 11))], source), 'near')
        with self.assertRaises(GSMMatchError):
            _gsm_select([('one', source), ('two', source)], source)
        with self.assertRaises(GSMMatchError):
            _gsm_select([('one', edge(0.1, 10.1)), ('two', edge(0.11, 10.11))], source)
        with self.assertRaises(GSMMatchError):
            _gsm_select([('far', edge(1, 11))], source, parameters=GSMParameters(approximate=0.5))

    def test_split_and_merge_use_unique_connected_groups(self):
        source = edge(0, 10)
        fragments = [('c', edge(8, 10)), ('a', edge(0, 4)), ('b', edge(4, 8))]
        self.assertEqual(set(_gsm_split(fragments, source)), {'a', 'b', 'c'})
        self.assertIsNone(_gsm_split([('a', edge(0, 4)), ('b', edge(5, 10))], source))
        with self.assertRaises(GSMMatchError):
            _gsm_split(fragments + [('different-a', edge(0, 4))], source)
        sources = [entry[1] for entry in fragments]
        self.assertEqual(_gsm_merge([('whole', source)], sources, {0, 1, 2}), [((0, 1, 2), 0)])
        self.assertEqual(_gsm_merge([('whole', source)], sources, {0, 1, 2}, reserved={0}), [])
        with self.assertRaises(GSMMatchError):
            _gsm_merge([('first', source), ('second', source)], sources, {0, 1, 2})

    def test_runtime_embeds_same_matcher(self):
        from pathlib import Path
        from simplecadapi_translators import geometry_signature

        source = Path(geometry_signature.__file__).read_text(encoding='utf-8')
        self.assertIn(source, freecad())
        self.assertIn(source, solidworks())


if __name__ == '__main__':
    unittest.main()
