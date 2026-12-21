# OCCT 8.0.2 as the only SDK kernel

Decision of 2026-12-21, following [Y and graph patches](y-patch-and-graph-patch.md).
The owner wants a reliable kernel for face removal, patching, controlled continuity
and blends. We first evaluated the modified kernel on those operations. The owner
then chose one cutover to 8.0.2 for future work, with no compatibility build.

## What the SDK depends on

| Boundary | Finding | Rule |
| --- | --- | --- |
| Native build | Local installs with similar headers can run different algorithms. CMake can search the registry after rejecting a requested package. | Require exactly 8.0.2, both strategy headers and every linked toolkit. An explicit prefix confines the search. Automatic Windows selection checks the recipe and compiler family. |
| Kernel source | The 8.x tree groups packages under modules and toolkits and registers sources in CMake lists. | Pin the upstream archive, verify before and after hashes, install overlay sources into TKFillet and TKOffset, then stamp the completed installation. |
| Error handling | OCCT 8 derives Standard_Failure from std::exception. The old catch order leaked raw exceptions. | Translate OCCT failures first using ExceptionType and what. Preserve application exceptions. |
| Surface construction | The G2 enum has value 3, while GeomPlate requires derivative order 2. The graph strategy records default plate settings but rejects explicit settings. | Translate the order for both point and curve constraints. Check recorded defaults and omit them when replaying GraphPatch. Keep explicit hole-filling settings. |
| Twisted sweeps | The 12-tooth helical reference reached 1,803 axial poles per face. Its volume was 3,395.22 mm³ against the reference 3,397.12594 mm³. Fusing two halves exhausted memory in tests. | Use an analytic helix and intersect the guide with the plane normal to the straight spine. The plane selects exactly one guide point at every height. Zero twist uses a line. |
| Windows | With MinGW the first flush junction faulted unwinding through the signal bridge. Python processes could also wait forever during extension unload after a parallel cut. | Keep C++ exception handling on MinGW and join the OCCT pool before Windows unloads the Python module. |
| External geometry | Installing OCP used to change the view returned by every shape. Polygonal drawing also required a second kernel. | Use native 8.0.2 for modelling, exact and polygonal projection, and the default wrapped view. Mesh a private copy. Explicit OCP 8 verifier calls exchange BinTools bytes only. |
| Persistence | A region manifest includes the kernel version, topology and content digests. | Require 8.0.2 on read and write. Regenerate older .scadbrep snapshots from STEP and update references to their digests. Ordinary STEP interchange and the BinTools V4 wire format remain available. |

## Alternatives and limits

Keeping a second build for 7.x would make a successful feature depend on local
kernel discovery and require two patch sets. A stock 8.0.2 install lacks the
project's junction history and graph surface implementation. Both are rejected.
The DLR Gordon code retains the straight-edge and curve-network fitting rules
that the SDK exercises with bilinear and sewn-shell tests.

The optional Python verifier is an external consumer. The available
`cadquery-ocp-novtk` wheel in the lock is 8.0.1.1.0 for Python 3.11 and newer.
It never supplies the SDK kernel. Use `verify.to_ocp` or explicitly request
`SCA_WRAPPED=ocp` for that view. Native SDK builds still support Python 3.10.

The kernel probe can reuse the exact support of a planar or cylindrical opening
and sew the original four edges at 1e-6 mm. GraphPatch fits a degree-eight
surface. On the R30 cylinder window, sampling 201 points on each G2 boundary
gave a maximum gap of approximately 0.000632 mm and a maximum normal angle of
0.0128 degrees. The shell sewed at 0.001 mm and failed at 1e-6 mm. The SDK
does not promise exact trimming or Class A quality from a continuity flag.

## Evidence and reproduction

The [manifest](../src/cpp/patches/occt/manifest.json) pins upstream V8_0_2
at `83f9abe9477af36e4ca218e1468068aed052779f`. Build and test as described in
[CONTRIBUTING](../src/cpp/CONTRIBUTING.md). Run `src/cpp/tools/occt-smoke` against
the installed prefix, then run `cases` and `graphpatch` from the separate
[kernel tests](../src/cpp/patches/occt/tests) build directory.

The Windows MinGW run passed both smoke tests, 38 junction cases, 22 graph
checks and all 14 SDK C++ suites. The old 7.9.3 prefix and a stock 8.0.2
configuration were each rejected. We also installed a Windows wheel in a clean
Python 3.10 environment, ran a cut and projected it without OCP, and exercised
the external verifier separately under Python 3.12. The helical and herringbone
tests retain their original volume and topology expectations. The regenerated
region fixtures retain the original volume and topology counts.

WSL2 Ubuntu 26.04 with GCC 15.2 also passed both kernel smoke tests and all
14 C++ suites in Release and with ASan and UBSan. The Python 3.12 suite
covered the generated surface guide, strict native comparisons and a separate
run of the external verifier.

## Editable build inputs

On PR #118 all four Python jobs and the editor installed the extension, then
the first `uv run` tried to rebuild it without the OCCT prefix supplied during
installation. In WSL, `uv sync -v --locked --group dev --dry-run` identified
the new `tools/build_backend/__pycache__/scad_build.*.pyc` as the latest input.
Track `tools/build_backend/scad_build.py` directly. Generating bytecode should
reuse the installed extension. Changing the backend source must invalidate it.
The regular CI sequence of `uv sync` followed by `uv run` exercises this path.

## Trim tolerances on fitted and sewn faces

PR #118 exposed a closed enclosure that could fail solidification on Linux. The
exact OCCT edge check also found invalid curves on surface and inconsistent
SameParameter flags on both standalone caps in WSL. A boundary with a stored
tolerance of 0.64e-6 mm deviated from the final spline by 2.26e-6 mm. The plate
solver reports its error before spline approximation. Sampling a few points
on the final edge missed the peak.

In `surfacing-7` the kernel measures each new regular trim on the final spline,
using the numerical margin from BRepLib_ValidateEdge. A second check is needed
when sewing would reduce the tolerance of an input edge. The new corner test
uses three cylindrical supports and failed on the sewn trim even when the
individual cap passed. Remeasure both sides before applying the sewing limit.
The support edges remain unchanged. The operator still rejects excessive gaps.

The reference for the lofted tube recorded closed but invalid shells. With the
correct sewing limit, the default plate target of 1e-4 mm could produce a
7.29e-6 mm gap for a 1e-6 mm join. Cap the 3D fitting target at the requested
sewing tolerance and keep stricter settings. Preserve the original geometry
and topology comparison and require both the partial and complete fill to
pass the exact check. The filled unit cylinder of height two must solidify
with volume 2π.

## Commits

- DECISION: Make patched OCCT 8.0.2 the only SimpleCADAPI modelling kernel
- DECISION: Track the build backend source without invalidating the extension on import
- DECISION: Measure fitted trims before accepting a sewn surface
