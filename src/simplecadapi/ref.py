"""``scad.ref``: stable references to faces and edges, resolved through recorded history.

An explicit operation id names its producer across rebuilds of a graph. Keep the graph id stable
when rebuilding the same model. An output role selects a result of that operation. An input role
and source select a contribution at that operation. Later topology deltas take it to the target.
Older references and automatically named operations use feature, operation type, upstream occurrence
and, where needed, a parameter digest. A positional id, slot or ordinal depends on ordering.

Make one from a picked entity, or write it::

    top = scad.ref.of(face, part)
    wall = scad.ref.face(op=cut.op_handler, from_input="tool", source_role="cylinder.side")
    top = scad.ref.face("base", "make_box_rsolid", role="box.top")
    rim = scad.ref.edge("base", "make_box_rsolid", topo="edge_1", guard=("LINE", (-20, 0, 10), 20))

Use it::

    top.one(part)                                     # the Face, or ElementRefError
    top.all(part, policy=ResolutionPolicy(split="all"))  # all surviving fragments
    top.resolve(part)                                 # a Resolution: status, entities, candidates, bodies
    scad.ql.faces().where(scad.ql.ref(top))           # a reference as a query predicate
    scad.fillet_rsolid(part, scad.ref.edges(rim, ...), 1.0)   # the selection an operation takes

``Resolution.status`` records what happened. ``ok`` denotes one entity, ``merged`` one that absorbed
others, ``split`` several surviving pieces and ``lost`` no match. The default consumption policy
accepts merges and rejects unchosen splits. ``ResolutionPolicy(split="all", merge="reject")``
accepts fragments for a contact and rejects any merge along the path. A lost match always fails
consumption. A geometry guard can suggest alternatives for explicit repair with :meth:`ElementRef.choose`.

The spelling is plain keyword data, so a reference reads as what it means and a tool can parse it back
(:func:`parse`).  ``naming`` is the version of the history-naming rules the reference was made under (1 today; a
reference without it was made under version 1).
"""

from __future__ import annotations

import ast
import contextvars
import dataclasses
import math
from dataclasses import dataclass
from typing import Any, Iterable, Literal, Mapping, Optional, Sequence, Tuple, Union

from . import _cpp
from .topology import element_ref as _er
from .topology.element_ref import Candidate, ElementRefError, Resolution, TopologyLineage
from .topology.resolution_policy import DEFAULT_POLICY, PLANE_POLICY, ResolutionPolicy, SupportPlane, check_policy, common_plane
from .topology.operation_ref import Operation, check_operation_key, operation_fields

_ql = _cpp.ql
_native = _cpp._native if hasattr(_cpp, "_native") else None

NAMING: int = int(_er.NAMING_VERSION.rsplit("/", 1)[-1])
"""The naming version references are made under now (``scad-naming/<NAMING>``)."""

Kind = Literal["face", "edge", "vertex", "solid"]
Follow = Literal["identity", "derived"]
Guard = Union[Tuple[str, Tuple[float, float, float], float], Tuple[str, Tuple[float, float, float], float, Tuple[float, float, float]]]
"""``(geometry type, centre, size)`` or ``(geometry type, centre, size, normal)``: what the entity looked like when it
was picked (size: area of a face, length of an edge, volume of a solid).  It never chooses between history results; it checks a
positional anchor and ranks look-alikes of a lost reference."""

_KINDS = ("face", "edge", "vertex", "solid")
_RECORD_VERSION = 2
_V2_FIELDS = ("op_id", "graph_id", "from_input", "source_role", "source")


# ---- numbers in the spelling ----------------------------------------------------------------------------------------


def _num(value: float) -> float | int:
    """A number as short as it reads: 4 decimals, integers without a point."""
    rounded = round(float(value), 4)
    if rounded == 0:
        return 0
    if rounded == int(rounded) and abs(rounded) < 1e15:
        return int(rounded)
    return rounded


def _size(value: float) -> float | int:
    text = float(f"{float(value):.6g}")
    return int(text) if text == int(text) and abs(text) < 1e15 else text


