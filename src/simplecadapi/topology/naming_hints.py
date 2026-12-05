"""Disambiguation hints for stable references: what the history anchor alone cannot tell apart.

A stable anchor (:func:`simplecadapi.topology.element_ref.stable_anchor_of`) names a face by where it was born:
feature, op, occurrence among same-key ancestors, kernel role and an ordinal among the entities with that role.  On
real models that leaves several classes of references ambiguous or silently re-targetable (measured on a 120-case
corpus of edited notebooks, see ``design-docs/persistent-naming-hints.md``):

* copies: a mirrored / patterned / translated copy and its original descend from one birth -> ``split``;
* loops: operations made by one line of code in a loop share (feature, op, occurrence); after a count change the
  reference silently moves to a neighbouring instance;
* splits: ``trace_to_birth`` stops at a split and names the piece by position (``topo``), which shifts when anything
  upstream changes;
* ordinals: a multi-entity role (extrusion sides, fillet patches) is named by an ordinal that follows a list whose
  order or length can change.

The hints are plain JSON stored next to the anchor in :class:`simplecadapi.ref.ElementRef` (``hints=``).  Resolution
(:func:`resolve_with_hints`) keeps the anchor and the recorded history as the source of truth and only adds:

1. **sibling key** -- the call (its code text) and the rank among the nodes made by that call; when the number of
   siblings changed, only a sibling with unchanged own parameters may stand in, else the instance is matched by
   position within half the old instance spacing, else the reference is lost (never a neighbour);
2. **execution alignment + path replay** -- every copy / repeated operation on the face's path is stored as an
   execution index (stable key, call, rank, count, own digest); on resolve each is aligned to the new execution and
   a candidate must have passed through exactly those operations (an original never stands for its mirror, a removed
   instance never for its neighbour);
3. **deep anchor** -- for a positional anchor, the role-named birth reached by following single-parent history
   through splits;
4. **ordinal checks** -- an ordinal is trusted only when the role's entity count is unchanged; otherwise (or when
   the neighbourhood of another same-role face matches strictly better) the face is chosen by neighbourhood, axis
   ranks and a guarded nearest match with a uniqueness margin;
5. **context** -- generic names (feature, op, role) of the neighbouring faces and the path's branch markers, used to
   tell pieces of a split apart (generic naming, Capoyleas et al. 1996; Kripac 1997);
6. **repair** -- only when history says nothing (anchor missing, no history): same generic name, agreeing context,
   unique.  A face that history reports deleted or replaced stays lost.

Every step either narrows to exactly one face or reports ``lost`` / ``split``: nothing is chosen silently.
"""

from __future__ import annotations

import collections
import hashlib
import json
import math
from typing import Any, Dict, List, Optional, Sequence, Tuple

from .._cpp import _native
from . import element_ref as er

HINTS_VERSION = 1
REMOVED, CHANGED = "<removed>", "<changed>"

_COPY_OPS = ("mirror", "translate", "rotate", "pattern", "transform", "scale")

_IDENTITY_PREFIXES = ("apply_tag", "make_select", "select_")


# ---- plain helpers ----------------------------------------------------------------------------------------------------


def _plain(value: Any) -> Any:
    if isinstance(value, bool) or value is None or isinstance(value, str):
        return value
    if isinstance(value, (int, float)):
        return round(float(value), 6)
    if isinstance(value, (list, tuple)):
        return [_plain(v) for v in value]
    if isinstance(value, dict):
        return {str(k): _plain(v) for k, v in sorted(value.items(), key=lambda kv: str(kv[0]))}
    return "<obj>"


def param_digest(node: Any) -> str:
    """Digest of the node's own parameters (plain data only), stable across runs."""
    try:
        data = json.dumps(_plain(dict(node.params)), sort_keys=True)
    except Exception:  # noqa: BLE001 - a node without readable params has the empty digest
        data = ""
    return hashlib.sha1(data.encode()).hexdigest()[:16]


