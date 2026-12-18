"""Prove that all world-space anchor points have the same additive displacement."""
from functools import lru_cache


def common_displacement(expressions, origins, other_uses):
    """Return axis coefficients per length parameter and the affected origin expressions."""
    if not origins:
        return {}, set()
    uses = {ref for origin in origins for ref in origin if ref is not None}

    @lru_cache(maxsize=None)
    def dependencies(ref):
        if ref is None:
            return frozenset()
        row = expressions[ref]
        if row.get("kind") == "var":
            return frozenset((ref,))
        return frozenset().union(*(dependencies(arg) for arg in row.get("args", ())))

    @lru_cache(maxsize=None)
    def coefficient(ref, variable):
        if variable not in dependencies(ref):
            return 0
        if ref == variable:
            return 1
        row = expressions[ref]
        op = row.get("op")
        if op == "neg":
            return -coefficient(row["args"][0], variable)
        if op in ("add", "sub"):
            left, right = (coefficient(arg, variable) for arg in row["args"])
            return left + right if op == "add" else left - right
        raise ValueError("The origin does not depend additively on the variable")

    try:
        candidates = set().union(*(dependencies(ref) for ref in origins[0]))
        translation = {}
        for variable in sorted(candidates):
            unit = expressions[variable].get("unit")
            if (unit.get("symbol") if isinstance(unit, dict) else unit) != "mm":
                continue
            try:
                # A local distance may subtract two coordinates sharing the datum.
                if any(coefficient(ref, variable) != 0 for ref in other_uses):
                    continue
                gains = [tuple(coefficient(ref, variable) for ref in origin) for origin in origins]
            except ValueError:
                continue
            if any(gains[0]) and all(gain == gains[0] for gain in gains[1:]):
                translation[variable] = gains[0]
    except KeyError:
        return {}, set()

    if not translation:
        return {}, set()
    local_refs = set()
    pending = list(uses)
    while pending:
        ref = pending.pop()
        if ref not in local_refs and not dependencies(ref).isdisjoint(translation):
            local_refs.add(ref)
            pending.extend(expressions[ref].get("args", ()))
    return translation, local_refs
