"""Keep persisted source-dimension equations bound when SolidWorks renames a sketch."""
import unittest

from simplecadapi_translators.solidworks_translator.runtime.metadata import DocumentMetadataMixin


class SourceEquationRenameTests(unittest.TestCase):
    def test_renamed_sketch_updates_equation_bindings_and_forms(self):
        equation = {
            "name": "hole_r",
            "dimensions": ["Constraint13@SimpleCADSketch_old_node"],
            "length_form_by_dimension": {
                "Constraint13@SimpleCADSketch_old_node": [1.0, 0.0],
                "D1@unrelated_extrude": [2.0, 1.0],
            },
        }
        mixin = DocumentMetadataMixin()
        mixin.source_equations = {"hole_r": equation}
        mixin._sync_equation_dimensions({
            "SimpleCADSketch_old_node": "eye_tab_body",
            "unrelated_extrude": "unchanged_extrude",
        })
        self.assertEqual(equation["dimensions"], ["Constraint13@eye_tab_body"])
        self.assertEqual(equation["length_form_by_dimension"], {
            "Constraint13@eye_tab_body": [1.0, 0.0],
            "D1@unchanged_extrude": [2.0, 1.0],
        })

    def test_equal_names_do_not_change_the_binding(self):
        equation = {
            "name": "hole_r",
            "dimensions": ["Constraint13@eye_tab_body"],
            "length_form_by_dimension": {"Constraint13@eye_tab_body": [1.0, 0.0]},
        }
        mixin = DocumentMetadataMixin()
        mixin.source_equations = {"hole_r": equation}
        mixin._sync_equation_dimensions({})
        self.assertEqual(equation["dimensions"], ["Constraint13@eye_tab_body"])


if __name__ == "__main__":
    unittest.main()
