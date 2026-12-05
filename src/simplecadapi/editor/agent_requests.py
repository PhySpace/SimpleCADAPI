"""Requests a person leaves on picked geometry, done by a coding agent without leaving the editor.

The person picks faces, edges or solids, writes one sentence ("put a boss here, 20 mm across") and sends it.  The editor
starts a headless coding agent (Claude Code: ``claude -p``) in the workspace with the request and the picked geometry as
``ql`` selectors (the same code the selection cell holds), and pushes each request's state to the pages as it goes:
``working`` → ``done`` (with the agent's one-sentence summary) or ``failed`` (with the reason).

The agent edits the notebook only through the running editor's cell commands (``sca cell ...``), so the page shows the
change live and the editor stays the one writer of the file; it may read files and use the SDK skill, and nothing else:
no direct file edits, no other shell commands, no web.  ``SCA_AGENT_CMD`` replaces the ``claude`` executable (tests use a
stand-in).
"""

from __future__ import annotations

import json
import os
import shlex
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from .selection import selection_cell_code

ALLOWED_TOOLS = ("Bash(sca cell:*)", "Bash(sca snapshot:*)", "Bash(sca ops:*)", "Read", "Glob", "Grep", "Skill")
DENIED_TOOLS = ("Edit", "Write", "NotebookEdit", "WebFetch", "WebSearch")
TIMEOUT_S = 600
_KIND_WORD = {"face": "face", "edge": "edge", "vertex": "vertex", "solid": "solid", "component": "component"}
PHASES = ("Understanding the request", "Looking at the part", "Changing the model", "Checking the result", "Done")
"""The stages a request goes through, for the page's progress bar (an agent cannot say how many steps it will take)."""
MAX_STEPS = 12

Words = dict[str, Any]
"""Something said to a person: ``{"text": <English, with {{name}} slots>, "vars": {...}}``. The page translates the text
(its locale table is keyed by the English) and fills the slots; the library itself stays English."""


def words(text: str, **values: Any) -> Words:
    return {"text": text, "vars": {key: str(value) for key, value in values.items()}}


def spoken(said: Words) -> str:
    """The English sentence of *said*, its slots filled (for logs, the CLI and other readers of the request)."""
    text = str(said.get("text", ""))
    for key, value in (said.get("vars") or {}).items():
        text = text.replace("{{" + key + "}}", str(value))
    return text


def describe_step(tool: str, tool_input: Mapping[str, Any], wrote: bool) -> tuple[Words, int]:
    """One tool call of the agent in a person's words, and the stage it belongs to (an index of PHASES)."""
    if tool == "Bash":
        command = str(tool_input.get("command", "")).strip()
        parts = command.split()
        if command.startswith("sca cell ls"):
            return (words("Checking for errors"), 3) if wrote else (words("Looking at the part's steps"), 1)
        if command.startswith("sca cell get"):
            return (words("Reading the code of step {{n}}", n=parts[3]) if len(parts) > 3 else words("Reading the code of a step")), 1
        if command.startswith("sca cell insert"):
            return words("Writing a new step"), 2
        if command.startswith("sca cell put"):
            return (words("Changing step {{n}}", n=parts[3]) if len(parts) > 3 else words("Changing a step")), 2
        if command.startswith("sca cell run"):
            return words("Running again to check the result"), 3
        if command.startswith("sca snapshot"):
            return words("Looking at what you picked"), 1
        if command.startswith("sca ops"):
            return words("Looking up how SimpleCAD does it"), 1
        return words("Running a command"), 1
    if tool == "Skill":
        return words("Reading the SimpleCAD manual"), 0
    if tool in ("Read", "Glob", "Grep"):
        return words("Reading up"), 1
    return words("Using the tool {{tool}}", tool=tool), 1