def _vector(value: Any, name: str) -> Tuple[float, float, float]:
    try:
        x, y, z = (float(v) for v in value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{name}: three numbers (x, y, z)") from exc
    return (_num(x), _num(y), _num(z))


def _check_guard(guard: Any) -> Optional[Guard]:
    if guard is None:
        return None
    if isinstance(guard, Mapping):  # the resolver's dict form
        parts: list = [guard.get("geom_type"), guard.get("center"), guard.get("size")]
        if guard.get("normal") is not None:
            parts.append(guard["normal"])
        guard = parts
    if not isinstance(guard, (tuple, list)) or len(guard) not in (3, 4) or not isinstance(guard[0], str):
        raise ValueError("guard: (geometry type, (x, y, z), size) or (geometry type, (x, y, z), size, (nx, ny, nz))")
    out: list = [guard[0].upper(), _vector(guard[1], "guard centre"), _size(float(guard[2]))]
    if len(guard) == 4:
        out.append(_vector(guard[3], "guard normal"))
    return tuple(out)  # type: ignore[return-value]


def _topo_text(kind: str, topo: str) -> str:
    """``edge_1`` for the recorded ``edge_edge_1`` (the kind is said once)."""
    doubled = f"{kind}_{kind}_"
    return topo[len(kind) + 1 :] if topo.startswith(doubled) else topo


def _topo_record(kind: str, topo: str) -> str:
    if topo.startswith(f"{kind}_{kind}_") or not topo.startswith(f"{kind}_"):
        return topo
    return f"{kind}_{topo}"


# ---- the reference --------------------------------------------------------------------------------------------------


def _check_between(between: Any) -> tuple:
    if not isinstance(between, (tuple, list)) or len(between) != 2:
        raise ValueError("between: the two faces the edge lies between, as role names or face references")
    out = []
    for item in between:
        if isinstance(item, Mapping):
            item = ElementRef.from_dict(item)
        if isinstance(item, ElementRef):
            if item.kind != "face":
                raise ValueError("between: face references only")
        elif not isinstance(item, str) or not item:
            raise ValueError("between: a face's role name or a face reference")
        out.append(item)
    return tuple(out)




@dataclass(frozen=True)
class ElementRef:
    """A stable reference to one face, edge, vertex or solid; ``repr()`` is the code that makes it.

    A named reference carries ``graph_id`` and ``op_id``. The optional operation type guards replacements.
    ``from_input`` selects a contribution by ``source_role`` or a specific input ``source`` reference.
    For a direct output specify its kernel role or topology id. An edge can use two incident faces.

    Legacy fields include ``kind``, ``feature`` and ``op`` (where the entity was born), ``role`` (its kernel
    role, with ``ordinal`` saying which of the entities with that role), ``topo`` (its position in that output, for an
    entity without a role; give a ``guard`` with it) or, for an edge, ``between`` (the two faces it lies between: role
    names of faces of the same ``op``, or face references); ``occurrence`` (which of the feature's ``op`` nodes
    upstream of the shape); ``slot`` (the output of that node); ``piece`` (the chosen piece when the entity has been
    split); ``follow`` (``"identity"``, or ``"derived"`` to also follow into what it generated: an edge into its fillet
    patch); ``guard``; ``digest`` (the parameters of the node, only when two nodes share its name); ``naming`` (the
    naming version).
    """

    kind: str
    feature: str = ""
    op: str = ""
    role: Optional[str] = None
    ordinal: Optional[int] = None
    topo: Optional[str] = None
    between: Optional[Tuple[Union[str, "ElementRef"], Union[str, "ElementRef"]]] = None
    occurrence: int = 0
    slot: int = 0
    piece: Optional[int] = None
    follow: str = "identity"
    guard: Optional[Guard] = None
    digest: Optional[str] = None
    naming: int = 1
    op_id: Optional[str] = None
    graph_id: Optional[str] = None
    from_input: Optional[str] = None
    source_role: Optional[str] = None
    source: Optional["ElementRef"] = None

    def __post_init__(self) -> None:
        if self.kind not in _KINDS:
            raise ValueError(f"a reference names a face, an edge, a vertex or a solid, not {self.kind!r}")
        check_operation_key(self.op_id, self.graph_id)
        if self.op_id and self.ordinal is not None and self.role is None and self.from_input is None:
            raise ValueError("ordinal requires a role or input relation")
        if self.op_id is not None and (self.feature or self.occurrence or self.digest is not None):
            raise ValueError("named references cannot mix op_id with a feature, occurrence or digest")
        if self.ordinal is None and self.op_id is None:
            object.__setattr__(self, "ordinal", 0)  # legacy role selectors default to the first result
        if sum(x is not None for x in (self.role, self.topo, self.between, self.from_input)) != 1:
            raise ValueError("name an entity by role=, by topo=, by between= or by from_input=, exactly one of them")
        for name in ("role", "from_input", "source_role"):
            value = getattr(self, name)
            if value is not None and (not isinstance(value, str) or not value.strip()):
                raise ValueError(f"{name} must be a non-empty string")
        if self.from_input is not None:
            if not self.op_id or (self.source_role is None) == (self.source is None):
                raise ValueError("from_input needs a named operation and exactly one of source_role or source")
            if self.source is not None:
                src = coerce(self.source)
                if src.between or src.piece is not None or src.follow != "identity":
                    raise ValueError("source needs a single identity anchor without between or piece")
                if src.graph_id and src.graph_id != self.graph_id:
                    raise ValueError("source and operation must belong to the same graph")
                object.__setattr__(self, "source", src)
        elif self.source_role is not None or self.source is not None:
            raise ValueError("source and source_role require from_input")
        if self.kind == "solid" and self.topo is None:
            raise ValueError("a solid has no kernel role: a solid reference names it by topo= (its place in the output)")
        if self.between is not None:
            if self.kind != "edge":
                raise ValueError("between= names an edge by the two faces it lies between")
            object.__setattr__(self, "between", _check_between(self.between))
            if self.follow != "identity":
                raise ValueError("an edge named by between= is followed by identity only")
        needs_op = self.between is None or any(isinstance(item, str) for item in self.between)
        if not isinstance(self.feature, str) or not isinstance(self.op, str) or (needs_op and not self.op and not self.op_id):
            raise ValueError("a reference needs the feature and the op the entity was made by")
        if self.follow not in ("identity", "derived"):
            raise ValueError("follow is 'identity' or 'derived'")
        for name in ("ordinal", "occurrence", "slot", "naming"):
            value = getattr(self, name)
            if name == "ordinal" and value is None:
                continue
            if not isinstance(value, int) or isinstance(value, bool) or value < 0:
                raise ValueError(f"{name}: a whole number >= 0")
        if self.piece is not None and (not isinstance(self.piece, int) or isinstance(self.piece, bool) or self.piece < 0):
            raise ValueError("piece: a whole number >= 0 (which piece of a split, in the order the split error lists)")
        if self.topo is not None:
            object.__setattr__(self, "topo", _topo_text(self.kind, str(self.topo)))
        object.__setattr__(self, "guard", _check_guard(self.guard))

    # -- spelling ----------------------------------------------------------------------------------------------------
    def code(self, prefix: str = "scad.ref") -> str:
        """The code that makes this reference: ``scad.ref.face("base", "make_box_rsolid", role="box.top")``."""
        if self.op_id:
            args = [f"op_id={self.op_id!r}", f"graph_id={self.graph_id!r}"]
            if self.op:
                args.append(f"op={self.op!r}")
        else:
            args = [repr(self.feature), repr(self.op)] if self.feature or self.op else []
        if self.from_input is not None:
            args.append(f"from_input={self.from_input!r}")
            args.append(f"source={self.source.code(prefix)}" if self.source else f"source_role={self.source_role!r}")
        elif self.role is not None:
            args.append(f"role={self.role!r}")
        elif self.topo is not None:
            args.append(f"topo={self.topo!r}")
        else:
            a, b = (repr(item) if isinstance(item, str) else item.code(prefix) for item in self.between or ())
            args.append(f"between=({a}, {b})")
        if self.ordinal is not None and (self.op_id or self.ordinal):
            args.append(f"ordinal={self.ordinal}")
        for name, default in (("occurrence", 0), ("slot", 0), ("piece", None), ("follow", "identity"), ("digest", None)):
            value = getattr(self, name)
            if value != default:
                args.append(f"{name}={value!r}")
        if self.guard is not None:
            args.append(f"guard={_guard_code(self.guard)}")
        if self.naming != 1:
            args.append(f"naming={self.naming}")
        return f"{prefix}.{self.kind}({', '.join(args)})"

    def __repr__(self) -> str:
        return self.code()

    def to_dict(self) -> dict[str, Any]:
        """The record (plain data): what ``ql.ref`` stores in a selector and what :meth:`from_dict` reads."""
        out: dict[str, Any] = {"v": 1}
        for item in dataclasses.fields(self):
            value = getattr(self, item.name)
            if item.name in _V2_FIELDS:
                if value is None:
                    continue
                out["v"] = _RECORD_VERSION
            if item.name == "source":
                value = value.to_dict()
            if item.name == "guard" and value is not None:
                value = [value[0], list(value[1]), value[2], *([list(value[3])] if len(value) == 4 else [])]
            elif item.name == "between" and value is not None:
                value = [face if isinstance(face, str) else face.to_dict() for face in value]
                if any(isinstance(face, dict) and face["v"] > 1 for face in value):
                    out["v"] = _RECORD_VERSION
            out[item.name] = value
        return out

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "ElementRef":
        version = data.get("v", 1)
        if type(version) is not int or version not in (1, _RECORD_VERSION):
            raise ValueError(f"unsupported reference version {version!r}")
        if version == 1 and set(data).intersection(_V2_FIELDS):
            raise ValueError("named references require record version 2")
        if version == 2 and not data.get("op_id") and not data.get("between"):
            raise ValueError("a named reference cannot omit its op_id")
        names = {item.name for item in dataclasses.fields(cls)}
        unknown = set(data) - names - {"v"}
        if unknown:
            raise ValueError(f"unknown reference fields: {', '.join(sorted(unknown))}")
        return cls(**{key: value for key, value in data.items() if key in names})

    def faces(self) -> Tuple["ElementRef", "ElementRef"]:
        """The two face references of an edge named by ``between``."""
        if self.between is None:
            raise ValueError("this reference does not name an edge by the faces it lies between")
        return tuple(  # type: ignore[return-value]
            ElementRef("face", self.feature, self.op, role=item, occurrence=self.occurrence, slot=self.slot,
                       digest=self.digest, naming=self.naming, graph_id=self.graph_id, op_id=self.op_id)
            if isinstance(item, str) else item
            for item in self.between
        )

    def anchor(self) -> dict[str, Any]:
        """The stable anchor the resolver walks from (``simplecadapi.topology.element_ref``)."""
        if self.between is not None:
            raise ValueError("an edge named by between= has no anchor of its own: its faces have (faces())")
        anchor = {
            "feature": self.feature,
            "op": self.op,
            "occurrence": self.occurrence,
            "params_digest": self.digest or "",
            "output_slot": self.slot,
            "kind": self.kind,
            "role": self.role,
            "role_ordinal": -1 if self.ordinal is None else self.ordinal,
            "topo_id": _topo_record(self.kind, self.topo) if self.topo is not None else "",
            "naming": f"scad-naming/{self.naming}",
        }

        if self.op_id:
            anchor.update(op_id=self.op_id, graph_id=self.graph_id)
        if self.from_input:
            anchor["from_input"] = self.from_input
            if self.source:
                anchor["source"] = self.source.anchor()
            else:
                anchor["source_role"] = self.source_role
        return anchor

    def _guard_dict(self) -> Optional[dict[str, Any]]:
        if self.guard is None:
            return None
        out = {"kind": self.kind, "geom_type": self.guard[0], "center": list(self.guard[1]), "size": float(self.guard[2])}
        if len(self.guard) == 4:
            out["normal"] = list(self.guard[3])
        return out

    def _lookalikes(self, shape: Any) -> list:
        guard = self._guard_dict()
        return _er._ranked_lookalikes(shape, guard, self.kind) if guard else []

    # -- resolving ---------------------------------------------------------------------------------------------------
    def resolve(self, shape: Any) -> Resolution:
        """Follow the reference to the entities of *shape*; never raises for a split or a lost reference.

        *shape* may be the pieces of a split body (``scad.Pieces``, a list of solids): the reference is resolved in each,
        and ``bodies`` says which piece each entity lies in.
        """
        if isinstance(shape, (list, tuple)):
            return self._resolve_in_pieces(list(shape))
        if self.between is not None:
            return self._resolve_between(shape)
        resolved = _er.resolve(self.anchor(), shape, follow=self.follow, guard=self._guard_dict())
        if resolved.version_changed and self.guard is not None and resolved.status in ("ok", "merged"):
            # Made under other naming rules: the answer stands only if it still looks like what was picked.
            if any(_er._geom_type(entity) != self.guard[0] for entity in resolved.entities):
                return Resolution("lost", [], [], list(resolved.hops), None, "version_changed", self._lookalikes(shape), [], True)
        return resolved

    def _resolve_in_pieces(self, pieces: list) -> Resolution:
        found: list = []
        bodies: list = []
        hops: list = []
        targets: list = []
        merged = changed = False
        missing: Optional[Resolution] = None
        for index, piece in enumerate(pieces):
            resolved = self.resolve(piece)
            changed = changed or resolved.version_changed
            if resolved.status == "lost":
                if missing is None or missing.reason == "other_output":
                    missing = resolved
                continue
            merged = merged or resolved.status == "merged"
            hops.extend(hop for hop in resolved.hops if hop not in hops)
            targets.extend(resolved.targets)
            found.extend(resolved.entities)
            bodies.extend(index for _ in resolved.entities)
        if not found:
            if missing is None:
                return Resolution("lost", [], [], [], None, "no_pieces", [], [], changed)
            return dataclasses.replace(missing, reason="not_in_pieces" if missing.reason == "other_output" else missing.reason)
        if len(found) == 1:
            return Resolution("merged" if merged else "ok", found, targets, hops, None, None, [], bodies, changed)
        candidates = _er._geometric_order([_er._candidate(e, str(getattr(e, "topo_id", ""))) for e in found])
        order = {id(c.entity): i for i, c in enumerate(candidates)}
        ranked = sorted(zip(found, bodies), key=lambda pair: order[id(pair[0])])
        ordered_targets = targets
        if len(targets) == len(found):
            by_entity = {id(e): t for e, t in zip(found, targets)}
            ordered_targets = [by_entity[id(e)] for e, _ in ranked]
        return Resolution("split", [e for e, _ in ranked], ordered_targets, hops, None, None, candidates,
                          [b for _, b in ranked], changed)

    def _resolve_between(self, shape: Any) -> Resolution:
        """The edges of *shape* that lie between (a piece of) each of the two faces."""
        sides = []
        hops: list = []
        merged = changed = False
        for face_ref in self.faces():
            side = face_ref.resolve(shape)
            hops.extend(hop for hop in side.hops if hop not in hops)
            changed = changed or side.version_changed
            if side.status == "lost":
                return Resolution("lost", [], [], hops, side.lost_at, side.reason, self._lookalikes(shape), [], changed)
            pieces = side.entities
            if side.status == "split" and face_ref.piece is not None:
                if face_ref.piece >= len(side.candidates):
                    return Resolution("lost", [], [], hops, None, "piece_missing", self._lookalikes(shape), [], changed)
                pieces = [side.candidates[face_ref.piece].entity]
            merged = merged or side.status == "merged"
            sides.append(set(pieces))
        first, second = sides
        found = []
        for candidate in _ql.edges().resolve(shape):
            incident = list(candidate.get_incident_faces())
            if any(a in first and b in second and a != b for a in incident for b in incident):
                found.append(candidate)
        if not found:
            return Resolution("lost", [], [], hops, None, "not_adjacent", self._lookalikes(shape), [], changed)
        bodies = _er._bodies_of(shape, found)
        if len(found) == 1:
            return Resolution("merged" if merged else "ok", found, [], hops, None, None, [], bodies, changed)
        candidates = _er._geometric_order([_er._candidate(e, str(getattr(e, "topo_id", ""))) for e in found])
        return Resolution("split", found, [], hops, None, None, candidates, bodies, changed)

    def all(self, shape: Any, *, policy: ResolutionPolicy = DEFAULT_POLICY) -> list:
        """Require the referenced entities. Use ``ResolutionPolicy(split="all")`` to accept all fragments."""
        return check_policy(policy).select(self.resolve(shape), piece=self.piece)

    def one(self, shape: Any, *, policy: ResolutionPolicy = DEFAULT_POLICY) -> Any:
        """Require a single entity. Even a policy accepting all fragments must produce exactly one here."""
        resolved = self.resolve(shape)
        found = check_policy(policy).select(resolved, piece=self.piece)
        if len(found) != 1:
            raise ElementRefError(resolved, "expected_one")
        return found[0]

    def support_plane(self, shape: Any, *, tolerance: float = 1e-7, policy: ResolutionPolicy = PLANE_POLICY) -> SupportPlane:
        """Return the common oriented plane of the surviving faces, checking distances in mm.

        Coplanar fragments and merges are allowed by default. The normal comes from the evaluated
        faces. The result leaves the in-plane origin and axis to the caller.
        """
        if self.kind != "face":
            raise ValueError("support_plane requires a face reference")
        resolved = self.resolve(shape)
        faces = check_policy(policy).select(resolved, piece=self.piece)
        return common_plane(resolved, faces, tolerance)

    def choose(self, choice: int, shape: Any) -> "ElementRef":
        """The reference with the person's choice written in: a piece of a split, or a look-alike of a lost one.

        *choice* indexes ``resolve(shape).candidates``.  For a split it sets ``piece``; for a lost reference it is a new
        reference made at the chosen look-alike (:func:`of`).  Anything else is a ``ValueError``.
        """
        resolved = self.resolve(shape)
        if resolved.status not in ("split", "lost") or not 0 <= choice < len(resolved.candidates):
            raise ValueError(f"nothing to choose: the reference is {resolved.status} with {len(resolved.candidates)} candidate(s)")
        if resolved.status == "split":
            return dataclasses.replace(self, piece=choice)
        return of(resolved.candidates[choice].entity, shape, follow=self.follow)

    def query(self, *, policy: ResolutionPolicy = DEFAULT_POLICY) -> Any:
        """``ql.<kind>s().where(ql.ref(self))``: the reference as a selector."""
        return _selector(self.kind, [self], policy)


def _guard_code(guard: Guard) -> str:
    def vec(v: Sequence[float]) -> str:
        return "(" + ", ".join(repr(_num(c)) for c in v) + ")"

    parts = [repr(guard[0]), vec(guard[1]), repr(_size(guard[2]))]
    if len(guard) == 4:
        parts.append(vec(guard[3]))
    return "(" + ", ".join(parts) + ")"


# ---- making references ----------------------------------------------------------------------------------------------


def _make(kind: str, feature: str, op: Operation, *, slot: Optional[int], **fields: Any) -> ElementRef:
    operation, slot = operation_fields(op, slot, fields)
    return ElementRef(kind, feature, operation, slot=slot, **fields)


def face(
    feature: str = "",
    op: Operation = "",
    *,
    op_id: Optional[str] = None,
    graph_id: Optional[str] = None,
    from_input: Optional[str] = None,
    source_role: Optional[str] = None,
    source: Optional[ElementRef] = None,
    role: Optional[str] = None,
    ordinal: Optional[int] = None,
    topo: Optional[str] = None,
    occurrence: int = 0,
    slot: Optional[int] = None,
    piece: Optional[int] = None,
    follow: Follow = "identity",
    guard: Optional[Guard] = None,
    digest: Optional[str] = None,
    naming: int = 1,
) -> ElementRef:
    """A face at an operation output, optionally identified by a contributing input.

    Use a unique output role, or pair ``from_input`` with a source when selecting a contribution.
    If several tools have the same side role, pass ``source`` for the intended tool. A named role
    matching several entities at the operation is ambiguous even if a later step removes all but one.

    Args:
        feature: The feature (cell) the face was made in: the editor's feature slug, or the cell's namespace.
        op: A named operation, output or role handle, or the recorded operation type for a literal reference.
        graph_id: The model graph to rebind in, required with a literal op_id. A handle supplies both.
        op_id: The explicit operation id, scoped by graph_id. Missing ids fail closed.
        from_input: Match the contribution of an input such as ``"tool"`` or ``"profile"`` at this operation.
        source_role: Match this kernel role of the contributing parent, such as ``"cylinder.side"``.
        source: Alternatively, match a single input element reference, such as a profile edge.
        role: Its kernel role (``"box.top"``, ``"extrusion.end"``); ``ordinal`` says which when several share it.
        ordinal: Zero-based position. Omit to require a unique named match. Legacy keys default to zero.
        topo: For a face without a role: its position in the op's output (``"face_5"``); give a ``guard`` with it.
        occurrence: Which of the feature's *op* operations feeding the shape (0: the first).
        slot: The output of that operation (an operation that makes several solids has one per solid).
        piece: The chosen piece once the face has been split (in the order the split error lists them).
        follow: ``"identity"``; ``"derived"`` also follows into what the face generated.
        guard: ``(geometry type, (x, y, z), area[, normal])`` of the face when it was picked.
        digest: The operation's parameter digest, only when two operations share its name in the feature.
        naming: The naming version the reference was made under (1).

    Returns:
        ElementRef: The reference; resolve it with ``.one(shape)`` / ``.all(shape)`` / ``.resolve(shape)``.

    Examples:
        >>> top = scad.ref.face(op=stock.op_handler, role="box.top")
        >>> wall = scad.ref.face(op=cut.op_handler, from_input="tool", source_role="cylinder.side")
        >>> wall.one(part).get_area()
    """
    return _make("face", feature, op, op_id=op_id, graph_id=graph_id, from_input=from_input,
                 source_role=source_role, source=source, role=role, ordinal=ordinal, topo=topo, occurrence=occurrence, slot=slot,
                 piece=piece, follow=follow, guard=guard, digest=digest, naming=naming)


def edge(
    feature: Optional[str] = None,
    op: Optional[Operation] = None,
    *,
    op_id: Optional[str] = None,
    graph_id: Optional[str] = None,
    from_input: Optional[str] = None,
    source_role: Optional[str] = None,
    source: Optional[ElementRef] = None,
    role: Optional[str] = None,
    ordinal: Optional[int] = None,
    topo: Optional[str] = None,
    between: Optional[Tuple[Union[str, ElementRef], Union[str, ElementRef]]] = None,
    occurrence: int = 0,
    slot: Optional[int] = None,
    piece: Optional[int] = None,
    follow: Follow = "identity",
    guard: Optional[Guard] = None,
    digest: Optional[str] = None,
    naming: int = 1,
) -> ElementRef:
    """A reference to an edge: born in *feature* by *op*, or lying ``between`` two faces.

    An edge is best named by the two faces it lies between: the faces' history is recorded by every operation, so the
    edge is found again after booleans, blends and copies, and the name reads as what it is.  ``between`` holds two
    role names of faces made by *op* in *feature* (``("box.top", "box.front")``), or two face references (then
    *feature* and *op* may be left out).  The other arguments are :func:`face`'s (``guard`` size = length).

    Examples:
        >>> rim = scad.ref.edge("base", "make_box_rsolid", between=("box.top", "box.front"))
        >>> lip = scad.ref.edge(between=(scad.ref.face("base", "make_box_rsolid", role="box.top"),
        ...                              scad.ref.face("bore", "make_cylinder_rsolid", role="cylinder.side")))
        >>> rounded = scad.fillet_rsolid(part, scad.ref.edges(rim, lip), 1.0)
    """
    return _make("edge", feature or "", op or "", op_id=op_id, graph_id=graph_id, from_input=from_input,
                 source_role=source_role, source=source, role=role, ordinal=ordinal, topo=topo, between=between,
                 occurrence=occurrence, slot=slot, piece=piece, follow=follow, guard=guard, digest=digest, naming=naming)


def vertex(
    feature: str = "",
    op: Operation = "",
    *,
    op_id: Optional[str] = None,
    graph_id: Optional[str] = None,
    from_input: Optional[str] = None,
    source_role: Optional[str] = None,
    source: Optional[ElementRef] = None,
    role: Optional[str] = None,
    ordinal: Optional[int] = None,
    topo: Optional[str] = None,
    occurrence: int = 0,
    slot: Optional[int] = None,
    piece: Optional[int] = None,
    guard: Optional[Guard] = None,
    digest: Optional[str] = None,
    naming: int = 1,
) -> ElementRef:
    """A reference to a vertex born in *feature* by *op* (the arguments are :func:`face`'s)."""
    return _make("vertex", feature, op, op_id=op_id, graph_id=graph_id, from_input=from_input,
                 source_role=source_role, source=source, role=role, ordinal=ordinal, topo=topo, occurrence=occurrence, slot=slot,
                 piece=piece, guard=guard, digest=digest, naming=naming)


def solid(
    feature: str = "",
    op: Operation = "",
    *,
    op_id: Optional[str] = None,
    graph_id: Optional[str] = None,
    topo: str = "solid_0",
    occurrence: int = 0,
    slot: Optional[int] = None,
    piece: Optional[int] = None,
    guard: Optional[Guard] = None,
    digest: Optional[str] = None,
    naming: int = 1,
) -> ElementRef:
    """A solid (body) at an operation output. Use ``op=body.op_handler`` for a named producer.

    A solid has no kernel role: it is named by its position in the output of the operation that made it (``slot``: a
    cut that splits a body outputs its pieces in order, by centre then size) and checked by its ``guard``
    (``("SOLID", centre, volume)``).  Through later operations it is followed like a face: a fillet, a shell or a move
    continues it, a union merges it, a cut that splits it splits it (``piece`` then says which piece is meant).  Resolve
    it in a solid, or in the pieces of a split body (a list of solids).

    Examples:
        >>> left = scad.ref.solid("slot", "make_cut_rsolid_list", slot=0, guard=("SOLID", (-10.5, 0, 5), 1900))
        >>> left.one(pieces)            # the solid of the pieces it names
    """
    return _make("solid", feature, op, graph_id=graph_id, op_id=op_id, topo=topo, occurrence=occurrence, slot=slot, piece=piece, guard=guard,
                 digest=digest, naming=naming)


def of(entity: Any, shape: Any, *, follow: Follow = "identity", guard: bool = True) -> ElementRef:
    """Capture the birth of a face, edge, vertex or solid in recorded topology history.

    A picked hole wall can trace back to its cylinder tool. Use ``ref.face(op=cut.op_handler,
    from_input="tool", source_role="cylinder.side")`` to follow the cut when the tool changes.
    An explicit id on the producer anchors the reference in its model graph across rebuilds.
    An edge uses its incident faces when they identify it, and its own birth otherwise.

    Args:
        entity: The picked face, edge, vertex or solid.
        shape: A recorded shape (made inside a ``GraphSession`` or a notebook cell) it belongs to.
        follow: Stored in the reference (see :func:`face`).
        guard: Store the entity's geometric fingerprint (the default; needed for an entity without a kernel role).

    Returns:
        ElementRef: ``repr()`` is the code that makes the same reference.

    Raises:
        ValueError: *shape* was not recorded, or *entity* is not part of a recorded output upstream of it.
    """
    fingerprint = _er.guard_of(entity) if guard else None
    if type(entity).__name__ == "Edge" and follow == "identity":
        named = _edge_between(entity, shape, fingerprint)
        if named is not None:
            return named
    return _born(entity, shape, follow=follow, fingerprint=fingerprint)


def _born(entity: Any, shape: Any, *, follow: str = "identity", fingerprint: Any = None) -> ElementRef:
    """The reference of *entity* by its own birth (role, else position)."""
    node = _er._node_of(shape)
    anchor = _er.stable_anchor_of(entity, shape)
    kind = str(anchor["kind"]).lower()
    if kind not in _KINDS:
        raise ValueError(f"a reference names a face, an edge, a vertex or a solid, not a {kind}")
    shared = not anchor.get("op_id") and len(_cpp._native._stable_candidates(node, anchor)) > 1
    role = anchor.get("role") or None
    return ElementRef(
        kind=kind,
        feature=str(anchor["feature"]),
        op=str(anchor["op"]),
        role=role,
        op_id=anchor.get("op_id"),
        graph_id=anchor.get("graph_id"),
        ordinal=anchor["role_ordinal"] if role and anchor["role_ordinal"] >= 0 else None,
        topo=None if role else str(anchor["topo_id"]),
        occurrence=int(anchor.get("occurrence") or 0),
        slot=int(anchor.get("output_slot") or 0),
        follow=follow,
        guard=fingerprint,
        digest=(str(anchor.get("params_digest") or "") or None) if shared else None,
        naming=int(str(anchor.get("naming") or _er.NAMING_VERSION).rsplit("/", 1)[-1]),
    )


def _edge_between(edge_: Any, shape: Any, fingerprint: Any) -> Optional[ElementRef]:
    """*edge_* named by the two faces it lies between, if that names exactly it in *shape* (else ``None``)."""
    incident = []
    for item in edge_.get_incident_faces():
        if all(item != known for known in incident):
            incident.append(item)
    if len(incident) != 2:
        return None  # a seam, or an edge of a non-manifold shape
    try:
        a, b = (_born(item, shape) for item in incident)
    except ValueError:
        return None
    same = (a.graph_id, a.op_id, a.feature, a.op, a.occurrence, a.slot, a.digest, a.naming) == (
        b.graph_id, b.op_id, b.feature, b.op, b.occurrence, b.slot, b.digest, b.naming)
    if same and a.role and b.role and a.ordinal == b.ordinal == (None if a.op_id else 0):
        ref = ElementRef("edge", a.feature, a.op, between=(a.role, b.role), occurrence=a.occurrence, slot=a.slot,
                         digest=a.digest, naming=a.naming, guard=fingerprint, graph_id=a.graph_id, op_id=a.op_id)
    else:
        ref = ElementRef("edge", between=(a, b), guard=fingerprint)
    resolved = ref.resolve(shape)
    if resolved.status in ("ok", "merged") and len(resolved.entities) == 1 and resolved.entities[0] == edge_:
        return ref
    if resolved.status == "split":
        for index, candidate in enumerate(resolved.candidates):
            if candidate.entity == edge_:
                return dataclasses.replace(ref, piece=index)
    return None


def coerce(reference: Any) -> ElementRef:
    """An :class:`ElementRef` from a reference, its record (:meth:`ElementRef.to_dict`) or its code."""
    if isinstance(reference, ElementRef):
        return reference
    if isinstance(reference, Mapping):
        return ElementRef.from_dict(reference)
    if isinstance(reference, str):
        return parse(reference)
    raise TypeError(f"not a reference: {reference!r}")


def resolve(reference: Any, shape: Any) -> Resolution:
    """``coerce(reference).resolve(shape)``."""
    return coerce(reference).resolve(shape)


# ---- references as selections ---------------------------------------------------------------------------------------


def _flatten(refs: Sequence[Any]) -> list[ElementRef]:
    out: list[ElementRef] = []
    for item in refs:
        if isinstance(item, (list, tuple)):
            out.extend(coerce(r) for r in item)
        else:
            out.append(coerce(item))
    return out


def predicate(reference: Union[ElementRef, Mapping[str, Any], str], *, policy: ResolutionPolicy = DEFAULT_POLICY) -> Any:
    """A stable reference as a ``ql`` predicate (``scad.ql.ref``): keeps the entities it names in the scope.

    The query resolves each reference once against its input shape. A lost reference raises ``ElementRefError``.
    By default a split needs an explicit piece and a merge is accepted. The predicate preserves both the
    reference and any alternative policy on replay.

    Args:
        policy: The consuming query's split and merge rules, preserved on replay.
        reference: An :class:`ElementRef`, its record (``to_dict()``) or its code (``'scad.ref.face(...)'``).

    Returns:
        SerializablePredicate: Use it in ``where(...)`` of a selector resolved against one shape.

    Examples:
        >>> top = scad.ref.face("base", "make_box_rsolid", role="box.top")
        >>> scad.ql.faces().where(scad.ql.ref(top)).exactly(1).resolve(part)
    """
    record = coerce(reference).to_dict()
    if check_policy(policy) != DEFAULT_POLICY:
        # Acceptance belongs to the consuming query. Keep all default records byte-compatible.
        record = {"reference": record, "policy": policy.to_dict()}
    return _ql._ref(record)


def _selector(kind: str, refs: Sequence[ElementRef], policy: ResolutionPolicy) -> Any:
    if not refs:
        raise ValueError(f"name at least one {kind}")
    wrong = [r for r in refs if r.kind != kind]
    if wrong:
        raise ValueError(f"{kind}s(...) takes {kind} references; {wrong[0].code()} is a {wrong[0].kind}")
    factory = {"face": _ql.faces, "edge": _ql.edges, "vertex": _ql.vertices, "solid": _ql.solids}[kind]
    predicates = [predicate(r, policy=policy) for r in refs]
    return factory().where(predicates[0] if len(predicates) == 1 else _ql.or_(*predicates))


def faces(*refs: Union[ElementRef, Sequence[ElementRef]], policy: ResolutionPolicy = DEFAULT_POLICY) -> Any:
    """The selection of the faces the references name: ``ql.faces().where(ql.ref(r1) | ql.ref(r2) ...)``.

    Pass it where an operation takes faces, for example ``shell_rsolid(faces_to_remove=...)`` or
    ``apply_tag_rselection``. The operation resolves each reference against its input. A lost reference
    or a policy rejection raises ``ElementRefError``. The default accepts merges and requires a choice
    for splits. To take all fragments of a contact while refusing merges, pass
    ``policy=scad.ResolutionPolicy(split="all", merge="reject")``.

    Examples:
        >>> opening = scad.ref.faces(scad.ref.face("base", "make_box_rsolid", role="box.top"))
        >>> cup = scad.shell_rsolid(base, faces_to_remove=opening, thickness=1.0)
    """
    return _selector("face", _flatten(refs), policy)


def edges(*refs: Union[ElementRef, Sequence[ElementRef]], policy: ResolutionPolicy = DEFAULT_POLICY) -> Any:
    """The selection of the edges the references name (see :func:`faces`).

    Examples:
        >>> rims = scad.ref.edges(scad.ref.edge("base", "make_box_rsolid", topo="edge_1", guard=("LINE", (-20, 0, 10), 20)))
        >>> rounded = scad.fillet_rsolid(base, rims, 1.0)
    """
    return _selector("edge", _flatten(refs), policy)


def vertices(*refs: Union[ElementRef, Sequence[ElementRef]], policy: ResolutionPolicy = DEFAULT_POLICY) -> Any:
    """The selection of the vertices the references name (see :func:`faces`)."""
    return _selector("vertex", _flatten(refs), policy)


def solids(*refs: Union[ElementRef, Sequence[ElementRef]], policy: ResolutionPolicy = DEFAULT_POLICY) -> Any:
    """The selection of the solids the references name (see :func:`faces`)."""
    return _selector("solid", _flatten(refs), policy)


# ---- reading the spelling back --------------------------------------------------------------------------------------

_FACTORIES = {"face": "face", "edge": "edge", "vertex": "vertex", "solid": "solid"}
_SELECTIONS = {"faces": "face", "edges": "edge", "vertices": "vertex", "solids": "solid"}


def _call_name(node: ast.expr) -> Optional[str]:
    """``face`` for ``scad.ref.face`` / ``ref.face`` / ``face``."""
    if isinstance(node, ast.Attribute):
        owner = node.value
        if isinstance(owner, ast.Attribute) and owner.attr == "ref" or isinstance(owner, ast.Name) and owner.id == "ref":
            return node.attr
        return None
    if isinstance(node, ast.Name):
        return node.id
    return None


def _literal(node: ast.expr) -> Any:
    """A literal value; inside ``between=`` a face reference may stand for one."""
    if isinstance(node, ast.Call):
        return from_ast(node)
    if isinstance(node, (ast.Tuple, ast.List)):
        return tuple(_literal(item) for item in node.elts)
    return ast.literal_eval(node)


def from_ast(node: ast.expr) -> ElementRef:
    """The reference an expression spells (``scad.ref.face(...)``); ``ValueError`` for anything else."""
    if not isinstance(node, ast.Call):
        raise ValueError("not a reference: expected scad.ref.face(...), scad.ref.edge(...) or scad.ref.vertex(...)")
    kind = _FACTORIES.get(_call_name(node.func) or "")
    if kind is None or len(node.args) not in (0, 2):
        raise ValueError("not a reference: expected scad.ref.<face|edge|vertex>(feature, op, ...)")
    if any(kw.arg is None for kw in node.keywords):
        raise ValueError("a reference is written with literal values only")
    try:
        positional = [ast.literal_eval(arg) for arg in node.args]
        fields = {kw.arg: (_literal(kw.value) if kw.arg in ("between", "source") else ast.literal_eval(kw.value)) for kw in node.keywords}
    except (ValueError, TypeError, SyntaxError) as exc:
        raise ValueError("a reference is written with literal values only") from exc
    if len(fields) != len(node.keywords) or (positional and ("op" in fields or "feature" in fields)):
        raise ValueError("duplicate reference arguments")
    return ElementRef(kind, *positional, **fields)


def parse(text: str) -> ElementRef:
    """The reference spelled by *text* (what :meth:`ElementRef.code` writes)."""
    return from_ast(ast.parse(text.strip(), mode="eval").body)


def parse_selection(node: ast.expr) -> Tuple[str, list[ElementRef]]:
    """``(kind, references)`` of ``scad.ref.faces(...)`` / ``edges`` / ``vertices``; ``ValueError`` otherwise."""
    if not isinstance(node, ast.Call):
        raise ValueError("not a reference selection")
    kind = _SELECTIONS.get(_call_name(node.func) or "")
    if kind is None or node.keywords:
        raise ValueError("not a reference selection: expected scad.ref.faces(...) / edges(...) / vertices(...)")
    items: list[ast.expr] = []
    for arg in node.args:
        items.extend(arg.elts if isinstance(arg, (ast.List, ast.Tuple)) else [arg])
    refs = [from_ast(item) for item in items]
    if any(r.kind != kind for r in refs):
        raise ValueError(f"{kind}s(...) takes {kind} references only")
    return kind, refs


def selection_code(kind: str, refs: Sequence[ElementRef], prefix: str = "scad.ref") -> str:
    """The code of a selection: one reference on one line, several one per line."""
    plural = {"face": "faces", "edge": "edges", "vertex": "vertices", "solid": "solids"}[kind]
    if len(refs) == 1:
        return f"{prefix}.{plural}({refs[0].code(prefix)})"
    inner = "".join(f"\n    {r.code(prefix)}," for r in refs)
    return f"{prefix}.{plural}({inner}\n)"


# ---- the resolver ql.ref asks ---------------------------------------------------------------------------------------


IN_PIECES: contextvars.ContextVar[bool] = contextvars.ContextVar("scad_ref_in_pieces", default=False)
"""Set while an operation runs on the pieces of a split body one piece at a time (``simplecadapi._glue.pieces``)."""


def _resolve_record(scope: Any, record: Mapping[str, Any]) -> list:
    policy = DEFAULT_POLICY
    if "policy" in record or "reference" in record:
        if set(record) != {"reference", "policy"} or not isinstance(record["reference"], Mapping):
            raise ValueError("invalid reference query record")
        policy = ResolutionPolicy.from_dict(record["policy"])
        record = record["reference"]
    reference = ElementRef.from_dict(record)
    resolved = reference.resolve(scope)
    if IN_PIECES.get() and resolved.status == "lost" and resolved.reason in ("other_output", "not_in_target"):
        # The selector's cardinality is checked across the split body by the pieces adapter.
        return []
    return policy.select(resolved, piece=reference.piece)


_ql._set_reference_resolver(_resolve_record)

__all__ = [
    "NAMING",
    "Candidate",
    "ElementRef",
    "ElementRefError",
    "Follow",
    "Guard",
    "Kind",
    "Resolution",
    "ResolutionPolicy",
    "SupportPlane",
    "TopologyLineage",
    "coerce",
    "edge",
    "edges",
    "face",
    "faces",
    "from_ast",
    "of",
    "parse",
    "parse_selection",
    "predicate",
    "resolve",
    "selection_code",
    "solid",
    "solids",
    "vertex",
    "vertices",
]
