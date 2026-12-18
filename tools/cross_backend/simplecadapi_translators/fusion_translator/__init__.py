"""Autodesk Fusion 360 translator backend."""

from .capabilities import CAPABILITIES


def __getattr__(name):
    if name == "FusionTranslator":
        from .translator import FusionTranslator

        return FusionTranslator
    raise AttributeError(name)


__all__ = ["CAPABILITIES", "FusionTranslator"]
