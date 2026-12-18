# FreeCAD and SolidWorks research translators

The SDK removed its bundled translators in commit `d671fde8`. This directory contains the two research adapters recovered from that commit's parent. It imports the installed SimpleCADAPI graph and package contracts and stays outside the SDK public import surface. The two runtimes embed the same `geometry_signature.py` module and require no SimpleCADAPI installation inside their target CAD processes.

## Graph input

Use `FreeCADTranslator` and `SolidWorksTranslator` from `simplecadapi_translators` with this directory on `PYTHONPATH`. The `translate_model_json_to_script` methods accept exported model JSON. The `translate_model_payload_to_script` methods also accept an `OperationGraph` and the expression and tolerance payloads of a validated feature graph. Pass the declared outputs as `leaf_ids`. The compiler walks their upstream dependencies in topological order.

`FreeCADTranslator.translate_notebook_to_script(path, preserve_math=True)` captures symbolic calls to `math.sqrt`, `math.acos`, `math.sin`, and `math.cos` in a part notebook. It compares the re-evaluated operation snapshots against the standard capture and records the capture status in the generated script. The edit benchmark exposes the same option as `--freecad-preserve-source-math`. Its reference edits use the original program.

Pass `preserve_parameters=("width",)` to retain a named `scad.var` that a declarations-only cell converts to a float when returning a tuple of parameters. Use the declaration's published name. The same baseline snapshot check applies. The benchmark option `--freecad-retain-declared-parameters` attempts this for requested variables missing from the original expression graph.

The notebook entry point also recognizes a standalone, positive-Z flat plate extrusion whose polygon repeats a linear tooth profile in a source loop with count `int(length / pitch)`. It checks the point bindings across the entire polygon and compares the generated solid with the original profile extrusion before accepting an editable Part Design linear pattern. The source notebook supplies the repeat-count rule. A graph snapshot alone carries the sampled coordinates and their expressions.

SolidWorks accepts a `.sldprt` output path for the native part and a `.step` or `.stp` output path for both the native document and STEP. Its script uses pywin32 with the registered COM type library for the requested SolidWorks release. The benchmark uses SolidWorks 2023 SP5 and FreeCAD 1.1.1.

## Geometric matching

The shared matcher implements the CADIR paper's weighted, normalized geometry distance, type compatibility, unique exact match, approximate match with adaptive minimum gap, and unique connected edge group fallback. Revise any calibration values through `GSMParameters`. Runtime adapters supply geometry in mm, mm² and mm³. Local tolerances handle endpoint connectivity and verify the combined group's length, center and bounding box.

SolidWorks builds a native centered rectangle with separate width and height dimensions for boxes. The native sketch stores radius and center dimensions for cylinders. Replayed sketch profiles support driving point distances, straight-line length, circle size and selected geometric relations. Sketch planes preserve the source axes for rotated and tilted profiles. Equation Manager binds supported length variables and single-variable formulas to those dimensions and other supported feature properties. The global variable uses source millimeters, including when the translator builds at an enlarged working scale. The report identifies solved sketch coordinates and constraints that lack a native driver.

SolidWorks can build surface lofts with linked sketches and knit planar surface patches. FreeCAD preserves sketch constraints through Sketcher and its expression spreadsheet. Variable fillet and equal-distance chamfer sizes use native Part Design features that follow the base solid. C0 Surface Filling uses linked boundaries and interior points. The static inventory from `audit_capabilities.py` lists compiler routes. Reopened-document edit evidence is recorded in the benchmark.

## Adding an operation

The shared [operation registry](simplecadapi_translators/operation_registry.py) contains one row per canonical operation. Each pair lists FreeCAD first and SolidWorks second. Both adapters derive their emitter tables and published capabilities from these rows. Existing imports of `OP_SUPPORT` and `EMITTER_METHOD_BY_OP` continue to work.

1. Check the SDK's `recording.serializer.PUBLIC_API_COVERAGE` and the recorded graph. A convenience API that expands into existing operations often needs only an example and a test.
2. For a new canonical operation, add one row to `ROUTES`. For example, `"make_box_rsolid": (native("primitives"), com("primitives"))` selects `_emit_primitives` on both platforms. Each side can name a different domain. Use `FC_MISSING` or `SW_MISSING` for an unimplemented side. Give an approximate FreeCAD mapping a reason with `emulated(domain, reason)`.
3. Implement the platform rules in the chosen emitter and runtime. A SolidWorks operation requiring source geometry before script emission uses `com("features", "face")` or `com("geometry", "curve")`. Those entries also supply the pre-evaluation lists in `surface_geometry.py`. Sketch edits ending in `_rsketch` are automatically deferred to profile creation. Check the corresponding sketch runtime before claiming editable constraints.
4. Add a focused test for parameter conversion and run the suite below. Compare representative generated scripts and inspect native results for the variants you intend to support. A registered handler alone cannot establish that a feature remains editable. For example, SolidWorks routes gear, belt and rack-and-pinion constraints through its product handler while declaring the joint semantics unsupported.

## Verification

```powershell
python -m unittest discover -s tools/cross_backend -p "test_*.py"
python tools/cross_backend/audit_capabilities.py <report-directory>
```

Run the checks from a Python environment with the current SimpleCADAPI SDK installed. The concrete model and native-edit benchmark lives in `CADIR_CADJ/experiments/cross_backend` in the manuscript workspace.
