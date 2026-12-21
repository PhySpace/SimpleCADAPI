"""Consumer requirements for an already traced reference. No topology is recorded here."""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any, Literal, Mapping, Optional

from .element_ref import ElementRefError, Resolution


@dataclass(frozen=True)
class ResolutionPolicy:
    """Choose which changes a consumer accepts. Defaults retain the original SDK behaviour.

    ``split="all"`` accepts every surviving fragment. ``merge="reject"`` refuses any path
    which absorbed unrelated topology, even if the combined face subsequently split.
    """

    split: Literal["reject", "all"] = "reject"
    merge: Literal["accept", "reject"] = "accept"

    def __post_init__(self) -> None:
        if self.split not in ("reject", "all"):
            raise ValueError("split must be 'reject' or 'all'")
        if self.merge not in ("accept", "reject"):
            raise ValueError("merge must be 'accept' or 'reject'")

    def to_dict(self) -> dict[str, str]:
        return {"split": self.split, "merge": self.merge}

    @classmethod
    def from_dict(cls, record: Mapping[str, Any]) -> ResolutionPolicy:
        if not isinstance(record, Mapping) or set(record) != {"split", "merge"}:
            raise ValueError("a stored resolution policy requires split and merge")
        return cls(split=record["split"], merge=record["merge"])

    def select(self, result: Resolution, *, piece: Optional[int] = None) -> list[Any]:
        """Apply the policy without changing the factual status or candidates of the resolution."""
        if result.status not in ("ok", "merged", "split"):
            raise ElementRefError(result)
        if self.merge == "reject" and (result.status == "merged" or result.lineage.merged):
            raise ElementRefError(result, "merge_rejected")
        if result.status == "split":
            if piece is not None:
                if type(piece) is not int or not 0 <= piece < len(result.candidates):
                    raise ElementRefError(result, "piece_missing")
                return [result.candidates[piece].entity]
            if self.split == "reject":
                raise ElementRefError(result)
        return list(result.entities)


DEFAULT_POLICY = ResolutionPolicy()
PLANE_POLICY = ResolutionPolicy(split="all")


def check_policy(policy: ResolutionPolicy) -> ResolutionPolicy:
    if not isinstance(policy, ResolutionPolicy):
        raise TypeError("policy must be a ResolutionPolicy")
    return policy


@dataclass(frozen=True)
class SupportPlane:
    """An oriented plane with unit normal n and signed offset d in mm, satisfying n dot p = d."""

    normal: tuple[float, float, float]
    offset: float


def common_plane(result: Resolution, faces: list[Any], tolerance: float) -> SupportPlane:
    """Require one oriented plane across the surviving faces. A plane has no in-plane origin or x axis."""
    if isinstance(tolerance, bool) or not math.isfinite(tolerance) or tolerance < 0:
        raise ValueError("tolerance must be a finite, non-negative distance in mm")
    plane = None
    for face in faces:
        if type(face).__name__ != "Face" or face._geom_type() != "PLANE":
            raise ElementRefError(result, "non_planar")
        n, p = face.get_normal_at(), face.get_center()
        magnitude = math.hypot(n.x, n.y, n.z)
        if not magnitude or not math.isfinite(magnitude):
            raise ElementRefError(result, "invalid_normal")
        normal = (n.x / magnitude, n.y / magnitude, n.z / magnitude)
        if plane is not None and math.dist(plane.normal, normal) > 1e-9:
            raise ElementRefError(result, "inconsistent_normals")
        nx, ny, nz = plane.normal if plane is not None else normal
        offset = math.fsum((nx * p.x, ny * p.y, nz * p.z))
        if not math.isfinite(offset) or (plane is not None and abs(plane.offset - offset) > tolerance):
            raise ElementRefError(result, "non_coplanar")
        if plane is None:
            plane = SupportPlane(normal, offset)
    if plane is None:
        raise ElementRefError(result, "no_support")
    return plane
