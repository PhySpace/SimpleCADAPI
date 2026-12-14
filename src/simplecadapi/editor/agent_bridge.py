"""The agent's side of the editor's requests: listen, claim, report (``sca request ...``).

The editor only queues requests and publishes them (agent_requests.py); this module is a client of that protocol, so it is
one way among many to answer them, not part of the editor:

* :func:`events` reads the server-sent event stream ``GET /api/requests/events``;
* :func:`next_task` waits for a waiting request and claims it (``sca request next``);
* :func:`serve` (``sca request serve``) runs an agent for each request: Claude Code by default (``claude -p``, its stream
  turned into steps the page shows), or any command that reads the prompt on stdin (``--cmd "codex exec -"``, ...) or
  takes it where its command line says ``{prompt}`` (``--cmd "agy -p {prompt}"``).  The
  agent edits through ``sca cell`` with ``SCA_AGENT_REQUEST`` set, and may finish the request itself
  (``sca request done``); when it exits without doing so, its last words finish it.
"""

from __future__ import annotations

import json
import os
import shlex
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
from collections.abc import Callable, Iterator, Mapping
from pathlib import Path
from typing import Any

from .words import Words, words

ALLOWED_TOOLS = (
    "Bash(sca cell:*)", "Bash(sca snapshot:*)", "Bash(sca ops:*)", "Bash(sca request:*)", "Read", "Glob", "Grep", "Skill",
)
DENIED_TOOLS = ("Edit", "Write", "NotebookEdit", "WebFetch", "WebSearch")
RUN_TIMEOUT_S = 600


# -- talking to the editor -----------------------------------------------------------------------------------------------
def call(url: str, path: str, body: dict | None = None, timeout: float | None = 30.0) -> dict[str, Any]:
    from .cli import _call

    return _call(url, path, body, timeout=timeout)


def events(url: str, *, read_timeout: float = 45.0) -> Iterator[dict[str, Any]]:
    """The editor's request events, one dict each (``hello`` first, then ``request``/...), until the editor goes away.

    The editor sends a comment line every 15 s, so a read that waits longer than *read_timeout* means it is gone."""
    import urllib.request

    from .cli import _opener

    request = urllib.request.Request(url + "/api/requests/events", headers={"Accept": "text/event-stream"})
    with _opener().open(request, timeout=read_timeout) as response:
        data: list[str] = []
        for raw in response:
            line = raw.decode("utf-8", errors="replace").rstrip("\r\n")
            if line.startswith("data:"):
                data.append(line[5:].lstrip())
            elif line == "" and data:
                try:
                    event = json.loads("\n".join(data))
                except json.JSONDecodeError:
                    event = None
                data = []
                if isinstance(event, dict):
                    yield event


def next_task(url: str, agent: str = "", timeout: float | None = None, request_id: int | None = None) -> dict[str, Any] | None:
    """Wait for a request to wait (or *request_id*) and claim it; the task, or None after *timeout* seconds."""
    deadline = None if timeout is None else time.monotonic() + timeout
    while True:
        answer = call(url, "/api/requests/claim", {"id": request_id, "agent": agent})
        if answer.get("ok"):
            return answer["task"]
        if request_id is not None and answer.get("error") and "being worked on" not in answer["error"]:
            raise ValueError(answer["error"])
        try:
            for event in events(url, read_timeout=_left(deadline, 45.0)):
                if _claimable(event, request_id):
                    break
                if deadline is not None and time.monotonic() >= deadline:
                    return None
        except (OSError, socket.timeout, TimeoutError):
            pass  # the stream ended or went quiet: ask again (and the editor may be back)
        if deadline is not None and time.monotonic() >= deadline:
            return None
        time.sleep(0.2)


def _left(deadline: float | None, most: float) -> float:
    return most if deadline is None else max(0.5, min(most, deadline - time.monotonic()))


def _claimable(event: Mapping[str, Any], request_id: int | None) -> bool:
    """Whether *event* may have made a request claimable: one waits and none is being worked on."""
    if event.get("type") == "hello":
        open_ = event.get("requests") or []
        return any(r.get("state") == "waiting" for r in open_) and not any(r.get("state") == "working" for r in open_)
    request = event.get("request") or {}
    if event.get("type") != "request":
        return False
    if request.get("state") in ("done", "failed"):
        return True  # one was finished: the next in line may go
    return request.get("state") == "waiting" and (request_id is None or request.get("id") == request_id)


