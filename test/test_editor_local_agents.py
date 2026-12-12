"""Connecting an agent of this computer from the page (editor/local_agents.py): found, started, stopped, remembered."""

from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path

import pytest

from simplecadapi.editor.agent_bridge import run_task
from simplecadapi.editor.local_agents import LocalAgents, Preset, is_local

posix_only = pytest.mark.skipif(os.name == "nt", reason="the stand-in launcher is a shell script")

PRESETS = (
    Preset("claude", "Claude Code", "claude", (), claude=True),
    Preset("opencode", "opencode", "opencode", ("run", "--auto"), auto_approve=True),
    Preset("agy", "agy", "agy", ("-p", "{prompt}"), auto_approve=True),
)


def _which(installed: set[str]):
    return lambda name: f"/usr/local/bin/{name}" if name in installed else None


def _launcher(tmp_path: Path, body: str = "sleep 30") -> str:
    """A stand-in for the Python that runs ``sca request serve``: it records its arguments, then *body*."""
    script = tmp_path / "launcher.sh"
    script.write_text(f'#!/bin/sh\nprintf "%s\\n" "$@" > "{tmp_path / "argv.txt"}"\n{body}\n', encoding="utf-8")
    script.chmod(0o755)
    return str(script)


def _wait(condition, seconds: float = 10) -> bool:
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if condition():
            return True
        time.sleep(0.05)
    return False


def test_only_the_agents_installed_on_this_computer_are_offered(tmp_path):
    agents = LocalAgents(tmp_path, lambda event: None, which=_which({"claude", "agy"}), presets=PRESETS)
    status = agents.status()
    assert [option["id"] for option in status["available"]] == ["claude", "agy"]
    assert status["running"] is None and status["error"] is None
    assert [option["auto_approve"] for option in status["available"]] == [False, True]  # the page warns about agy


def test_the_page_names_an_agent_and_never_a_command(tmp_path):
    agents = LocalAgents(tmp_path, lambda event: None, which=_which({"opencode"}), presets=PRESETS, python="py")
    argv = agents.command("opencode")
    assert argv[:5] == ["py", "-m", "simplecadapi.cli", "request", "serve"]
    assert argv[argv.index("--cmd") + 1] == "/usr/local/bin/opencode run --auto"
    assert argv[argv.index("-w") + 1] == str(tmp_path)
    assert "--claude" not in argv
    with pytest.raises(ValueError, match="unknown agent"):
        agents.command("rm -rf /")
    with pytest.raises(ValueError, match="not installed"):
        agents.command("agy")


def test_claude_code_is_run_with_the_bridges_limits(tmp_path):
    agents = LocalAgents(tmp_path, lambda event: None, which=_which({"claude"}), presets=PRESETS, python="py")
    assert agents.command("claude")[-1] == "--claude"


@posix_only
def test_connecting_starts_the_subscriber_remembers_it_and_disconnecting_stops_it(tmp_path):
    events: list[dict] = []
    agents = LocalAgents(tmp_path, events.append, which=_which({"opencode"}), presets=PRESETS, python=_launcher(tmp_path))
    status = agents.connect("opencode")
    assert status["running"] == "opencode" and events[-1]["running"] == "opencode"
    assert _wait(lambda: (tmp_path / "argv.txt").exists())
    assert "serve" in (tmp_path / "argv.txt").read_text()
    assert json.loads((tmp_path / ".sca-editor" / "agent.json").read_text()) == {"agent": "opencode"}
    process = agents._process
    assert process is not None and process.poll() is None

    status = agents.disconnect()
    assert status["running"] is None and events[-1]["running"] is None
    assert _wait(lambda: process.poll() is not None)
    assert status["error"] is None  # stopped on purpose: no error
    assert not (tmp_path / ".sca-editor" / "agent.json").exists()


@posix_only
def test_an_agent_that_stops_by_itself_says_why(tmp_path):
    events: list[dict] = []
    launcher = _launcher(tmp_path, 'echo "no agent command: install Claude Code"; exit 1')
    agents = LocalAgents(tmp_path, events.append, which=_which({"opencode"}), presets=PRESETS, python=launcher)
    agents.connect("opencode")
    assert _wait(lambda: agents.status()["running"] is None)
    assert "no agent command" in agents.status()["error"]
    assert events[-1]["error"] == agents.status()["error"]


@posix_only
def test_the_agent_chosen_last_time_is_connected_again_at_start_and_kept_at_shutdown(tmp_path):
    first = LocalAgents(tmp_path, lambda event: None, which=_which({"opencode"}), presets=PRESETS, python=_launcher(tmp_path))
    first.connect("opencode")
    first.close()
    assert first.remembered() == "opencode"  # shutting the editor down is not the person disconnecting it

    again = LocalAgents(tmp_path, lambda event: None, which=_which({"opencode"}), presets=PRESETS, python=_launcher(tmp_path))
    again.connect_remembered()
    try:
        assert again.status()["running"] == "opencode"
    finally:
        again.close()


def test_an_agent_remembered_but_no_longer_installed_is_not_started(tmp_path):
    (tmp_path / ".sca-editor").mkdir()
    (tmp_path / ".sca-editor" / "agent.json").write_text(json.dumps({"agent": "opencode"}))
    agents = LocalAgents(tmp_path, lambda event: None, which=_which(set()), presets=PRESETS)
    agents.connect_remembered()
    assert agents.status()["running"] is None and "not installed" in agents.status()["error"]


def test_only_a_page_of_this_computer_may_start_an_agent():
    assert is_local("127.0.0.1", {})
    assert is_local("::1", {"origin": "http://localhost:5180"})
    assert not is_local("192.168.1.20", {})
    assert not is_local("127.0.0.1", {"origin": "https://evil.example"})  # another website open in the same browser


def test_the_endpoint_refuses_a_foreign_page_and_answers_a_local_one(tmp_path):
    from starlette.testclient import TestClient

    from simplecadapi.editor.server import WorkspaceState, create_app

    state = WorkspaceState(tmp_path)
    state.local_agents = LocalAgents(tmp_path, lambda event: None, which=_which({"agy"}), presets=PRESETS)
    app = create_app(state)
    local = TestClient(app, client=("127.0.0.1", 50000))
    assert [option["id"] for option in local.get("/api/agents/local").json()["available"]] == ["agy"]
    refused = local.post("/api/agents/local", json={"action": "connect", "id": "agy"}, headers={"origin": "https://evil.example"})
    assert refused.status_code == 403
    unknown = local.post("/api/agents/local", json={"action": "connect", "id": "claude"})
    assert unknown.status_code == 400 and "not installed" in unknown.json()["error"]
    assert local.post("/api/agents/local", json={"action": "disconnect"}).json()["ok"]


def test_an_agent_that_takes_the_prompt_as_an_argument_gets_it_there(tmp_path):
    script = tmp_path / "agent.py"
    script.write_text(
        "import json, sys, pathlib\n"
        f"pathlib.Path({str(tmp_path / 'argv.json')!r}).write_text(json.dumps(sys.argv[1:]), encoding='utf-8')\n"
        "print('加好了')\n",
        encoding="utf-8",
    )
    task = {"request": {"id": 1}, "prompt": "在顶面加一个凸台", "workspace": str(tmp_path)}

    class Reporter:
        def step(self, said, phase=None):
            pass

    ok, message = run_task(task, Reporter(), [sys.executable, str(script), "-p", "{prompt}"], claude=False, timeout=15)
    assert (ok, message) == (True, "加好了")
    assert json.loads((tmp_path / "argv.json").read_text(encoding="utf-8")) == ["-p", "在顶面加一个凸台"]
