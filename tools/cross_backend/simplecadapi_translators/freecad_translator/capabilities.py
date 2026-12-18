"""Output targets and declared operation support for FreeCAD."""

from ..operation_registry import FC_MISSING, FREECAD, capabilities
from ..types import BackendCapabilities, TranslationOutputKind, TranslationTarget

BACKEND_NAME = "freecad"
OP_SUPPORT = capabilities(FREECAD, FC_MISSING)

CAPABILITIES = BackendCapabilities(
    backend_id=BACKEND_NAME,
    display_name="FreeCAD",
    input_schema_versions=("product-package-2.0",),
    targets=(
        TranslationTarget(
            target_id="freecad_script",
            output_kind=TranslationOutputKind.TEXT,
            media_type="text/x-python",
            extensions=(".py",),
            option_names=("document_name",),
        ),
        TranslationTarget(
            target_id="fcstd",
            output_kind=TranslationOutputKind.FILE,
            media_type="application/octet-stream",
            extensions=(".FCStd",),
            requires_external_runtime=True,
            option_names=("document_name", "freecad_cmd"),
        ),
    ),
    operations=OP_SUPPORT,
)

__all__ = ["BACKEND_NAME", "CAPABILITIES", "OP_SUPPORT"]