# -- running an agent for a task -----------------------------------------------------------------------------------------
PHASE_WORDS = ("Understanding the request", "Looking at the part", "Changing the model", "Checking the result", "Done")


def describe_step(tool: str, tool_input: Mapping[str, Any], wrote: bool) -> tuple[Words, int]:
    """One tool call of Claude Code in a person's words, and the stage it belongs to (an index of the editor's PHASES)."""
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
        if command.startswith("sca request"):
            return words("Telling you how it goes"), 1
        return words("Running a command"), 1
    if tool == "Skill":
        return words("Reading the SimpleCAD manual"), 0
    if tool in ("Read", "Glob", "Grep"):
        return words("Reading up"), 1
    return words("Using the tool {{tool}}", tool=tool), 1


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


def agent_command(cmd: str | None = None) -> tuple[list[str] | None, bool]:
    """``(argv, is Claude Code)``: *cmd* or ``SCA_AGENT_CMD`` (split as a shell would), else ``claude`` on PATH."""
    override = cmd or os.environ.get("SCA_AGENT_CMD")
    if override:
        argv = shlex.split(override, posix=os.name != "nt")
        return argv, Path(argv[0]).stem.lower() == "claude" if argv else False
    found = shutil.which("claude")
    return ([found], True) if found else (None, True)


class Reporter:
    """What the bridge tells the editor about one request (a test passes a stand-in)."""

    def __init__(self, url: str, request_id: int):
        self.url, self.id = url, request_id

    def step(self, said: Words | str, phase: int | None = None) -> None:
        try:
            call(self.url, f"/api/requests/{self.id}/step", {"step": said, "phase": phase}, timeout=10)
        except (OSError, TimeoutError):
            pass  # progress is a courtesy: the work goes on

    def finish(self, ok: bool, summary: str) -> dict[str, Any]:
        return call(self.url, f"/api/requests/{self.id}/{'done' if ok else 'fail'}", {"summary": summary}, timeout=30)


def agent_env(request_id: int, editor: Mapping[str, str] | None = None, bin_dir: Path | None = None) -> dict[str, str]:
    """The agent's environment: its ``sca`` commands carry the request id and reach this editor's SDK and this editor."""
    env = dict(os.environ)
    env["SCA_AGENT_REQUEST"] = str(request_id)
    if editor:
        env["SCA_EDITOR_URL"], env["SCA_EDITOR_INSTANCE"] = editor["url"], editor["instance"]
    if bin_dir is not None:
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


def run_task(
    task: Mapping[str, Any], reporter: Any, command: list[str], *, claude: bool, env: Mapping[str, str] | None = None,
    model: str | None = None, timeout: float | None = None,
) -> tuple[bool, str | Words]:
    """Run *command* for *task* and say how it went: ``(ok, the agent's sentence or the bridge's own reason)``.

    Claude Code gets the prompt as ``-p``, only the editor's commands as tools, and its stream becomes steps; any other
    command gets the prompt on stdin and its output's last line is its sentence."""
    prompt = str(task["prompt"])
    workspace = Path(str(task.get("workspace") or "."))
    limit = RUN_TIMEOUT_S if timeout is None else timeout
    on_stdin = False
    if claude:
        argv = [*command, "-p", prompt, "--output-format", "stream-json", "--verbose",
                "--allowedTools", *ALLOWED_TOOLS, "--disallowedTools", *DENIED_TOOLS]
        if model:
            argv += ["--model", model]
    else:
        # "{prompt}" in the command takes the prompt as an argument (agy -p {prompt}); otherwise it goes on stdin
        on_stdin = not any("{prompt}" in part for part in command)
        argv = list(command) if on_stdin else [part.replace("{prompt}", prompt) for part in command]
    # stderr goes to a file, not a pipe: a pipe nobody reads while stdout streams fills up (~64 KB) and stalls the agent
    with tempfile.TemporaryFile(mode="w+", encoding="utf-8", errors="replace") as errors:
        try:
            # the stream is UTF-8 whatever the system's code page (Windows: GBK/CP936 would fail on Chinese)
            process = subprocess.Popen(
                argv, cwd=workspace if workspace.is_dir() else None, env=dict(env) if env is not None else None,
                stdin=subprocess.PIPE if not claude and on_stdin else subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=errors,
                text=True, encoding="utf-8", errors="replace",
            )
        except OSError as error:
            return False, words("The AI assistant could not start: {{error}}", error=error)
        if not claude and on_stdin:
            threading.Thread(target=_feed, args=(process, prompt), daemon=True).start()
        # the timer says it stopped the agent: a killed process's return code is negative on POSIX, 1 on Windows
        timed_out = threading.Event()

        def stop() -> None:
            timed_out.set()
            process.kill()

        timer = threading.Timer(limit, stop)
        timer.start()
        last = ""
        wrote = False
        phase = 0
        try:
            assert process.stdout is not None
            for line in process.stdout:
                line = line.strip()
                if not line:
                    continue
                last = line
                if claude:
                    for said, at in _claude_steps(line, wrote):
                        wrote = wrote or at == 2
                        phase = max(phase, at)
                        reporter.step(said, phase)
            process.wait()
        finally:
            timer.cancel()
        if timed_out.is_set():
            return False, words("The AI was not done after {{minutes}} minutes and was stopped", minutes=max(1, round(limit / 60)))
        ok, message = parse_result(last) if claude else (bool(last), last[-500:])
        if process.returncode != 0:
            ok = False
            if not message:
                errors.seek(0)
                message = errors.read().strip()[-300:]
                if not message:
                    return False, words("The AI assistant stopped unexpectedly ({{code}})", code=process.returncode)
    if not message:
        return False, words("The AI did not say what it did")
    return ok, message


