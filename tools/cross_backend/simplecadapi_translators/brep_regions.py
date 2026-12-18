"""Embed a hash-checked input region in the target program at compile time."""

import base64
import io
import zlib
from pathlib import Path
from tempfile import TemporaryDirectory

from simplecadapi._cpp.occt.BRepTools import BRepTools
from simplecadapi._internal.brep_region import read_artifact
from simplecadapi.kernel.ocp_export import export_step_shapes

REGION_KINDS = {"load_brep_region_rsolid": "solid", "load_brep_region_rshell": "shell"}


def package_root(data):
    return Path(data).parent if isinstance(data, (str, Path)) else Path.cwd()


def region_shape(node, root):
    shape, _, _ = read_artifact(
        node.params["path"],
        node.params["sha256"],
        expected_root_kind=REGION_KINDS[node.op],
        replay_root=root or Path.cwd(),
    )
    return shape


def brep_text(node, root):
    stream = io.BytesIO()
    BRepTools.Write_s(region_shape(node, root), stream)
    return stream.getvalue().decode("ascii")


def embedded_step(node, root):
    shape = region_shape(node, root)
    with TemporaryDirectory() as folder:
        path = Path(folder) / "region.step"
        export_step_shapes(shapes=[shape], filename=str(path))
        return base64.b64encode(zlib.compress(path.read_bytes())).decode("ascii")
