"""Check SDK coverage, adapter dispatch and intentionally asymmetric mappings."""

import unittest
from types import SimpleNamespace
from unittest.mock import Mock

from simplecadapi.recording.serializer import CANONICAL_OP_SET

from simplecadapi_translators import operation_registry as registry
from simplecadapi_translators.freecad_translator.capabilities import (
    OP_SUPPORT as freecad,
)
from simplecadapi_translators.freecad_translator.emitters import registry as fc_emitters
from simplecadapi_translators.freecad_translator.translator import _FreeCADCompiler
from simplecadapi_translators.solidworks_translator.capabilities import (
    OP_SUPPORT as solidworks,
)
from simplecadapi_translators.solidworks_translator.emitters import (
    registry as sw_emitters,
)
from simplecadapi_translators.solidworks_translator.surface_geometry import (
    EVALUATED_CURVE_OPS,
    EVALUATED_FACE_OPS,
)
from simplecadapi_translators.solidworks_translator.translator import (
    _SolidWorksCompiler,
)
from simplecadapi_translators.types import SupportLevel


class OperationRegistryTests(unittest.TestCase):
    def test_every_sdk_operation_has_a_decision(self):
        self.assertSetEqual(set(registry.ROUTES), set(CANONICAL_OP_SET))

    def test_all_registered_methods_exist_and_dispatch(self):
        for compiler, module, routes, support in (
            (_FreeCADCompiler, fc_emitters, registry.FREECAD, freecad),
            (_SolidWorksCompiler, sw_emitters, registry.SOLIDWORKS, solidworks),
        ):
            self.assertEqual(set(support), set(routes))
            for op, route in routes.items():
                with self.subTest(op=op, compiler=compiler.__name__):
                    self.assertEqual(support[op], route.capability)
                    self.assertEqual(module.EMITTER_METHOD_BY_OP.get(op), route.method)
                    node = SimpleNamespace(op=op)
                    if route.method is None:
                        self.assertIsNone(module.emit_native_node(None, node))
                        continue
                    self.assertTrue(callable(getattr(compiler, route.method)))
                    method = Mock(return_value=["emitted"])
                    stub = SimpleNamespace(**{route.method: method})
                    self.assertEqual(module.emit_native_node(stub, node), ["emitted"])
                    method.assert_called_once_with(node)

    def test_freecad_keywords_and_optional_solidworks_method(self):
        compiler = Mock()
        node = SimpleNamespace(op="make_fillet_rsolid")
        fc_emitters.emit_native_node(compiler, node, var_name="round")
        compiler._emit_booleans.assert_called_once_with(node, var_name="round")
        self.assertIsNone(sw_emitters.emit_native_node(SimpleNamespace(), node))

    def test_sketch_edits_and_assembly_exceptions(self):
        for table in (freecad, solidworks):
            self.assertEqual(table["trim_rsketch"].level, SupportLevel.METADATA_ONLY)
        for kind in ("gear", "belt", "rack_pinion"):
            op = f"make_{kind}_constraint_rassembly"
            self.assertEqual(solidworks[op].level, SupportLevel.UNSUPPORTED)
            self.assertEqual(sw_emitters.EMITTER_METHOD_BY_OP[op], "_emit_products")
            self.assertEqual(freecad[op].level, SupportLevel.NATIVE)

    def test_solidworks_pre_evaluation(self):
        self.assertIn("move_curve_poles_redge", EVALUATED_CURVE_OPS)
        self.assertIn("trim_surface_rface", EVALUATED_FACE_OPS)
        self.assertNotIn("make_box_rsolid", EVALUATED_FACE_OPS)
        for op in EVALUATED_CURVE_OPS:
            self.assertEqual(registry.SOLIDWORKS[op].method, "_emit_geometry")
        for op in EVALUATED_FACE_OPS:
            self.assertEqual(registry.SOLIDWORKS[op].method, "_emit_features")


if __name__ == "__main__":
    unittest.main()
