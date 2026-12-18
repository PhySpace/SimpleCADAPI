"""SolidWorks operation emitters for one canonical graph domain."""

from __future__ import annotations

from typing import List

from simplecadapi._cpp import OperationNode
from ...brep_regions import REGION_KINDS, embedded_step
from ..codegen import _emit_node_lines


class GeometryEmitterMixin:
    region_root = None

    def _emit_geometry(self, node: OperationNode) -> List[str]:
        params = self._solidworks_params(node)
        if node.op in REGION_KINDS:
            params["_region_step"] = embedded_step(node, self.region_root)
        return _emit_node_lines(
            node,
            params=params,
            inputs=self._node_inputs(node),
        )


__all__ = ["GeometryEmitterMixin"]