def call_identity(node: Any) -> str:
    """The call that made the node: a short hash of its code text (stable while that line is unchanged), else of the
    call-site id."""
    try:
        source = node.source or {}
        text = " ".join(str(source.get("call_text") or "").split()) or str(source.get("callsite_id") or "")
    except Exception:  # noqa: BLE001
        text = ""
    return hashlib.sha1(text.encode()).hexdigest()[:12] if text else ""


def _counter(node_id: str) -> int:
    tail = node_id.rsplit("_", 1)[-1]
    try:
        return int(tail, 16)
    except ValueError:
        return 0


def _dist(a: Sequence[float], b: Sequence[float]) -> float:
    return math.dist(a, b)


def _jaccard(a: collections.Counter, b: collections.Counter) -> float:
    inter = sum((a & b).values())
    union = sum((a | b).values())
    return inter / union if union else 1.0


def _lcs_ratio(a: Sequence, b: Sequence) -> float:
    if not a and not b:
        return 1.0
    dp = [[0] * (len(b) + 1) for _ in range(len(a) + 1)]
    for i, x in enumerate(a):
        for j, y in enumerate(b):
            dp[i + 1][j + 1] = dp[i][j] + 1 if x == y else max(dp[i][j + 1], dp[i + 1][j])
    return 2.0 * dp[len(a)][len(b)] / (len(a) + len(b))


def _kind_is(ref: Any, kind: str) -> bool:
    return str(getattr(ref, "kind", "")).upper().endswith(kind)


# ---- the shape's faces and their history ----------------------------------------------------------------------------


