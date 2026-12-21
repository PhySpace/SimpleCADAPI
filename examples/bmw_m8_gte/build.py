"""Build and check the CAD model, colored STEP and offline inspection page."""
import argparse
import base64
from collections import defaultdict
import json
from pathlib import Path
import zlib

import numpy as np
import simplecadapi as s
from simplecadapi._cpp import _occt as occ

import details
import glasshouse
from exchange import EXCHANGE_MM, check_step, save_native
import nose
import tail
import wheels
from body import Body
from surface import HEIGHT, LENGTH, WIDTH, WHEELBASE, Model


HERE = Path(__file__).resolve().parent
OUT = HERE/"out"
VENDOR = HERE.parent/"demo_kit"/"vendor"
COLORS = dict(pearl="edeff3", glass="1b2634", smoke="17202b", roof="272933", trim="10151c",
              intake="090c10", lamp="1e242b", led="fff77b", amber="c6ab34", chromium="a3a6a8",
              bronze="957052", bright="dab28b", alloy="686a6c", chrome="c6cdd2", blue="2585df",
              gunmetal="393a40", carbon="25272e", crimson="9d141d", wine="520919", red="ff1628",
              rubber="1c1d20", tireEdge="313237", graphite="2b2d33")


def bounds(shapes):
    data = np.array([shape._bounds() for shape in shapes])
    return np.stack([data[:, :3].min(0), data[:, 3:].max(0)])


def measure(model, coach, tyres):
    report = model.checks
    whole = [shape for name, group in model.layers.items() if name != "Wing" for shape in group]
    extents = bounds(whole)
    centres = [bounds([t]).mean(axis=0)[0] for t in tyres]
    report.update(length=float(np.diff(extents[:, 0])[0]), width=float(np.ptp(bounds([coach])[:, 1])),
                  mirrors=float(np.ptp(extents[:, 1])), height=float(extents[1, 2]),
                  wheelbase=float(centres[2]-centres[0]), volume_mm3=coach.get_volume())
    for key, goal in zip(("length", "width", "mirrors", "height", "wheelbase"),
                         (LENGTH, WIDTH, 2224, HEIGHT, WHEELBASE)):
        if abs(report[key]-goal) > .25:
            raise ValueError((key, report[key], goal))
    report["clearance"] = []
    for tyre in tyres:
        measure = occ.BRepExtrema_DistShapeShape(coach.wrapped, tyre.wrapped)
        if not measure.IsDone() or measure.InnerSolution() or measure.Value() < 20:
            raise ValueError("Tire interferes with coachwork")
        report["clearance"].append(measure.Value())
    if report["volume_mm3"] <= 0:
        raise ValueError("Non-positive volume")
    for location, join in model.joins.items():
        if (join["max_gap"] > 1e-5 or join["max_angle_deg"] > .002 or
                join["max_curvature_jump"] > 1.e-6):
            raise ValueError((location, join))


def assemble():
    model = Model()
    body = Body()
    coach = body.build(model)
    coach = nose.build(model, body, coach)
    coach = details.hood(model, body, coach)
    model.add("Coachwork", "pearl", coach)
    glasshouse.build(model)
    details.build(model, body)
    tail.build(model)
    tyres = wheels.build(model)
    measure(model, coach, tyres)
    for item in model.items:
        for shape in item.shapes:
            if not occ.BRepCheck_Analyzer(shape.wrapped, theIsExact=True).IsValid():
                raise ValueError(f"Invalid shape in {item.group}/{item.material}")
    model.checks["objects"] = sum(len(g) for g in model.layers.values())
    print("  checks", model.checks, flush=True)
    return model


def count(shape, kind):
    it = occ.TopExp_Explorer(shape, kind)
    total = 0
    while it.More():
        total += 1
        it.Next()
    return total


def batches(model):
    grouped = defaultdict(list)
    for item in model.items:
        grouped[item.group, item.material].extend(item.shapes)
    return grouped


