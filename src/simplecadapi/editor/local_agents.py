"""Connecting an agent installed on this computer from the page, so a person never opens a terminal.

The editor still only publishes requests (agent_requests.py).  This module starts the same subscriber a person would
start by hand, ``sca request serve`` (agent_bridge.py), as a child process with one of a fixed list of agent commands:
the page names an agent by its id and can never pass a command.  The choice is remembered in
``.sca-editor/agent.json`` and connected again when the editor starts.
"""

from __future__ import annotations

import json
import os
import shlex
import shutil
import signal
import subprocess
import sys
import threading
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any


@dataclass(frozen=True)
class Preset:
    id: str
    label: str
    executable: str
    args: tuple[str, ...]  # after the executable; "{prompt}" is replaced by the prompt (otherwise it goes on stdin)
    claude: bool = False  # run as Claude Code: the bridge limits its tools to the editor's commands
    auto_approve: bool = False  # the agent runs its own tools without asking: anything in the part's folder


PRESETS: tuple[Preset, ...] = (
    Preset("claude", "Claude Code", "claude", (), claude=True),
    Preset("opencode", "opencode", "opencode", ("run", "--auto"), auto_approve=True),
    Preset("agy", "agy", "agy", ("-p", "{prompt}", "--dangerously-skip-permissions"), auto_approve=True),
)


def _join(argv: list[str]) -> str:
    return subprocess.list2cmdline(argv) if os.name == "nt" else shlex.join(argv)


class LocalAgents:
    """The agents found on this computer and the one the editor runs for the person (at most one)."""

    def __init__(
        self, workspace: Path, broadcast: Callable[[dict[str, Any]], None], *,
        which: Callable[[str], str | None] = shutil.which, presets: tuple[Preset, ...] = PRESETS,
        python: str = sys.executable,
    ):
        self.workspace = workspace
        self._broadcast = broadcast
        self._which = which
        self._presets = {preset.id: preset for preset in presets}
        self._python = python
        self._lock = threading.Lock()
        self._process: subprocess.Popen | None = None
        self._running: str | None = None
        self._error: str | None = None  # why the last one stopped by itself (its log's last line)

    @property
    def _dir(self) -> Path:
        return self.workspace / ".sca-editor"

    # -- what the page sees -----------------------------------------------------------------------------------------
    def status(self) -> dict[str, Any]:
        with self._lock:
            found = [
                {"id": preset.id, "label": preset.label, "auto_approve": preset.auto_approve}
                for preset in self._presets.values()
                if self._which(preset.executable)
            ]
            return {"type": "local_agent", "available": found, "running": self._running, "error": self._error}

    def _changed(self) -> None:
        self._broadcast(self.status())

    # -- starting and stopping --------------------------------------------------------------------------------------
    def command(self, agent_id: str) -> list[str]:
        """The ``sca request serve`` command line that answers requests with *agent_id* (ValueError: unknown or missing)."""
        preset = self._presets.get(agent_id)
        if preset is None:
            raise ValueError(f"unknown agent: {agent_id}")
        found = self._which(preset.executable)
        if not found:
            raise ValueError(f"{preset.label} is not installed on this computer")
        argv = [self._python, "-m", "simplecadapi.cli", "request", "serve", "-w", str(self.workspace),
                "--agent", preset.label, "--cmd", _join([found, *preset.args])]
        if preset.claude:
            argv.append("--claude")
        return argv

    def connect(self, agent_id: str, *, remember: bool = True) -> dict[str, Any]:
        argv = self.command(agent_id)
        self.disconnect(forget=False, announce=False)
        self._dir.mkdir(parents=True, exist_ok=True)
        log = open(self._dir / "agent.log", "w", encoding="utf-8")  # noqa: SIM115 - the child holds it
        try:
            process = subprocess.Popen(
                argv, cwd=self.workspace, env={**os.environ, "PYTHONUNBUFFERED": "1"},
                stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT,
                # its own process group: stopping it stops the agent it runs too
                start_new_session=os.name != "nt",
                creationflags=getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0) if os.name == "nt" else 0,
            )
        finally:
            log.close()
        with self._lock:
            self._process, self._running, self._error = process, agent_id, None
        threading.Thread(target=self._watch, args=(process,), name="local-agent", daemon=True).start()
        if remember:
            self._remember(agent_id)
        self._changed()
        return self.status()

    def disconnect(self, *, forget: bool = True, announce: bool = True) -> dict[str, Any]:
        with self._lock:
            process, self._process, self._running = self._process, None, None
        if process is not None and process.poll() is None:
            _stop(process)
        if forget:
            self._remember(None)
        if announce:
            self._changed()
        return self.status()

    def _watch(self, process: subprocess.Popen) -> None:
        process.wait()
        with self._lock:
            if self._process is not process:
                return  # stopped on purpose, or replaced
            self._process, self._running = None, None
            self._error = self._last_log_line() or f"exit {process.returncode}"
        self._changed()

    def _last_log_line(self) -> str:
        try:
            lines = [line.strip() for line in (self._dir / "agent.log").read_text(encoding="utf-8", errors="replace").splitlines()]
        except OSError:
            return ""
        lines = [line for line in lines if line]
        return lines[-1][-300:] if lines else ""

    # -- remembering ------------------------------------------------------------------------------------------------
    def _remember(self, agent_id: str | None) -> None:
        path = self._dir / "agent.json"
        try:
            if agent_id is None:
                path.unlink(missing_ok=True)
            else:
                self._dir.mkdir(parents=True, exist_ok=True)
                path.write_text(json.dumps({"agent": agent_id}), encoding="utf-8")
        except OSError:
            pass  # remembering is a convenience

    def remembered(self) -> str | None:
        try:
            value = json.loads((self._dir / "agent.json").read_text(encoding="utf-8")).get("agent")
        except (OSError, ValueError, AttributeError):
            return None
        return value if isinstance(value, str) and value in self._presets else None

    def connect_remembered(self) -> None:
        """At start: connect the agent the person chose last time, if it is still installed."""
        agent_id = self.remembered()
        if agent_id is None:
            return
        try:
            self.connect(agent_id, remember=False)
        except (ValueError, OSError) as error:
            with self._lock:
                self._error = str(error)

    def close(self) -> None:
        """At shutdown: stop the agent (the choice stays remembered)."""
        self.disconnect(forget=False, announce=False)


def _stop(process: subprocess.Popen) -> None:
    try:
        if os.name == "nt":
            process.send_signal(signal.CTRL_BREAK_EVENT)  # type: ignore[attr-defined]
        else:
            os.killpg(process.pid, signal.SIGTERM)
        process.wait(timeout=5)
    except (OSError, subprocess.TimeoutExpired):
        try:
            if os.name != "nt":
                os.killpg(process.pid, signal.SIGKILL)
            else:
                process.kill()
        except OSError:
            pass


def is_local(client_host: str | None, headers: Mapping[str, str]) -> bool:
    """Only a page of this computer may start a program on it: the caller is local, and a browser's Origin too (so
    another website open in the same browser cannot)."""
    if client_host not in ("127.0.0.1", "::1", "localhost"):
        return False
    origin = headers.get("origin")
    if not origin:
        return True
    from urllib.parse import urlparse

    return (urlparse(origin).hostname or "") in ("127.0.0.1", "::1", "localhost")


__all__ = ["LocalAgents", "PRESETS", "Preset", "is_local"]