class FaceContext:
    """The faces of one recorded shape, with geometry, adjacency and history signals (computed lazily, cached)."""

    def __init__(self, shape: Any):
        from .. import ql

        self.shape = shape
        self.node = er._node_of(shape)
        self.faces = list(ql.faces().resolve(shape))
        self.index = {face: i for i, face in enumerate(self.faces)}
        self.records = []
        for face in self.faces:
            c = face.get_center()
            record = {"type": face._geom_type(), "center": (c.x, c.y, c.z), "area": float(face.get_area()), "normal": None}
            try:
                n = face.get_normal_at()
                record["normal"] = (n.x, n.y, n.z)
            except Exception:  # noqa: BLE001 - a face without a normal at its centre (a cone apex)
                pass
            self.records.append(record)
        edge_faces: Dict[Any, set] = {}
        for i, face in enumerate(self.faces):
            for edge in ql.edges().resolve(face):
                edge_faces.setdefault(edge, set()).add(i)
        self.adjacent: List[set] = [set() for _ in self.faces]
        for members in edge_faces.values():
            for i in members:
                self.adjacent[i] |= members - {i}
        self.by_topo = {}
        for i, face in enumerate(self.faces):
            ref = face.get_metadata("topo_ref", None)
            if ref:
                self.by_topo[ref["topo_id"]] = i
        self.nodes = self._upstream(self.node)
        self.slot = int((shape.get_metadata("graph", None) or {}).get("output_slot", 0))
        self._entries: Dict[str, Dict[Tuple[int, str], list]] = {}
        self._keys: Dict[str, tuple] = {}
        self._sibling: Dict[str, tuple] = {}
        self._births: Dict[int, Optional[tuple]] = {}
        self._hops: Dict[int, list] = {}

    @staticmethod
    def _upstream(node: Any) -> Dict[str, Any]:
        seen: Dict[str, Any] = {}
        stack = [node]
        while stack:
            n = stack.pop()
            if n.node_id in seen:
                continue
            seen[n.node_id] = n
            stack.extend(list(n.inputs))
        return seen

    # -- graph
    def key(self, node_id: str) -> tuple:
        if node_id not in self._keys:
            try:
                self._keys[node_id] = tuple(_native._stable_node_key(self.nodes[node_id]))
            except Exception:  # noqa: BLE001
                self._keys[node_id] = (node_id,)
        return self._keys[node_id]

    def sibling_info(self, node_id: str) -> tuple:
        """(call, rank, count, own digest, digest unique) of a node among the nodes sharing its key and call."""
        if node_id not in self._sibling:
            node = self.nodes[node_id]
            call = call_identity(node)
            key = self.key(node_id)
            group = sorted((n for n in self.nodes.values() if n.op == node.op and self.key(n.node_id) == key
                            and call_identity(n) == call), key=lambda n: _counter(n.node_id))
            ids = [n.node_id for n in group]
            digest = param_digest(node)
            unique = sum(1 for n in group if param_digest(n) == digest) == 1
            self._sibling[node_id] = (call, ids.index(node_id), len(ids), digest, unique)
        return self._sibling[node_id]

    def execution_index(self, node_id: str) -> list:
        """EI = (stable key, op, call, rank, count, own digest, digest unique): the dynamic operation's identity."""
        call, rank, count, digest, unique = self.sibling_info(node_id)
        return [list(self.key(node_id)), self.nodes[node_id].op, call, rank, count, digest, unique]

    def align(self, ei: Sequence) -> str:
        """The node of this execution an execution index names: its node id, REMOVED or CHANGED."""
        key, op, call, rank, count, digest, unique = ei
        key = tuple(key)
        group = [n for n in self.nodes.values() if n.op == op and self.key(n.node_id) == key and call_identity(n) == call]
        if not group:  # the line was edited: the operation's stable key alone
            group = [n for n in self.nodes.values() if n.op == op and self.key(n.node_id) == key]
        if not group:
            return REMOVED
        group.sort(key=lambda n: _counter(n.node_id))
        if unique:
            hit = [n for n in group if self.sibling_info(n.node_id)[3] == digest]
            if len(hit) == 1:
                return hit[0].node_id
        if len(group) == count:
            return group[rank].node_id
        return CHANGED

    def _output_entries(self, node_id: str) -> Dict[Tuple[int, str], list]:
        if node_id not in self._entries:
            table: Dict[Tuple[int, str], list] = collections.defaultdict(list)
            delta = self.nodes[node_id].topo_delta
            if delta is not None:
                for entry in delta.entries:
                    if entry.ref.node_id == node_id:
                        table[(entry.ref.output_slot, entry.ref.topo_id)].append(entry)
            self._entries[node_id] = table
        return self._entries[node_id]

    # -- per face
    def hops(self, i: int) -> list:
        """Backward trace of face *i* through single-parent face history (crosses splits), newest first."""
        if i in self._hops:
            return self._hops[i]
        ref = self.faces[i].get_metadata("topo_ref", None) or {}
        hops: list = []
        current = (ref.get("node_id"), int(ref.get("output_slot", 0)), ref.get("topo_id"))
        for _ in range(400):
            node_id, slot, topo_id = current
            node = self.nodes.get(node_id)
            if node is None:
                break
            entries = [e for e in self._output_entries(node_id).get((slot, topo_id), []) if _kind_is(e.ref, "FACE")]
            if not entries:
                if node.op.startswith(_IDENTITY_PREFIXES) and node.inputs:
                    current = (node.inputs[0].node_id, 0, topo_id)
                    continue
                hops.append((self.key(node_id), node.op, "", "born", node_id, slot, topo_id))
                break
            events, roles, parents = set(), set(), set()
            for entry in entries:
                events.add(str(entry.event).rsplit(".", 1)[-1].lower())
                roles.add(entry.origin_role or "")
                for parent in entry.parent_refs:
                    if _kind_is(parent, "FACE") and parent.node_id != node_id:
                        parents.add((parent.node_id, parent.output_slot, parent.topo_id))
            event = "+".join(sorted(events))
            hops.append((self.key(node_id), node.op, "+".join(sorted(roles)), event, node_id, slot, topo_id))
            if len(parents) != 1 or "generated" in events:
                break
            current = next(iter(parents))
        self._hops[i] = hops
        return hops

    def path(self, i: int) -> list:
        """Branch markers on the face's path: copy ops and boolean operand roles."""
        out = []
        for key, op, role, _event, *_ in self.hops(i):
            if any(c in op for c in _COPY_OPS) or role in ("tool", "body"):
                out.append([list(key), op, role])
        return out

    def replay(self, i: int) -> list:
        """The execution indices on the face's path that tell its instance apart: copy ops and repeated calls."""
        out = []
        for _key, op, _role, event, node_id, *_ in self.hops(i):
            if event == "born" or node_id not in self.nodes:
                continue
            ei = self.execution_index(node_id)
            copy = any(c in op for c in _COPY_OPS)
            if copy or ei[4] > 1:
                out.append({"ei": ei, "copy": copy})
        return out

    def path_nodes(self, i: int) -> Tuple[set, set]:
        """(every node on the face's path, the copy-op nodes on it)."""
        nodes = {h[4] for h in self.hops(i) if h[3] != "born"}
        copies = {h[4] for h in self.hops(i) if h[3] != "born" and any(c in h[1] for c in _COPY_OPS)}
        return nodes, copies

    def birth(self, i: int) -> Optional[tuple]:
        if i not in self._births:
            try:
                a = er.stable_anchor_of(self.faces[i], self.shape)
                role = a.get("role") or "topo"
                self._births[i] = (a["feature"], a["op"], int(a["occurrence"]), role)
            except Exception:  # noqa: BLE001
                self._births[i] = None
        return self._births[i]

    def context(self, i: int) -> collections.Counter:
        return collections.Counter(json.dumps(self.birth(j)) for j in self.adjacent[i])

    def ranks(self, i: int, pool: Sequence[int]) -> list:
        out = []
        for axis in range(3):
            values = sorted({round(self.records[j]["center"][axis], 3) for j in pool})
            out.append(values.index(round(self.records[i]["center"][axis], 3)))
        return out + [len(pool)]

    def spacing(self, i: int, pool: Sequence[int]) -> Optional[float]:
        kind = self.records[i]["type"]
        ds = [_dist(self.records[i]["center"], self.records[j]["center"]) for j in set(pool)
              if j != i and self.records[j]["type"] == kind]
        ds = [d for d in ds if d > 1e-6]
        return min(ds) if ds else None

    # -- the resolver's primitives
    def siblings(self, anchor: dict) -> List[Any]:
        return [self.nodes[i] for i in _native._stable_candidates(self.node, anchor) if i in self.nodes]

    def resolve_raw(self, raw: dict) -> Tuple[str, List[int], Optional[str]]:
        data = _native._resolve_by_history(self.node, raw, self.slot, "identity")
        ids = [self.by_topo[t["topo_id"]] for t in data["targets"] if t["topo_id"] in self.by_topo]
        return data["status"], ids, data.get("reason")

    def role_pool(self, node: Any, anchor: dict) -> List[int]:
        pool: List[int] = []
        for raw in _native._anchors_for_role(node, anchor["role"]):
            pool.extend(self.resolve_raw(dict(raw))[1])
        return sorted(set(pool))


