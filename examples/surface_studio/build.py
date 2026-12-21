"""Build the offline page from executable SDK examples. No browser-side geometry reconstruction."""

import base64
import json
import re
import runpy
import zlib
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import simplecadapi as s
from simplecadapi._cpp import _occt

import scenes

HERE = Path(__file__).resolve().parent
VENDOR = HERE.parent / "demo_kit" / "vendor"


class Geometry:
    """Keep faces separate so a normal discontinuity survives the display mesh."""

    def __init__(self):
        self.meshes = []
        self.ids = {}
        self.retained = []

    def store(self, shape):
        if id(shape) in self.ids:
            return self.ids[id(shape)]
        # A fitted trim can exceed its edge tolerance between the default sample points.
        if not _occt.BRepCheck_Analyzer(shape.wrapped, theIsExact=True).IsValid():
            raise ValueError(f"Invalid B-rep in step {len(self.meshes)}")
        length = max(1, np.linalg.norm(np.ptp(s._cpp.mesh(shape, .8, .3).vertices, axis=0)))
        mesh = s._cpp.mesh(shape, length * .000065, .055)
        points = np.asarray(mesh.vertices, dtype="<f4")
        normals = np.asarray(mesh.normals, dtype=float)
        indices = np.asarray(mesh.triangles, dtype="<u4")
        assert np.isfinite(points).all() and np.isfinite(normals).all()
        assert len(points) == len(normals) and len(indices) > 0
        assert indices.max() < len(points)
        packed = (points.tobytes() + np.rint(np.clip(normals, -1, 1)*32767).astype("<i2").tobytes()
                  + indices.tobytes())
        index = len(self.meshes)
        self.meshes.append([len(points), len(indices), base64.b64encode(zlib.compress(packed, 9)).decode()])
        self.retained.append(shape)
        self.ids[id(shape)] = index
        return index

    def step(self, item, source):
        objects = item.pop("objects")
        meshes = []
        for entry in objects:
            shape, style = entry if isinstance(entry, tuple) else (entry, "body")
            meshes.append([self.store(shape), style])
        lines = []
        for edge in item.pop("edges", []):
            if edge.get_length() <= 1e-9:  # pole of a spherical corner
                continue
            pts = s.sample_curve_rcurvature(edge, 81)["points"]
            lines.append(np.round(pts, 5).tolist())
        return dict(item, meshes=meshes, lines=lines, code=source.strip())


def generate():
    data = []
    for name in ("corner", "door", "fade", "tee", "repair", "window"):
        path = HERE / "models" / (name + ".py")
        scope = SimpleNamespace(**runpy.run_path(str(path)))
        code = path.read_text(encoding="utf-8")
        sources = re.split(r"^# %% \d+\n", code, flags=re.MULTILINE)[1:]
        geometry = Geometry()
        scene = getattr(scenes, name)(scope)
        scene["steps"] = [geometry.step(step, section)
                          for step, section in zip(scene["steps"], sources, strict=True)]
        scene.update(id=name, meshes=geometry.meshes, source=code)
        print(name, len(sources), "steps,", sum(m[1] for m in geometry.meshes), "triangles", flush=True)
        data.append(scene)
    return data


def build():
    data = json.dumps(generate(), ensure_ascii=False, separators=(",", ":"), allow_nan=False)
    text = (HERE / "page.html").read_text(encoding="utf-8")
    for token, path in (("CSS", HERE / "style.css"), ("THREE", VENDOR / "three.min.js"),
                        ("ORBIT", VENDOR / "OrbitControls.js"), ("VIEW", HERE / "view.js"),
                        ("APP", HERE / "app.js")):
        text = text.replace("<!--" + token + "-->", path.read_text(encoding="utf-8"))
    text = text.replace("<!--DATA-->", data.replace("</", "<\\/"))
    (HERE / "index.html").write_bytes(text.encode("utf-8"))
    print(f"index.html {len(text.encode('utf-8')) / 1048576:.2f} MiB")


if __name__ == "__main__":
    build()