PROMPT = """You are working inside the SimpleCAD editor on the notebook {notebook} (workspace {workspace}). A person picked \
geometry in the 3D view and left a request for you.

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

When done, run `sca cell ls` and make sure no cell has an error; fix it if one does.
Finish with ONE short sentence in Chinese for the person: what you changed, and which new sliders they can tune. If you \
could not do it, say why in one Chinese sentence.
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


def agent_command() -> list[str] | None:
    """The agent executable: ``SCA_AGENT_CMD`` (split as a shell would, so a quoted path may hold spaces), else ``claude``
    on PATH; None when there is none."""
    override = os.environ.get("SCA_AGENT_CMD")
    if override:
        return shlex.split(override, posix=os.name != "nt")
    found = shutil.which("claude")
    return [found] if found else None


def build_prompt(notebook: Path, workspace: Path, note: str, items: Sequence[Mapping[str, Any]], cells: Sequence[str] = ()) -> str:
    selection = selection_cell_code(items) if items else "# (nothing picked: the request is about the whole part)"
    listing = "\n".join(cells) or "(run `sca cell ls`)"
    return PROMPT.format(notebook=notebook, workspace=workspace, note=note.strip(), selection=selection, cells=listing)


def parse_result(stdout: str) -> tuple[bool, str]:
    """(ok, the agent's last message) from ``claude -p --output-format json``; plain text is taken as the message."""
    text = stdout.strip()
    try:
        data = json.loads(text.splitlines()[-1] if text else "{}")
    except (json.JSONDecodeError, IndexError):
        return bool(text), text[-500:]
    if isinstance(data, dict):
        message = str(data.get("result") or "").strip()
        return (not data.get("is_error") and bool(message)), message[-500:]
    return False, text[-500:]


class AgentRequests:
    """The requests of one editor: kept in memory and in ``.sca-editor/requests.json``, one agent run at a time."""

    def __init__(self, state: Any):
        self.state = state
        self._lock = threading.Lock()
        self._queue = threading.Semaphore(1)  # one agent edits the notebook at a time
        # Kept across restarts: ids go on from the last one (a page still open must never see an id again for another
        # request), and a request a restart cut short says so instead of "working" for ever.
        self.items: list[dict[str, Any]] = self._load()
        self._touched: dict[str, set[str]] = {}  # request id -> cells its agent's commands changed
        self._next = max((int(item.get("id", 0)) for item in self.items), default=0) + 1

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

    def touch(self, request_id: str | int, cells: set[str]) -> None:
        """Cells an agent's own cell command changed (the server tells this from the command's request header)."""
        with self._lock:
            self._touched.setdefault(str(request_id), set()).update(cells)

    # -- reading --------------------------------------------------------------------------------------------------------
    def list(self) -> list[dict[str, Any]]:
        with self._lock:
            return [dict(item) for item in self.items]

    # -- writing --------------------------------------------------------------------------------------------------------
    def submit(self, note: str, items: Sequence[Mapping[str, Any]], *, run: bool = True) -> dict[str, Any]:
        """Record a request and start its agent run (in a thread); refuses an empty note or a closed notebook."""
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
                "state": "working",
                "summary": None,
                "phase": 0,
                "phases": list(PHASES),
                "steps": [],
                "created": time.time(),
                "notebook": Path(notebook).name,
            }
            self._next += 1
            self.items.append(request)
        self._changed(request)
        if run:
            threading.Thread(target=self._run, args=(request["id"], Path(notebook), picked, note), daemon=True).start()
        return dict(request)

    # -- the agent run --------------------------------------------------------------------------------------------------
    def _run(self, request_id: int, notebook: Path, items: list[dict[str, Any]], note: str) -> None:
        with self._queue:
            command = agent_command()
            if command is None:
                self._fail(request_id, words("No AI assistant found (the claude command): install Claude Code first"))
                return
            workspace = Path(getattr(self.state, "workspace", notebook.parent))
            before = self._cells()  # what the notebook was, so the undo button can take the agent's edits back in one step
            prompt = build_prompt(notebook, workspace, note, items, self._cell_titles())
            argv = [*command, "-p", prompt, "--output-format", "stream-json", "--verbose",
                    "--allowedTools", *ALLOWED_TOOLS, "--disallowedTools", *DENIED_TOOLS]
            model = os.environ.get("SCA_AGENT_MODEL")
            if model:
                argv += ["--model", model]
            # stderr goes to a file, not a pipe: a pipe nobody reads while stdout streams fills up (~64 KB) and stalls the agent
            with tempfile.TemporaryFile(mode="w+", encoding="utf-8", errors="replace") as errors:
                try:
                    # the stream is UTF-8 JSON whatever the system's code page (Windows: GBK/CP936 would fail on Chinese)
                    process = subprocess.Popen(
                        argv, cwd=workspace, env=self._env(request_id), stdout=subprocess.PIPE, stderr=errors,
                        text=True, encoding="utf-8", errors="replace",
                    )
                except OSError as error:
                    self._fail(request_id, words("The AI assistant could not start: {{error}}", error=error))
                    return
                # the timer says it stopped the agent: a killed process's return code is negative on POSIX, 1 on Windows
                timed_out = threading.Event()

                def stop() -> None:
                    timed_out.set()
                    process.kill()

                timer = threading.Timer(TIMEOUT_S, stop)
                timer.start()
                last = ""
                wrote = False
                try:
                    assert process.stdout is not None
                    for line in process.stdout:
                        line = line.strip()
                        if not line:
                            continue
                        last = line
                        wrote = self._on_event(request_id, line, wrote)
                    process.wait()
                finally:
                    timer.cancel()
                self._record_changes(request_id, before, notebook)  # whatever it did, even cut short, undoes in one step
                if timed_out.is_set():
                    self._fail(request_id, words("The AI was not done after {{minutes}} minutes and was stopped", minutes=TIMEOUT_S // 60))
                    return
                ok, message = parse_result(last)
                if process.returncode != 0 and not message:
                    errors.seek(0)
                    message = errors.read().strip()[-300:]
                    if not message:
                        self._fail(request_id, words("The AI assistant stopped unexpectedly ({{code}})", code=process.returncode))
                        return
                    ok = False
            if not message:  # parse_result never says ok without a message
                self._fail(request_id, words("The AI did not say what it did"))
                return
            self._finish(request_id, ok, message)

    def _on_event(self, request_id: int, line: str, wrote: bool) -> bool:
        """One line of the agent's stream: its tool calls become steps (and move the stage on); returns whether it wrote."""
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            return wrote
        if not isinstance(event, dict) or event.get("type") != "assistant":
            return wrote
        content = (event.get("message") or {}).get("content") or []
        for block in content if isinstance(content, list) else []:
            if not isinstance(block, dict) or block.get("type") != "tool_use":
                continue
            text, phase = describe_step(str(block.get("name", "")), block.get("input") or {}, wrote)
            wrote = wrote or phase == 2
            with self._lock:
                request = next((item for item in self.items if item["id"] == request_id), None)
                if request is None:
                    return wrote
                request["phase"] = max(request["phase"], phase)
                request["steps"] = [*request["steps"], text][-MAX_STEPS:]
                snapshot = dict(request)
            self._changed(snapshot)
        return wrote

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

    def _env(self, request_id: int | None = None) -> dict[str, str]:
        """The agent's environment: ``sca`` on PATH runs this editor's own SDK (the interpreter and sources it runs on)."""
        env = dict(os.environ)
        if request_id is not None:
            env["SCA_AGENT_REQUEST"] = str(request_id)  # its `sca cell` commands carry it, so the editor knows they are its own
        bin_dir = Path(self.state.snapshot_dir) / "bin"
        try:
            bin_dir.mkdir(parents=True, exist_ok=True)
            shim = bin_dir / "sca"
            shim.write_text(f'#!/bin/sh\nexec "{sys.executable}" -m simplecadapi.cli "$@"\n', encoding="utf-8")
            shim.chmod(0o755)
            if os.name == "nt":  # cmd and PowerShell do not run a #! script: they find sca.cmd on PATH
                (bin_dir / "sca.cmd").write_text(f'@"{sys.executable}" -m simplecadapi.cli %*\r\n', encoding="utf-8")
            env["PATH"] = f"{bin_dir}{os.pathsep}{env.get('PATH', '')}"
        except OSError:
            pass  # an installed `sca` on PATH does the same
        return env

    def _fail(self, request_id: int, reason: Words) -> None:
        """End a request with a reason the editor itself gives (the page says it in the person's language)."""
        self._finish(request_id, False, spoken(reason), reason)

    def _finish(self, request_id: int, ok: bool, message: str, reason: Words | None = None) -> None:
        with self._lock:
            request = next((item for item in self.items if item["id"] == request_id), None)
            if request is None:
                return
            request["state"] = "done" if ok else "failed"
            request["summary"] = message
            if reason is not None:
                request["reason"] = reason
            if ok:
                request["phase"] = len(PHASES) - 1
            snapshot = dict(request)
        self._changed(snapshot)

    def _changed(self, request: Mapping[str, Any]) -> None:
        self.state.hub.broadcast({"type": "request", "request": dict(request)})
        try:
            path = Path(self.state.snapshot_dir) / "requests.json"
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(self.list(), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        except OSError:
            pass


__all__ = ["PHASES", "AgentRequests", "Words", "describe_step", "spoken", "target_counts", "words", "ALLOWED_TOOLS", "DENIED_TOOLS", "agent_command", "build_prompt", "describe_targets", "parse_result"]