_CONTEXTS: List[FaceContext] = []
_CONTEXT_CACHE = 4


def context_for(shape: Any) -> FaceContext:
    """The FaceContext of *shape*, reused for the last few shapes (picking or resolving many faces of one part)."""
    for ctx in _CONTEXTS:
        if ctx.shape is shape:
            return ctx
    ctx = FaceContext(shape)
    _CONTEXTS.insert(0, ctx)
    del _CONTEXTS[_CONTEXT_CACHE:]
    return ctx


def _raw_for(node: Any, anchor: dict) -> Optional[dict]:
    if anchor.get("role"):
        found = list(_native._anchors_for_role(node, anchor["role"]))
        k = int(anchor.get("role_ordinal") or 0)
        return dict(found[k]) if k < len(found) else None
    return {"node_id": node.node_id, "output_slot": int(anchor.get("output_slot") or 0), "kind": anchor["kind"],
            "topo_id": anchor["topo_id"]}


# ---- making hints -----------------------------------------------------------------------------------------------------


def _anchor_hints(ctx: FaceContext, i: int, anchor: dict) -> Optional[dict]:
    siblings = ctx.siblings(anchor)
    found = None
    pool: List[int] = []
    for node in siblings:
        raw = _raw_for(node, anchor)
        if raw is None:
            continue
        ids = ctx.resolve_raw(raw)[1]
        pool.extend(ids)
        if i in ids and found is None:
            found = (node, ids)
    if found is None:
        return None
    node, ids = found
    call = call_identity(node)
    same = sorted((n for n in siblings if call_identity(n) == call), key=lambda n: _counter(n.node_id))
    role_count = len(list(_native._anchors_for_role(node, anchor["role"]))) if anchor.get("role") else None
    digest = param_digest(node)
    out = {
        "anchor": dict(anchor),
        "sib": {"call": call, "rank": [n.node_id for n in same].index(node.node_id), "count": len(same),
                "digest": digest, "nsibs": len(siblings), "role_count": role_count,
                "digest_unique": sum(1 for n in (same or siblings) if param_digest(n) == digest) == 1},
        "pieces_rank": ctx.ranks(i, ids) if len(ids) > 1 else None,
        "inst_spacing": ctx.spacing(i, pool),
    }
    if role_count and role_count > 1:
        role_pool = [j for j in ctx.role_pool(node, anchor) if ctx.records[j]["type"] == ctx.records[i]["type"]]
        out["role_spacing"] = ctx.spacing(i, role_pool)
        out["role_rank"] = ctx.ranks(i, role_pool) if i in role_pool and len(role_pool) > 1 else None
    return out


