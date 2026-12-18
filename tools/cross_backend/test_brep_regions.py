"""Roundtrip the two region encodings without launching either CAD platform."""

import base64
import hashlib
import io
import unittest
import zlib
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace

import simplecadapi as scad
from simplecadapi._cpp.occt.BRep import BRep_Builder
from simplecadapi._cpp.occt.BRepTools import BRepTools
from simplecadapi._cpp.occt.TopoDS import TopoDS_Shape
from simplecadapi._internal.brep_region import BRepRegionError
from simplecadapi.inspect import brep
from simplecadapi.inspect.brep.io import load_step_rshape, measure_shape_mass_rtuple
from simplecadapi.kernel.ocp_export import export_step_shapes

from simplecadapi_translators.brep_regions import (
    brep_text,
    embedded_step,
    package_root,
    region_shape,
)


class RegionTransferTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        folder = TemporaryDirectory()
        cls.addClassCleanup(folder.cleanup)
        cls.root = Path(folder.name)
        cls.nodes = {}
        block = scad.make_box_rsolid(width=32, height=24, depth=12)
        source = cls.root / "source.step"
        export_step_shapes(shapes=[block.wrapped], filename=str(source))
        model = brep.load_step_rbrepmodel(path=source)
        top = max(
            (f"face:{i}" for i in range(len(model.faces))),
            key=lambda key: model.describe_entity(key)["geometry"]["centroid"][2],
        )
        for kind, ids in (("shell", [top]), ("solid", None)):
            path = cls.root / (kind + ".scadbrep")
            brep.copy_step_region_rpath(path=source, output_path=path, face_ids=ids)
            digest = "sha256:" + hashlib.sha256(path.read_bytes()).hexdigest()
            cls.nodes[kind] = SimpleNamespace(
                op="load_brep_region_r" + kind,
                params={"path": path.name, "sha256": digest},
            )

    def test_region_roundtrips(self):
        root = package_root(self.root / "model.scadpkg")
        for kind, measure, expected, z in (
            ("solid", "volume", 32 * 24 * 12, 6),
            ("shell", "area", 32 * 24, 12),
        ):
            with self.subTest(kind=kind):
                node = self.nodes[kind]
                occt_shape = TopoDS_Shape()
                stream = io.BytesIO(brep_text(node, root).encode("ascii"))
                BRepTools.Read_s(occt_shape, stream, BRep_Builder())
                step = root / "embedded.step"
                step.write_bytes(
                    zlib.decompress(base64.b64decode(embedded_step(node, root)))
                )
                for shape in (occt_shape, load_step_rshape(step)):
                    mass, center = measure_shape_mass_rtuple(shape, measure)
                    self.assertAlmostEqual(mass, expected)
                    self.assertAlmostEqual(center[2], z)

    def test_incorrect_digest(self):
        node = self.nodes["solid"]
        other = SimpleNamespace(
            op=node.op, params=dict(node.params, sha256="sha256:" + "0" * 64)
        )
        with self.assertRaisesRegex(BRepRegionError, "SHA-256"):
            region_shape(other, self.root)

    def test_region_kind_mismatch(self):
        wrong = SimpleNamespace(
            op=self.nodes["solid"].op, params=self.nodes["shell"].params
        )
        with self.assertRaises(BRepRegionError):
            region_shape(wrong, self.root)

    def test_missing_file(self):
        with self.assertRaises(BRepRegionError):
            region_shape(self.nodes["solid"], self.root / "missing")


if __name__ == "__main__":
    unittest.main()