def step(model, path):
    """The SDK's bundled OCCT bindings supply the colored, mixed face/solid exchange boundary."""
    string = occ.TCollection_ExtendedString
    doc = occ.XCAFApp_Application.GetApplication_s().NewDocument(string("MDTV-XCAF"))
    tree = occ.XCAFDoc_DocumentTool.ShapeTool_s(doc.Main())
    palette = occ.XCAFDoc_DocumentTool.ColorTool_s(doc.Main())
    builder = occ.TopoDS_Builder()
    native = occ.TopoDS_Compound()
    builder.MakeCompound(native)
    expected = [0, 0]
    kinds = (occ.TopAbs_FACE, occ.TopAbs_SOLID)
    for (group, style), shapes in batches(model).items():
        compound = occ.TopoDS_Compound()
        builder.MakeCompound(compound)
        for f in shapes:
            builder.Add(compound, f.wrapped)
        for i, k in enumerate(kinds):
            expected[i] += count(compound, k)
        builder.Add(native, compound)
        label = tree.AddShape(compound, False)
        occ.TDataStd_Name.Set_s(label, string(group+" / "+style))
        rgb = bytes.fromhex(COLORS[style])
        color = occ.Quantity_Color(*(v/255 for v in rgb), occ.Quantity_TOC_sRGB)
        palette.SetColor(label, color, occ.XCAFDoc_ColorSurf)
    save_native(native, path.with_suffix(".brep"))
    writer = occ.STEPCAFControl_Writer()
    writer.SetNameMode(True)
    writer.SetColorMode(True)
    cfg = occ.Interface_Static
    old_mode, old_value = cfg.IVal_s("write.precision.mode"), cfg.RVal_s("write.precision.val")
    try:
        cfg.SetIVal_s("write.precision.mode", 2)
        cfg.SetRVal_s("write.precision.val", EXCHANGE_MM)
        if not writer.Transfer(doc) or writer.Write(str(path)) != occ.IFSelect_RetDone:
            raise RuntimeError("STEP transfer failed")
    finally:
        cfg.SetIVal_s("write.precision.mode", old_mode)
        cfg.SetRVal_s("write.precision.val", old_value)
    reader = occ.STEPControl_Reader()
    if reader.ReadFile(str(path)) != occ.IFSelect_RetDone or not reader.TransferRoots():
        raise RuntimeError("Cannot reopen STEP")
    loaded = reader.OneShape()
    actual = [count(loaded, k) for k in kinds]
    if actual != expected:
        raise ValueError(f"STEP topology counts changed from {expected} to {actual}")
    model.checks["step"] = check_step(loaded)
    model.checks.update(faces=actual[0], solids=actual[1])
    print(f"  STEP readback: {actual[0]} faces, {actual[1]} solids", flush=True)


def tessellate(model):
    chunks = []
    total = 0
    for (group, label), shapes in batches(model).items():
        points, normals, triangles = [], [], []
        offset = 0
        for shape in shapes:
            mesh = s._cpp.mesh(shape, .26, .115)
            p = np.asarray(mesh.vertices, dtype="<f4")
            n = np.asarray(mesh.normals)
            idx = np.asarray(mesh.triangles, dtype="<u4")
            if not len(idx) or not np.isfinite(p).all() or not np.isfinite(n).all() or idx.max() >= len(p):
                raise ValueError(f"Invalid mesh in {group}")
            points.append(p)
            normals.append(np.rint(np.clip(n, -1, 1)*32767).astype("<i2"))
            triangles.append(idx+offset)
            offset += len(p)
            total += len(idx)
        data = b"".join(np.concatenate(x).tobytes() for x in (points, normals, triangles))
        chunks.append([group, label, offset, base64.b64encode(zlib.compress(data, 8)).decode("ascii")])
    print("  triangles", total)
    return dict(meshes=chunks, colors=COLORS, checks=model.checks, joins=model.joins)


def page():
    html = (HERE/"page.html").read_text(encoding="utf-8")
    files = {}
    if "step" in json.loads((OUT/"measurements.json").read_text(encoding="utf-8"))["dimensions"]:
        for name in ("M8_GTE.step", "M8_GTE.brep", "measurements.json"):
            files[name] = base64.b64encode(zlib.compress((OUT/name).read_bytes(), 9)).decode("ascii")
    html = html.replace("/*FILES*/", json.dumps(files))
    for key, file in [("THREE", VENDOR/"three.min.js"), ("ORBIT", VENDOR/"OrbitControls.js"),
                      ("SCENE", OUT/"scene.json"), ("APP", HERE/"studio.js")]:
        html = html.replace("/*"+key+"*/", file.read_text(encoding="utf-8"))
    (HERE/"index.html").write_bytes(html.encode("utf-8"))


def run():
    parser = argparse.ArgumentParser()
    parser.add_argument("--page-only", action="store_true")
    parser.add_argument("--preview", action="store_true", help="Skip the STEP transfer during styling")
    args = parser.parse_args()
    OUT.mkdir(exist_ok=True)
    if not args.page_only:
        model = assemble()
        if not args.preview:
            step(model, OUT/"M8_GTE.step")
        (OUT/"measurements.json").write_text(json.dumps(dict(dimensions=model.checks, joins=model.joins),
                                                       indent=2, allow_nan=False), encoding="utf-8")
        (OUT/"scene.json").write_text(json.dumps(tessellate(model), separators=(",", ":"),
                                               allow_nan=False), encoding="utf-8")
    page()


if __name__ == "__main__":
    run()