def compute_hints(entity: Any, shape: Any, ctx: Optional[FaceContext] = None) -> Optional[dict]:
    """The hints of a picked face of *shape* (``None`` for other kinds: edges keep ``between=`` naming)."""
    if type(entity).__name__ != "Face":
        return None
    ctx = ctx or context_for(shape)
    i = ctx.index.get(entity)
    if i is None:
        return None
    anchor = er.stable_anchor_of(entity, shape)
    record = ctx.records[i]
    hints: Dict[str, Any] = {
        "v": HINTS_VERSION,
        "guard": {"type": record["type"], "center": list(record["center"]), "area": record["area"],
                  "normal": list(record["normal"]) if record["normal"] else None},
        "birth": list(ctx.birth(i) or []),
        "context": dict(ctx.context(i)),
        "path": ctx.path(i),
        "replay": ctx.replay(i),
        "primary": _anchor_hints(ctx, i, anchor),
    }
    if hints["replay"]:
        pool: List[int] = []
        for node in ctx.siblings(anchor):
            raw = _raw_for(node, anchor)
            if raw is not None:
                pool.extend(ctx.resolve_raw(raw)[1])
        hints["marker_spacing"] = ctx.spacing(i, pool)
    if not anchor.get("role"):
        hops = ctx.hops(i)
        if hops:
            node_id, slot, topo_id = hops[-1][4:7]
            try:
                deep = dict(_native._stable_anchor(ctx.node, {"node_id": node_id, "output_slot": slot,
                                                              "kind": "face", "topo_id": topo_id}))
            except Exception:  # noqa: BLE001
                deep = None
            if deep and deep.get("role"):
                hints["deep"] = _anchor_hints(ctx, i, deep)
    return _rounded(json.loads(json.dumps(hints)))  # plain JSON (tuples -> lists), short numbers


def _rounded(value: Any) -> Any:
    if isinstance(value, float):
        return float(f"{value:.6g}")
    if isinstance(value, list):
        return [_rounded(v) for v in value]
    if isinstance(value, dict):
        return {k: _rounded(v) for k, v in value.items()}
    return value


def needs_hints(hints: Optional[dict]) -> bool:
    """Whether the anchor alone has a known ambiguity class for this face (else the hints are left out, so a plain
    reference stays short): copies or repeated calls on its path, same-key sibling operations, a multi-entity role
    named by ordinal, a positional anchor, or an anchor that already resolves to several pieces."""
    if not hints:
        return False
    primary = hints.get("primary") or {}
    sib = primary.get("sib") or {}
    anchor = primary.get("anchor") or {}
    return bool(hints.get("replay") or hints.get("deep") or not primary or sib.get("nsibs", 1) > 1
                or (sib.get("role_count") or 0) > 1 or not anchor.get("role")
                or primary.get("pieces_rank"))  # the anchor already names several pieces where it was picked


