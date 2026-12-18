"""Output targets and declared operation support for SolidWorks."""

from ..operation_registry import SOLIDWORKS, SW_MISSING, capabilities
from ..types import BackendCapabilities, TranslationOutputKind, TranslationTarget

BACKEND_NAME = "solidworks"
OP_SUPPORT = capabilities(SOLIDWORKS, SW_MISSING)

CAPABILITIES = BackendCapabilities(
    backend_id=BACKEND_NAME,
    display_name="SolidWorks",
    input_schema_versions=("product-package-2.0",),
    targets=(
        TranslationTarget(
            target_id="solidworks_script",
            output_kind=TranslationOutputKind.TEXT,
            media_type="text/x-python",
            extensions=(".py",),
            requires_external_runtime=True,
            option_names=(
                "document_name",
                "output_path",
                "visible",
                "solidworks_version",
            ),
        ),
        TranslationTarget(
            target_id="step",
            output_kind=TranslationOutputKind.FILE,
            media_type="model/step",
            extensions=(".step", ".stp"),
            requires_external_runtime=True,
            option_names=(
                "document_name",
                "visible",
                "python_exe",
                "solidworks_version",
            ),
        ),
    ),
    operations=OP_SUPPORT,
)

__all__ = ["BACKEND_NAME", "CAPABILITIES", "OP_SUPPORT"]
