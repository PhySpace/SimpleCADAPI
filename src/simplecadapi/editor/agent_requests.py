"""Requests a person leaves on picked geometry, for whatever coding agent is connected to the editor.

The person picks faces, edges or solids, writes one sentence ("put a boss here, 20 mm across") and sends it.  The editor does
not start an agent itself: it queues the request and tells every subscriber (``GET /api/requests/events``, a server-sent
event stream).  Any agent, on any harness, takes it the same way:

1. **claim** it (``POST /api/requests/claim``, or ``sca request next``): the request turns ``working`` and the answer is the
   task: the request, the picks as ``ql`` selectors, the notebook's cells and a ready prompt;
2. edit the notebook only through the editor's cell commands (``sca cell ...``), so the page shows each change live and the
   editor stays the one writer of the file; optionally say what it does (``sca request step``);
3. **finish** it (``sca request done`` / ``sca request fail``) with one sentence for the person.

States: ``waiting`` (nobody took it yet) → ``working`` → ``done`` or ``failed``.  One request is worked on at a time, so the
editor knows whose cell commands are whose: those that carry the request id (header ``X-Sca-Agent-Request``, which ``sca``
sends from ``SCA_AGENT_REQUEST``) and, without one, every outside cell command while it works.  An agent that says nothing
for ``TIMEOUT_S`` loses the request (``failed``).  ``sca request serve`` (agent_bridge.py) is one such agent: it runs
Claude Code, or any command that reads a prompt, for each request.
"""

from __future__ import annotations

import json
import sys
import threading
import time
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import Any

from .selection import selection_cell_code
from .words import Words, spoken, words

TIMEOUT_S = 600
"""How long a working request may go without a word from its agent (a claim, a step, a cell command) before it is failed."""
_KIND_WORD = {"face": "face", "edge": "edge", "vertex": "vertex", "solid": "solid", "component": "component"}
PHASES = ("Understanding the request", "Looking at the part", "Changing the model", "Checking the result", "Done")
"""The stages a request goes through, for the page's progress bar (an agent cannot say how many steps it will take)."""
MAX_STEPS = 12
STATES = ("waiting", "working", "done", "failed")


class RequestRefused(Exception):
    """A claim, step or finish the editor refuses; *status* is the HTTP status to answer with."""

    def __init__(self, said: Words, status: int = 409):
        super().__init__(spoken(said))
        self.said = said
        self.status = status


PROMPT = """You are working inside the SimpleCAD editor on the notebook {notebook} (workspace {workspace}). A person picked \
geometry in the 3D view and left a request for you (request {id}).

Their request, in their words:
{note}

What they picked, as ql selectors (the code the editor writes into the notebook's selection cell):
{selection}

The notebook's cells right now (index: title), so you need not list them first:
{cells}

Do the request by editing the notebook ONLY through the running editor's cell commands, which keep the page live and never \
overwrite the person's own edits:
  sca cell ls                    list the cells (index, title, state)
  sca cell get N                 one cell's code, state and errors
  sca cell insert --after N      add a cell (its code on stdin, e.g. a heredoc) and run it
  sca cell put N                 replace a cell's code (on stdin) and run it
Never edit the file directly, never change the `# ---- selection ----` cell, and change only what the request needs.

Use the simplecadapi skill for the SDK. Follow the notebook's conventions: the numbers a person may want to tune go in their \
own params cell as scad.var(...) with a Chinese comment and label (`# ui: slider(min, max, step=..., label="<Chinese name>")`), then \
a feature cell headed `# ---- feature: <name> (<role>) ----` that reads them (<role> is one of build, add, subtract, \
modifier, intersect). Right under that header write two comment lines for the person, in plain Chinese: \
`# name: <2 to 6 Chinese characters, such as the Chinese for flange, centre or boss>` and `# note: <one Chinese sentence: \
what this step does>`. When you change an existing feature cell, \
keep those two lines true (add them if it has none). Keep design intent: derive positions and sizes \
from the existing parameters instead of hard-coding coordinates wherever you can.

The person watches your progress and sees nothing of it unless you say it. Before each stage, tell them in a few Chinese words (the number moves the progress bar: 1 looking, 2 changing the model, 3 checking):
  sca request step {id} "正在看零件" --phase 1              before you read the cells
  sca request step {id} "<the step you write or change>" --phase 2   before each cell you write
  sca request step {id} "正在检查结果" --phase 3            before the final check
When done, run `sca cell ls` and make sure no cell has an error; fix it if one does. Then finish with ONE short sentence in \
Chinese for the person: what you changed, and which new sliders they can tune:
  sca request done {id} "<the sentence>"
If you could not do it, say why in one Chinese sentence instead:
  sca request fail {id} "<why>"
"""