def _feed(process: subprocess.Popen, prompt: str) -> None:
    try:
        assert process.stdin is not None
        process.stdin.write(prompt)
        process.stdin.close()
    except (OSError, ValueError):
        pass  # the agent did not read it all: its own answer says what it made of that


def _claude_steps(line: str, wrote: bool) -> list[tuple[Words, int]]:
    """The tool calls in one line of Claude Code's stream, each as (a step in a person's words, its stage)."""
    try:
        event = json.loads(line)
    except json.JSONDecodeError:
        return []
    if not isinstance(event, dict) or event.get("type") != "assistant":
        return []
    content = (event.get("message") or {}).get("content") or []
    steps = []
    for block in content if isinstance(content, list) else []:
        if isinstance(block, dict) and block.get("type") == "tool_use":
            if _reports_itself(block):
                continue  # `sca request step`: the agent's own words reach the page through the editor, once
            said, at = describe_step(str(block.get("name", "")), block.get("input") or {}, wrote)
            wrote = wrote or at == 2
            steps.append((said, at))
    return steps


def _reports_itself(block: Mapping[str, Any]) -> bool:
    command = str((block.get("input") or {}).get("command", "")) if block.get("name") == "Bash" else ""
    return command.strip().startswith("sca request")


def finish_unless_done(reporter: Any, ok: bool, message: str | Words) -> None:
    """End the request with the agent's sentence, unless it ended it itself (``sca request done``); the editor refuses that."""
    from .words import spoken

    text = spoken(message) if isinstance(message, dict) else message
    try:
        reporter.finish(ok, text)
    except (OSError, TimeoutError) as error:
        print(f"[sca request] could not tell the editor request {reporter.id} ended: {error}", file=sys.stderr)


def serve(
    url: str, editor: Mapping[str, str], workspace: Path, *, cmd: str | None = None, claude: bool | None = None,
    agent: str = "", model: str | None = None, once: bool = False, say: Callable[[str], None] = print,
) -> int:
    """Answer the editor's requests one after another with an agent command, until stopped (or after one: *once*)."""
    command, is_claude = agent_command(cmd)
    if command is None:
        raise ValueError("no agent command: install Claude Code (`claude`), or name one with --cmd \"<command reading the prompt on stdin>\"")
    is_claude = is_claude if claude is None else claude
    name = agent or ("claude-code" if is_claude else Path(command[0]).name)
    model = model or os.environ.get("SCA_AGENT_MODEL")
    say(f"listening for requests at {url} with {' '.join(command)} (Ctrl+C stops)")
    while True:
        task = next_task(url, agent=name)
        if task is None:
            continue
        request = task["request"]
        say(f"request {request['id']}: {request['note']}")
        reporter = Reporter(url, int(request["id"]))
        env = agent_env(int(request["id"]), editor, workspace / ".sca-editor" / "bin")
        ok, message = run_task(task, reporter, command, claude=is_claude, env=env, model=model)
        finish_unless_done(reporter, ok, message)
        say(f"request {request['id']}: {'done' if ok else 'failed'}")
        if once:
            return 0


__all__ = [
    "ALLOWED_TOOLS", "DENIED_TOOLS", "Reporter", "agent_command", "agent_env", "describe_step", "events",
    "finish_unless_done", "next_task", "parse_result", "run_task", "serve",
]
