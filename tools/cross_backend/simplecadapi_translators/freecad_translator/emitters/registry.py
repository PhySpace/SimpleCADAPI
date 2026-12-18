"""FreeCAD dispatch through the shared operation registry."""

from ...operation_registry import FREECAD, emit, emitters

EMITTER_METHOD_BY_OP = emitters(FREECAD)


def emit_native_node(translator, node, **kwargs):
    return emit(translator, node, EMITTER_METHOD_BY_OP, **kwargs)


__all__ = ["EMITTER_METHOD_BY_OP", "emit_native_node"]