def describe_targets(items: Sequence[Mapping[str, Any]]) -> str:
    """The picked items in words: "1 face, 2 edges" (the page says it in the person's language from :func:`target_counts`)."""
    parts = [f"{n} {_KIND_WORD.get(kind, kind)}{'' if n == 1 else 's'}" for kind, n in target_counts(items).items()]
    return ", ".join(parts) or "the whole part"


def target_counts(items: Sequence[Mapping[str, Any]]) -> dict[str, int]:
    """How many of each kind were picked, in the order they first appear."""
    counts: dict[str, int] = {}
    for item in items:
        kind = str(item.get("kind", ""))
        counts[kind] = counts.get(kind, 0) + 1
    return counts


def build_prompt(
    notebook: Path, workspace: Path, note: str, items: Sequence[Mapping[str, Any]], cells: Sequence[str] = (), request_id: int | str = "N"
) -> str:
    selection = selection_cell_code(items) if items else "# (nothing picked: the request is about the whole part)"
    listing = "\n".join(cells) or "(run `sca cell ls`)"
    return PROMPT.format(
        notebook=notebook, workspace=workspace, note=note.strip(), selection=selection, cells=listing, id=request_id
    )


def _said(step: Any) -> str | Words | None:
    """A step as an agent sent it: plain words (its own language), or ``{"text", "vars"}`` the page translates."""
    if isinstance(step, str):
        return step.strip()[:200] or None
    if isinstance(step, Mapping) and isinstance(step.get("text"), str):
        return {"text": step["text"][:200], "vars": {str(k): str(v) for k, v in (step.get("vars") or {}).items()}}
    return None


