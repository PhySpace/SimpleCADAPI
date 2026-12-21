"""Exercise the examples users copy from the rendered surface API and workflow guide."""

import ast
import re
from pathlib import Path

import pytest


REFERENCES = Path(__file__).resolve().parents[1] / "docs/skill/references"
PYTHON_BLOCK = re.compile(r"```python\n(.*?)\n```", re.DOTALL)


@pytest.mark.parametrize(
    "name",
    [
        "SurfaceBoundary",
        "SurfaceFillingSettings",
        "defeature_rsolid",
        "fill_holes_rshell",
        "fillet_rsolid",
        "free_boundaries_rwirelist",
        "inspect_surface_join_rcontinuity",
        "make_face_blend_rface",
        "make_patch_from_hole_rface",
        "make_solid_from_shell_rsolid",
        "make_surface_patch_rface",
        "open_shell_rshell",
        "sew_faces_rshell",
    ],
)
def test_surface_api_covers_its_signature_and_runs_standalone(name):
    path = REFERENCES / "docs/api" / f"{name}.md"
    definition, examples = path.read_text(encoding="utf-8").split("## Examples\n")
    signature = PYTHON_BLOCK.search(definition).group(1)
    # The generator also renders the constructors as class Name(arg, ...).
    function = ast.parse(signature.replace("class ", "def ", 1) + ": pass").body[0]
    assert function.name == name
    params = re.findall(r"^### (\w+)$", definition, re.MULTILINE)
    assert params == [a.arg for a in (*function.args.args, *function.args.kwonlyargs)]
    blocks = PYTHON_BLOCK.findall(examples)
    assert blocks
    for block in blocks:
        exec(compile(block, str(path), "exec"), {})


def test_intersecting_fillet_guide_rebuilds_and_measures_the_finished_part():
    path = REFERENCES / "domains/curve-surface-editing.md"
    guide = path.read_text(encoding="utf-8").split("## When to edit control points")[0]
    build, check = PYTHON_BLOCK.finditer(guide)
    scope = {}
    for block in (build, check):
        # Keep tracebacks aligned with the actual lines in the guide.
        padding = "\n" * guide.count("\n", 0, block.start(1))
        exec(compile(padding + block.group(1), str(path), "exec"), scope)
    assert len(scope["rails"]) == 2
    assert len(scope["cap_edges"]) == 6
    for part in [*scope["caps"], scope["result"]]:
        assert scope["s"]._cpp._occt.BRepCheck_Analyzer(part.wrapped, theIsExact=True).IsValid()
