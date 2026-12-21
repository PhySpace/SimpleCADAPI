"""Verifier scripts: hand SDK shapes to OCP and take OCP shapes back.

The SDK computes on its own compiled OpenCASCADE (``simplecadapi._cpp``) and does not need OCP.  A verifier script that
measures a model with the full OCCT toolbox (mass properties, point classification, distances, Boolean overlap, ...)
is easier to write against OCP, whose API every OCCT reference documents.  Install it with the ``verify`` extra::

    pip install "simplecadapi[verify]"

The SDK keeps the native OCCT view even when the verifier is installed.
Use the explicit conversion on Python 3.11 or newer::

    from OCP.BRepGProp import BRepGProp
    from OCP.GProp import GProp_GProps
    from simplecadapi.verify import to_ocp

    props = GProp_GProps()
    BRepGProp.VolumeProperties_s(to_ocp(solid), props)
    print(props.Mass())

The conversion goes through OpenCASCADE's binary format (geometry only, bit-exact doubles, a few milliseconds for a
part), so it copies: changes made to the OCP shape do not reach the SDK shape; use ``from_ocp`` to bring a result back.
Tags and tracking history stay with the SDK shape.
"""

from __future__ import annotations

from typing import Any

from simplecadapi._glue.bridge import ocp_available

__all__ = ["to_ocp", "from_ocp", "ocp_available"]


def to_ocp(shape: Any) -> Any:
    """The OCP ``TopoDS_Shape`` of an SDK shape (a copy).

    Down-cast it when a function wants the concrete type: ``TopoDS.Solid(to_ocp(solid))``.
    """

    from simplecadapi._glue import bridge

    if not hasattr(shape, "to_brep"):
        raise TypeError(
            f"to_ocp expects an SDK shape (Solid, Face, Wire, Edge, Vertex, Compound, ...), got {type(shape).__name__}; "
            "an OCP shape is already one"
        )
    return bridge.native_to_ocp(shape)


def from_ocp(shape: Any) -> Any:
    """The SDK shape (``Solid``, ``Face``, ... as the content says) of an OCP ``TopoDS_Shape`` (a copy)."""

    from simplecadapi._glue import bridge

    if hasattr(shape, "to_brep"):
        raise TypeError("from_ocp expects an OCP TopoDS_Shape, got an SDK shape")
    return bridge.ocp_to_native(shape)