# ---- resolving --------------------------------------------------------------------------------------------------------


class _Resolver:
    def __init__(self, hints: dict, ctx: FaceContext):
        self.h = hints
        self.ctx = ctx
        self.guard = hints["guard"]
        self.context = collections.Counter(hints.get("context") or {})
        self.steps = hints.get("replay") or []

    def keep_markers(self, ids: Sequence[int]) -> List[int]:
        """Path replay: keep the faces whose history passes through exactly the aligned replay operations."""
        if not self.steps:
            return [j for j in ids if not self.ctx.path_nodes(j)[1]]  # an original is not one of its copies
        known, changed = set(), 0
        for step in self.steps:
            target = self.ctx.align(step["ei"])
            if target == REMOVED:
                return []
            if target == CHANGED:
                changed += 1
            else:
                known.add(target)
        n_copies = sum(1 for s in self.steps if s["copy"])
        out = []
        for j in ids:
            nodes, copies = self.ctx.path_nodes(j)
            if not known <= nodes or len(copies - known) > changed:
                continue
            if not changed and len(copies) != n_copies:
                continue
            out.append(j)
        if changed and out:  # an instance whose count changed: spatial gating at half the old spacing
            status, picked = self.instance_match(out, self.h.get("marker_spacing") or (self.h.get("primary") or {}).get("inst_spacing"))
            return picked
        return out

    def jac(self, j: int) -> float:
        return _jaccard(self.context, collections.Counter(self.ctx.context(j)))

    def same_type(self, ids: Sequence[int]) -> List[int]:
        return [j for j in ids if self.ctx.records[j]["type"] == self.guard["type"]]

    def nearest(self, ids: Sequence[int]) -> List[Tuple[float, int]]:
        return sorted((_dist(self.ctx.records[j]["center"], self.guard["center"]), j) for j in set(ids))

    # -- steps
    def locate(self, anchor: dict, sib: Optional[dict]):
        siblings = self.ctx.siblings(anchor)
        if not siblings:
            return "gap", None
        if not sib:
            same = siblings if len(siblings) == 1 else [n for n in siblings if param_digest(n) == anchor.get("params_digest")]
            return ("node", same[0]) if len(same) == 1 else ("gap", None)
        if len(siblings) == 1 and sib["nsibs"] == 1:
            return "node", siblings[0]
        same = sorted((n for n in siblings if call_identity(n) == sib["call"]), key=lambda n: _counter(n.node_id))
        group = same or siblings
        by_digest = [n for n in group if param_digest(n) == sib["digest"]]
        trusted = sib.get("digest_unique", True)
        if trusted and len(by_digest) == 1:  # unchanged own parameters: the instance, whatever its order
            return "node", by_digest[0]
        if same and len(same) == sib["count"]:
            return "node", same[sib["rank"]]
        return "instances", group

    def instance_match(self, pool: Sequence[int], spacing: Optional[float]):
        if not pool or not spacing:
            return "deleted", []
        scored = self.nearest(self.same_type(pool))
        if scored and scored[0][0] < 0.5 * spacing and (len(scored) == 1 or scored[1][0] > scored[0][0]):
            return "pick", [scored[0][1]]
        return "deleted", []

    def ordinal_shift(self, raws: Sequence[dict], spacing: Optional[float]):
        pool: List[int] = []
        for raw in raws:
            pool.extend(self.ctx.resolve_raw(dict(raw))[1])
        scored = []
        for j in self.keep_markers(sorted(set(pool))):
            r = self.ctx.records[j]
            if r["type"] != self.guard["type"]:
                continue
            if self.guard["type"] == "PLANE" and r["normal"] and self.guard["normal"]:
                if sum(a * b for a, b in zip(r["normal"], self.guard["normal"])) < 0.999:
                    continue
            size = abs(math.log(max(r["area"], 1e-9) / max(self.guard["area"], 1e-9)))
            scored.append((_dist(r["center"], self.guard["center"]) + 10.0 * size, j))
        scored.sort()
        if not scored:
            return "deleted", []
        best_d, best = scored[0]
        if spacing and best_d >= 0.5 * spacing:
            return "deleted", []
        if self.jac(best) < 0.5:
            return "lost", []
        if len(scored) == 1 or scored[1][0] > 2.0 * best_d + 1e-6:
            return "pick", [best]
        return "lost", []

    def role_context(self, node: Any, anchor: dict, ids: List[int], info: dict) -> List[int]:
        pool = self.same_type(self.keep_markers(self.ctx.role_pool(node, anchor)))
        if ids[0] not in pool or len(pool) < 2:
            return ids
        jac = {j: self.jac(j) for j in pool}
        best = max(jac.values())
        if jac[ids[0]] >= best - 1e-9:
            want = info.get("role_rank")
            tied = [j for j in pool if jac[j] >= best - 1e-9]
            if want and len(tied) > 1 and len(pool) == want[3] and self.ctx.ranks(ids[0], pool)[:3] != want[:3]:
                hit = [j for j in tied if self.ctx.ranks(j, pool)[:3] == want[:3]]
                if len(hit) == 1:
                    return hit
            return ids
        if jac[ids[0]] >= 0.5 or best < 0.8:
            return ids  # the ordinal's face still looks like the referenced one: neighbourhoods drift under edits
        top = [j for j in pool if jac[j] >= best - 1e-9]
        return top if len(top) == 1 else ids

    def disambiguate(self, ids: List[int], pieces_rank: Optional[list]) -> List[int]:
        if len(ids) <= 1:
            return ids
        path = self.h.get("path") or []
        scored = [(_lcs_ratio([json.dumps(p) for p in path], [json.dumps(p) for p in self.ctx.path(j)]), j) for j in ids]
        best = max(s for s, _ in scored)
        ids = [j for s, j in scored if s == best]
        if len(ids) == 1:
            return ids
        scored = [(self.jac(j), j) for j in ids]
        best = max(s for s, _ in scored)
        top = [j for s, j in scored if s >= best - 1e-9]
        if len(top) < len(ids):
            ids = top
            if len(ids) == 1:
                return ids
        if pieces_rank and len(ids) == pieces_rank[3]:
            hit = [j for j in ids if self.ctx.ranks(j, ids)[:3] == pieces_rank[:3]]
            if len(hit) == 1:
                return hit
        return ids

    def through(self, info: dict):
        anchor, sib = info["anchor"], info.get("sib")
        what, found = self.locate(anchor, sib)
        if what == "gap":
            return "gap", []
        if what == "instances":
            pool: List[int] = []
            for node in found:
                raw = _raw_for(node, anchor)
                if raw is not None:
                    pool.extend(self.ctx.resolve_raw(raw)[1])
            pool = self.keep_markers(sorted(set(pool))) or pool
            return self.instance_match(pool, info.get("inst_spacing"))
        node = found
        role_count = (sib or {}).get("role_count")
        if anchor.get("role") and role_count and role_count > 1:
            now = list(_native._anchors_for_role(node, anchor["role"]))
            if len(now) != role_count:
                return self.ordinal_shift(now, info.get("role_spacing"))
        raw = _raw_for(node, anchor)
        if raw is None:
            return "gap", []
        status, ids, reason = self.ctx.resolve_raw(raw)
        if status == "lost":
            return ("gap", []) if reason in ("no_history", "not_downstream", "anchor_missing") else ("deleted", [])
        if role_count and role_count > 1 and len(ids) == 1:
            ids = self.role_context(node, anchor, ids, info)
        kept = self.keep_markers(ids)
        if not kept:
            return self.instance_match(ids, self.h.get("marker_spacing"))
        ids = self.disambiguate(kept, info.get("pieces_rank")) if len(kept) > 1 else kept
        if len(ids) == 1 and not anchor.get("role"):
            ids = self.verify_positional(ids)
            if not ids:
                return "lost", []
        if len(ids) == 1:
            return ("pick", ids) if self.ctx.records[ids[0]]["type"] == self.guard["type"] else ("lost", [])
        return "split", ids

    def verify_positional(self, ids: List[int]) -> List[int]:
        """A face named by its position in an operation's output: keep it unless another face born at that
        operation fits the neighbourhood and fingerprint strictly better (then take it if unique, else lost)."""
        birth = self.h.get("birth")
        pool = self.same_type([j for j in range(len(self.ctx.faces)) if list(self.ctx.birth(j) or []) == birth])
        pool = [j for j in pool if len(self.ctx.path_nodes(j)[1]) == sum(1 for s in self.steps if s["copy"])]
        if ids[0] not in pool or len(pool) < 2:
            return ids

        def score(j):
            r = self.ctx.records[j]
            facing = True
            if self.guard["type"] == "PLANE" and r["normal"] and self.guard["normal"]:
                facing = sum(a * b for a, b in zip(r["normal"], self.guard["normal"])) > 0.999
            return (self.jac(j), facing, -_dist(r["center"], self.guard["center"]))

        ranked = sorted(pool, key=score, reverse=True)
        best = ranked[0]
        if best == ids[0]:
            return ids
        sb, sp = score(best), score(ids[0])
        if sb[0] > sp[0] + 1e-9 or (sb[0] >= sp[0] - 1e-9 and sb[1] and not sp[1]):
            return [best] if score(ranked[1])[:2] < sb[:2] else []
        return ids

    def repair(self):
        birth = self.h.get("birth")
        ids = [j for j in range(len(self.ctx.faces))
               if list(self.ctx.birth(j) or []) == birth and self.ctx.records[j]["type"] == self.guard["type"]]
        ids = [j for j in ids if self.jac(j) >= 0.5]
        ids = self.keep_markers(ids)
        if len(ids) > 1:
            ids = self.disambiguate(ids, (self.h.get("primary") or {}).get("pieces_rank"))
        return ("repaired", ids) if len(ids) == 1 else ("lost", [])

    def run(self):
        attempts = [x for x in (self.h.get("deep"), self.h.get("primary")) if x]
        last = "lost"
        for info in attempts:
            status, ids = self.through(info)
            if status in ("pick", "split"):
                return status, ids
            if status == "deleted":
                return "deleted", []
            last = status
        if last == "gap":
            return self.repair()
        return "lost", []


