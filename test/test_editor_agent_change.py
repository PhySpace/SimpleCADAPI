"""What an agent's cell commands changed, said to the page once it has run (``agent.changed``)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from simplecadapi.editor.server import WorkspaceState, _read_names
from simplecadapi.editor.templates import create_notebook

PARAMS_OLD = '# ---- params ----\ncorner_r = scad.var(name="corner_r", default=2.0, unit="mm")\nhole_d = scad.var(name="hole_d", default=6.0, unit="mm")\n'
PARAMS_NEW = PARAMS_OLD.replace("default=2.0", "default=5.0")
BLANK = "# ---- feature: blank (build) ----\nblank = scad.make_box_rsolid(width=40.0, height=20.0, depth=10.0, bottom_face_center=(0.0, 0.0, 0.0))\nblank = scad.fillet_rsolid(solid=blank, edges=[], radius=float(corner_r))\n"
HOLE = "# ---- feature: hole (subtract) ----\nblock = scad.cut_rsolid(blank, scad.make_cylinder_rsolid(radius=float(hole_d) / 2.0, height=12.0, bottom_face_center=(0.0, 0.0, -1.0)))\n"


def _state(tmp_path: Path) -> tuple[WorkspaceState, list[dict[str, Any]]]:
    path = create_notebook(tmp_path, "block", "part")
    state = WorkspaceState(tmp_path, path)
    sent: list[dict[str, Any]] = []
    state.emit = sent.append  # type: ignore[method-assign]
    return state, sent


def test_a_changed_number_names_the_steps_that_read_it(tmp_path: Path) -> None:
    state, sent = _state(tmp_path)
    state.cells = [{"id": "p", "code": PARAMS_NEW}, {"id": "a", "code": BLANK}, {"id": "b", "code": HOLE}]
    state._agent_pending = {"p": PARAMS_OLD}
    state._announce_agent_change()
    assert sent == [
        {
            "type": "agent.changed",
            "cells": ["p", "a"],  # the hole reads hole_d, which did not change
            "numbers": [{"name": "corner_r", "label": "", "unit": "mm", "from": 2.0, "to": 5.0}],
        }
    ]
    assert state._agent_pending == {}
    state._announce_agent_change()  # nothing waits: nothing is said
    assert len(sent) == 1


def test_written_steps_are_named_and_a_deleted_one_is_not(tmp_path: Path) -> None:
    state, sent = _state(tmp_path)
    state.cells = [{"id": "a", "code": BLANK}, {"id": "b", "code": HOLE}]
    state._agent_pending = {"b": "", "gone": "x = 1\n"}
    state._announce_agent_change()
    assert sent == [{"type": "agent.changed", "cells": ["b"], "numbers": []}]


def test_read_names() -> None:
    assert {"blank", "hole_d", "scad", "float"} <= _read_names(HOLE)
    assert "block" not in _read_names(HOLE)  # assigned, not read
    assert _read_names("def (") == set()