class AgentRequests:
    """The requests of one editor: kept in memory and in ``.sca-editor/requests.json``; one is worked on at a time."""

    def __init__(self, state: Any):
        self.state = state
        self._lock = threading.RLock()
        # Kept across restarts: ids go on from the last one (a page still open must never see an id again for another
        # request); a request that waited still waits, one a restart cut short says so instead of "working" for ever.
        self.items: list[dict[str, Any]] = self._load()
        self._touched: dict[str, set[str]] = {}  # request id -> cells its agent's commands changed
        self._work: dict[int, dict[str, Any]] = {}  # working request id -> {before, notebook, active}
        self._next = max((int(item.get("id", 0)) for item in self.items), default=0) + 1
        self._listeners: set[Callable[[dict[str, Any]], None]] = set()
        self._watchdog: threading.Thread | None = None

    def _load(self) -> list[dict[str, Any]]:
        try:
            data = json.loads((Path(self.state.snapshot_dir) / "requests.json").read_text(encoding="utf-8"))
        except (OSError, ValueError, AttributeError, TypeError):
            return []
        items = [dict(item) for item in data if isinstance(item, dict) and isinstance(item.get("id"), int)] if isinstance(data, list) else []
        for item in items:
            if item.get("state") == "working":
                item["state"] = "failed"
                item["reason"] = words("The editor restarted and cut this request short: please send it again")
                item["summary"] = spoken(item["reason"])
        return items

    # -- subscribers (the agents) ---------------------------------------------------------------------------------------
    def subscribe(self, listener: Callable[[dict[str, Any]], None]) -> None:
        """Call *listener* with every request event from now on (from any thread); the pages hear how many agents listen."""
        with self._lock:
            self._listeners.add(listener)
        self._agents_changed()

    def unsubscribe(self, listener: Callable[[dict[str, Any]], None]) -> None:
        with self._lock:
            self._listeners.discard(listener)
        self._agents_changed()

    @property
    def agents(self) -> int:
        """How many agents listen for requests right now."""
        return len(self._listeners)

    def _agents_changed(self) -> None:
        self.state.hub.broadcast({"type": "agents", "count": self.agents})

    # -- reading --------------------------------------------------------------------------------------------------------
    def list(self) -> list[dict[str, Any]]:
        with self._lock:
            return [dict(item) for item in self.items]

    def _find(self, request_id: int | str) -> dict[str, Any]:
        try:
            wanted = int(request_id)
        except (TypeError, ValueError):
            raise RequestRefused(words("{{id}} is not a request number", id=request_id), 400) from None
        found = next((item for item in self.items if item["id"] == wanted), None)
        if found is None:
            raise RequestRefused(words("There is no request {{id}}", id=wanted), 404)
        return found

    # -- the person -----------------------------------------------------------------------------------------------------
    def submit(self, note: str, items: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
        """Record a request and tell the agents; refuses an empty note or a closed notebook."""
        note = (note or "").strip()
        if not note:
            raise ValueError("Write one sentence telling the AI what to do")
        notebook = getattr(self.state, "notebook", None)
        if notebook is None:
            raise ValueError("The editor has no part open yet")
        picked = [dict(item) for item in items if isinstance(item, Mapping)]
        with self._lock:
            request = {
                "id": self._next,
                "note": note,
                "targets": describe_targets(picked),
                "counts": target_counts(picked),
                "items": picked,
                "state": "waiting",
                "summary": None,
                "phase": 0,
                "phases": list(PHASES),
                "steps": [],
                "created": time.time(),
                "notebook": Path(notebook).name,
                "agent": None,
            }
            self._next += 1
            self.items.append(request)
        self._changed(request)
        return self._public(request)

    def cancel(self, request_id: int | str) -> dict[str, Any]:
        """The person takes back a request no agent has taken yet."""
        with self._lock:
            request = self._find(request_id)
            if request["state"] != "waiting":
                raise RequestRefused(words("An AI is already on it: it can no longer be taken back"))
        return self._end(request["id"], False, words("You took this request back"))

    # -- the agent ------------------------------------------------------------------------------------------------------
    def claim(self, request_id: int | str | None = None, agent: str = "") -> dict[str, Any]:
        """Take a waiting request (*request_id*, or the oldest one) for *agent*; returns the task (see :meth:`task`).

        Refused while another request is being worked on (one agent edits the notebook at a time), when none waits, or when
        another agent took it first.  A request whose part is no longer open fails here, and the oldest after it is taken.
        """
        while True:
            stale: dict[str, Any] | None = None
            with self._lock:
                busy = next((item for item in self.items if item["state"] == "working"), None)
                if busy is not None:
                    raise RequestRefused(words("Request {{id}} is being worked on: one at a time", id=busy["id"]))
                if request_id is None:
                    request = next((item for item in self.items if item["state"] == "waiting"), None)
                    if request is None:
                        raise RequestRefused(words("No request is waiting"), 404)
                else:
                    request = self._find(request_id)
                    if request["state"] != "waiting":
                        raise RequestRefused(words("Request {{id}} was already taken", id=request["id"]))
                notebook = getattr(self.state, "notebook", None)
                if notebook is None or Path(notebook).name != request.get("notebook"):
                    stale = request
                else:
                    request["state"] = "working"
                    request["agent"] = (agent or "").strip()[:60] or None
                    request["claimed"] = time.time()
                    self._work[request["id"]] = {"before": self._cells(), "notebook": Path(notebook), "active": time.monotonic()}
                    task = self.task(request)
            if stale is not None:
                self._end(stale["id"], False, words("The part this request was about is no longer open"))
                if request_id is not None:
                    raise RequestRefused(words("The part this request was about is no longer open"))
                continue
            self._ensure_watchdog()
            self._changed(request)
            return task

    def task(self, request: Mapping[str, Any]) -> dict[str, Any]:
        """What an agent needs to do *request*: the request, the picks as ql, the notebook's cells and a ready prompt."""
        notebook = Path(getattr(self.state, "notebook", None) or request.get("notebook", ""))
        workspace = Path(getattr(self.state, "workspace", notebook.parent))
        items = request.get("items") or []
        cells = self._cell_titles()
        return {
            "request": self._public(request),
            "notebook": str(notebook),
            "workspace": str(workspace),
            "note": request["note"],
            "items": items,
            "selection": selection_cell_code(items) if items else "",
            "cells": cells,
            "prompt": build_prompt(notebook, workspace, request["note"], items, cells, request["id"]),
        }

    def step(self, request_id: int | str, step: Any = None, phase: int | None = None) -> dict[str, Any]:
        """What the agent does now (shown on the page as one step), and/or how far it has come (an index of PHASES)."""
        said = _said(step)
        with self._lock:
            request = self._working(request_id)
            if phase is not None:
                request["phase"] = max(request["phase"], min(max(int(phase), 0), len(PHASES) - 2))
            if said is not None:
                request["steps"] = [*request["steps"], said][-MAX_STEPS:]
            snapshot = dict(request)
        self._changed(snapshot)
        return self._public(snapshot)

    def finish(self, request_id: int | str, ok: bool, summary: str) -> dict[str, Any]:
        """The agent is done: its one sentence for the person (what it changed, or why it could not)."""
        summary = (summary or "").strip()
        if not summary:
            raise RequestRefused(words("Say in one sentence what you did (or why you could not)"), 400)
        with self._lock:
            self._working(request_id)
        return self._end(int(request_id), ok, summary[-500:])

    def touch(self, request_id: str | int | None, cells: set[str]) -> None:
        """Cells an outside cell command changed: they belong to the request it names, else to the one being worked on."""
        snapshot: dict[str, Any] | None = None
        with self._lock:
            if request_id is None or str(request_id) == "":
                working = next((item for item in self.items if item["state"] == "working"), None)
                if working is None:
                    return  # someone edited with `sca cell` while no request was worked on: theirs, not an agent's
                request_id = working["id"]
            self._touched.setdefault(str(request_id), set()).update(cells)
            work = self._work.get(int(request_id)) if str(request_id).isdigit() else None
            if work is not None:
                work["active"] = time.monotonic()
                request = next((item for item in self.items if item["id"] == int(request_id)), None)
                if cells and request is not None and request["phase"] < 2:
                    request["phase"] = 2  # it writes: the model is being changed
                    snapshot = dict(request)
        if snapshot is not None:
            self._changed(snapshot)

    def _working(self, request_id: int | str) -> dict[str, Any]:
        request = self._find(request_id)
        if request["state"] != "working":
            raise RequestRefused(words("Request {{id}} is not being worked on (it is {{state}})", id=request["id"], state=request["state"]))
        work = self._work.get(request["id"])
        if work is not None:
            work["active"] = time.monotonic()
        return request

    # -- the end of a request -------------------------------------------------------------------------------------------
    def expire(self, now: float | None = None) -> None:
        """Fail a working request whose agent has said nothing for TIMEOUT_S (it went away, or hangs)."""
        now = time.monotonic() if now is None else now
        with self._lock:
            silent = [rid for rid, work in self._work.items() if now - work["active"] > TIMEOUT_S]
        for rid in silent:
            self._end(rid, False, words("The AI said nothing for {{minutes}} minutes and the request was stopped", minutes=max(1, round(TIMEOUT_S / 60))))

    def _ensure_watchdog(self) -> None:
        with self._lock:
            if self._watchdog is not None and self._watchdog.is_alive():
                return
            self._watchdog = threading.Thread(target=self._watch, daemon=True, name="sca-agent-requests")
            self._watchdog.start()

    def _watch(self) -> None:
        while True:
            time.sleep(min(5.0, max(TIMEOUT_S / 4, 0.05)))
            self.expire()
            with self._lock:
                if not self._work:
                    self._watchdog = None
                    return

    def _end(self, request_id: int, ok: bool, message: str | Words) -> dict[str, Any]:
        """End a request: ``done`` with the agent's sentence, or ``failed`` (a Words reason is the editor's own, translated)."""
        with self._lock:
            request = next((item for item in self.items if item["id"] == request_id), None)
            if request is None or request["state"] in ("done", "failed"):
                return self._public(request or {})
            work = self._work.pop(request_id, None)
            request["state"] = "done" if ok else "failed"
            if isinstance(message, dict):
                request["reason"] = message
                request["summary"] = spoken(message)
            else:
                request["summary"] = message
            if ok:
                request["phase"] = len(PHASES) - 1
            snapshot = dict(request)
        if work is not None:  # whatever it did, even cut short, undoes in one step
            self._record_changes(request_id, work["before"], work["notebook"])
        self._changed(snapshot)
        return self._public(snapshot)

    def _cells(self) -> list[dict[str, str]]:
        return [{"id": str(c.get("id")), "code": str(c.get("code", ""))} for c in (getattr(self.state, "cells", None) or []) if isinstance(c, Mapping)]

    def _record_changes(self, request_id: int, before: list[dict[str, str]], notebook: Path) -> None:
        """Hand the agent's edits to the feature history (one undo step), if the same notebook is still open.

        Only the cells its own commands changed count: what the person did meanwhile (a slider kept, a feature added) stays
        theirs and is not undone with the agent's work."""
        with self._lock:
            touched = self._touched.pop(str(request_id), set())
        features = getattr(self.state, "features", None)
        current = getattr(self.state, "notebook", None)  # None: the notebook was closed while the agent ran
        if features is None or not touched or current is None or Path(current) != notebook:
            return
        try:
            features.record_changes(before, self._cells(), only=touched)
        except Exception as error:  # noqa: BLE001 - the edits stand; only their undo is lost, and the log says so
            print(f"[sca edit] could not record the agent's edits for undo: {error}", file=sys.stderr)

    def _cell_titles(self) -> list[str]:
        """The open notebook's cells as "index: title" lines (empty when the editor has none to say)."""
        cells = getattr(self.state, "cells", None) or []
        lines = []
        for index, cell in enumerate(cells, start=1):
            code = str(cell.get("code", "")) if isinstance(cell, Mapping) else ""
            first = next((ln.strip().lstrip("#").strip(" -") for ln in code.splitlines() if ln.strip()), "")
            lines.append(f"{index}: {first[:80]}")
        return lines

    @staticmethod
    def _public(request: Mapping[str, Any]) -> dict[str, Any]:
        """A request as the pages and agents see it (the raw picks stay in the task)."""
        return {key: value for key, value in request.items() if key != "items"}

    def _changed(self, request: Mapping[str, Any]) -> None:
        event = {"type": "request", "request": self._public(request)}
        self.state.hub.broadcast(event)
        with self._lock:
            listeners = tuple(self._listeners)
        for listener in listeners:
            try:
                listener(event)
            except Exception:  # noqa: BLE001 - one agent gone wrong must not stop the others hearing
                pass
        try:
            path = Path(self.state.snapshot_dir) / "requests.json"
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(self.list(), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        except OSError:
            pass


__all__ = [
    "PHASES", "STATES", "TIMEOUT_S", "AgentRequests", "RequestRefused", "Words", "build_prompt", "describe_targets",
    "spoken", "target_counts", "words",
]
