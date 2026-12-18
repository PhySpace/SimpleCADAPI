"""Runtime source embedded in generated FreeCAD scripts."""

from functools import lru_cache
from pathlib import Path

_FRAGMENT_NAMES = (
    "metadata.py",
    "assemblies.py",
    "products.py",
    "persistence.py",
    "geometry.py",
    "selections.py",
    "curves.py",
    "surfaces.py",
    "advanced_features.py",
    "sketches.py",
    "workplanes.py",
    "sketch_constraint_batch.py",
    "expressions.py",
    "wire_translation.py",
    "details.py",
    "booleans.py",
    "edge_repair.py",
    "linear_pattern.py",
    "occurrences.py",
)


@lru_cache(maxsize=1)
def assemble_runtime_source() -> str:
    runtime_dir = Path(__file__).resolve().parent
    shared = (runtime_dir.parent.parent / "geometry_signature.py").read_text(encoding="utf-8")
    shared += "\n" + (runtime_dir.parent.parent / "native_editing.py").read_text(encoding="utf-8")
    return shared + "\n" + "".join(
        (runtime_dir / name).read_text(encoding="utf-8") for name in _FRAGMENT_NAMES
    )


__all__ = ["assemble_runtime_source"]