def resolve_with_hints(anchor: dict, hints: dict, shape: Any, ctx: Optional[FaceContext] = None) -> er.Resolution:
    """Resolve a face reference with its hints: a :class:`Resolution` (``ok`` / ``split`` / ``lost``), like
    :func:`simplecadapi.topology.element_ref.resolve`; a repaired one says ``reason="repaired"``."""
    ctx = ctx or context_for(shape)
    if not hints.get("primary"):
        hints = dict(hints, primary={"anchor": dict(anchor)})
    status, ids = _Resolver(hints, ctx).run()
    entities = [ctx.faces[j] for j in ids]
    candidates = [er._candidate(e, str((e.get_metadata("topo_ref", None) or {}).get("topo_id", ""))) for e in entities]
    if status in ("pick", "repaired"):
        return er.Resolution("ok", entities, [], [], None, "repaired" if status == "repaired" else None, [],
                             er._bodies_of(shape, entities))
    if status == "split":
        return er.Resolution("split", entities, [], [], None, None, er._geometric_order(candidates),
                             er._bodies_of(shape, entities))
    guard = {"kind": "face", "geom_type": hints["guard"]["type"], "center": hints["guard"]["center"],
             "size": hints["guard"]["area"]}
    lookalikes = er._ranked_lookalikes(shape, guard, "face")
    return er.Resolution("lost", [], [], [], None, "deleted" if status == "deleted" else "unresolved", lookalikes, [])
