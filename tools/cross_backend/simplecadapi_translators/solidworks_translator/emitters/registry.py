"""SolidWorks dispatch through the shared operation registry."""

from ...operation_registry import SOLIDWORKS, emit, emitters

EMITTER_METHOD_BY_OP = emitters(SOLIDWORKS)


def emit_native_node(compiler, node):
    return emit(compiler, node, EMITTER_METHOD_BY_OP, optional=True)


__all__ = ["EMITTER_METHOD_BY_OP", "emit_native_node"]
