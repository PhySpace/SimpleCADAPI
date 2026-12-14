"""Requests left on picked geometry: queued by the editor, taken by whatever agent subscribes, their outcome pushed to pages.

The editor no longer starts an agent itself (agent_requests.py): it publishes the requests (server-sent events) and any
agent claims one, edits with ``sca cell`` and ends it.  ``sca request serve`` (agent_bridge.py) is one such agent; its
tests use a stand-in script that prints what ``claude -p --output-format stream-json`` prints, so they run without one.
"""

from __future__ import annotations

import json
import sys
import threading
import time
from pathlib import Path

import pytest

from simplecadapi.editor.agent_bridge import (
    ALLOWED_TOOLS,
    DENIED_TOOLS,
    agent_command,
    agent_env,
    describe_step,
    finish_unless_done,
    parse_result,
    run_task,
)
from simplecadapi.editor.agent_requests import (
    PHASES,
    AgentRequests,
    RequestRefused,
    build_prompt,
    describe_targets,
    spoken,
    target_counts,
    words,
)

TOP_FACE = {
    "kind": "face",
    "properties": {"centroid": [0.0, 0.0, 10.0], "area": 1200.0, "normal": [0.0, 0.0, 1.0]},
    "geometry": {"type": "plane", "normal": [0.0, 0.0, 1.0]},
}


class _Hub:
    def __init__(self) -> None:
        self.messages: list[dict] = []

    def broadcast(self, message: dict) -> None:
        self.messages.append(message)


class _State:
    def __init__(self, root: Path) -> None:
        self.workspace = root
        self.notebook = root / "plate.py"
        self.notebook.write_text("# a notebook\n", encoding="utf-8")
        self.snapshot_dir = root / ".sca-editor"
        self.hub = _Hub()


class _Features:
    def __init__(self) -> None:
        self.calls: list[dict] = []

    def record_changes(self, before, after, *, only=None):
        self.calls.append({"before": before, "after": after, "only": only})
        return 0


class _Reporter:
    """What the bridge would tell the editor, kept for the test."""

    def __init__(self, service: AgentRequests | None = None, request_id: int = 1) -> None:
        self.steps: list[tuple] = []
        self.ended: list[tuple] = []
        self.service, self.id = service, request_id

    def step(self, said, phase=None) -> None:
        self.steps.append((said, phase))
        if self.service is not None:
            self.service.step(self.id, said, phase)

    def finish(self, ok, summary) -> dict:
        self.ended.append((ok, summary))
        if self.service is None:
            return {"ok": True}
        try:
            return self.service.finish(self.id, ok, summary)
        except RequestRefused as error:
            return {"ok": False, "error": str(error)}


def _tool(name: str, **tool_input) -> str:
    """One line of Claude Code's stream: an assistant message that calls a tool."""
    return json.dumps({"type": "assistant", "message": {"content": [{"type": "tool_use", "name": name, "input": tool_input}]}})


def _agent(tmp_path: Path, body: str, steps: tuple[str, ...] = ()) -> list[str]:
    """A stand-in agent: records its argv, its request id and its stdin, prints its tool calls as stream lines, then *body*."""
    script = tmp_path / "agent.py"
    script.write_text(
        "import json, os, sys, pathlib\n"
        f"pathlib.Path({str(tmp_path / 'argv.json')!r}).write_text(json.dumps(sys.argv[1:]))\n"
        f"pathlib.Path({str(tmp_path / 'tag.txt')!r}).write_text(os.environ.get('SCA_AGENT_REQUEST', ''))\n"
        f"pathlib.Path({str(tmp_path / 'stdin.txt')!r}).write_text('' if sys.stdin is None or sys.stdin.closed else sys.stdin.read(), encoding='utf-8')\n"
        + "".join(f"print({line!r}, flush=True)\n" for line in steps)
        + f"print({body!r})\n",
        encoding="utf-8",
    )
    return [sys.executable, str(script)]


def _task(tmp_path: Path, request_id: int = 1) -> dict:
    return {"request": {"id": request_id}, "prompt": build_prompt(tmp_path / "plate.py", tmp_path, "加一个凸台", [TOP_FACE], (), request_id), "workspace": str(tmp_path)}


# -- the editor's side: a queue and a claim ------------------------------------------------------------------------------
def test_the_picked_items_are_described_in_a_persons_words():
    assert describe_targets([TOP_FACE]) == "1 face"
    assert describe_targets([TOP_FACE, {"kind": "edge"}, {"kind": "edge"}]) == "1 face, 2 edges"
    assert describe_targets([]) == "the whole part"
    assert target_counts([TOP_FACE, {"kind": "edge"}, {"kind": "edge"}]) == {"face": 1, "edge": 2}


def test_the_prompt_carries_the_request_the_picks_as_ql_and_how_to_end_it(tmp_path):
    prompt = build_prompt(tmp_path / "plate.py", tmp_path, "  加一个凸台  ", [TOP_FACE], (), 7)
    assert "加一个凸台" in prompt
    assert "scad.ql.faces()" in prompt and "selected_face" in prompt
    assert "sca cell insert" in prompt and "selection" in prompt
    assert 'sca request done 7 "' in prompt and 'sca request fail 7 "' in prompt and "sca request step 7" in prompt
    # every agent is told to report each stage (only Claude Code's stream is read by the bridge; others say it themselves)
    assert all(f"sca request step 7 " in line and f"--phase {n}" in line for n, line in zip((1, 2, 3), [
        next(line for line in prompt.splitlines() if f"--phase {n}" in line) for n in (1, 2, 3)]))


def test_a_request_waits_for_an_agent_and_no_agent_is_started(tmp_path):
    state = _State(tmp_path)
    service = AgentRequests(state)
    heard: list[dict] = []
    service.subscribe(heard.append)
    assert state.hub.messages[-1] == {"type": "agents", "count": 1}  # the pages know an agent listens

    made = service.submit("加一个凸台", [TOP_FACE])
    assert made["state"] == "waiting" and made["targets"] == "1 face" and made["counts"] == {"face": 1}
    assert "items" not in made  # the raw picks go to the agent with the task, not to every page
    assert heard[-1]["type"] == "request" and heard[-1]["request"]["state"] == "waiting"
    assert json.loads((state.snapshot_dir / "requests.json").read_text())[0]["state"] == "waiting"

    service.unsubscribe(heard.append)
    assert state.hub.messages[-1] == {"type": "agents", "count": 0}


def test_an_agent_claims_reports_and_finishes_a_request(tmp_path):
    state = _State(tmp_path)
    state.features = _Features()
    state.cells = [{"id": "a", "code": "# ---- params ----\na = 1"}]
    service = AgentRequests(state)
    made = service.submit("加一个凸台", [TOP_FACE])

    task = service.claim(agent="my-agent")
    assert task["request"]["id"] == made["id"] and task["request"]["state"] == "working" and task["request"]["agent"] == "my-agent"
    assert "selected_face" in task["selection"] and task["items"][0]["kind"] == "face"
    assert task["cells"] == ["1: params"] and "加一个凸台" in task["prompt"]

    service.step(made["id"], "正在看零件", 1)
    service.step(made["id"], words("Writing a new step"))
    service.touch(None, {"a"})  # an outside cell command without a request id: the working request's
    working = service.list()[0]
    assert working["phase"] == 2 and working["steps"] == ["正在看零件", words("Writing a new step")]

    state.cells = [{"id": "a", "code": "a = 2"}]
    done = service.finish(made["id"], True, "在顶面加了凸台，可调「凸台外径」")
    assert done["state"] == "done" and done["phase"] == len(PHASES) - 1
    assert state.features.calls[-1]["only"] == {"a"}  # one undo step, only its own cells
    with pytest.raises(RequestRefused, match="not being worked on"):
        service.finish(made["id"], True, "again")


def test_one_request_is_worked_on_at_a_time_and_a_taken_one_is_not_taken_twice(tmp_path):
    service = AgentRequests(_State(tmp_path))
    with pytest.raises(RequestRefused, match="No request is waiting") as none:
        service.claim()
    assert none.value.status == 404
    first, second = service.submit("一", []), service.submit("二", [])
    assert service.claim(first["id"])["request"]["id"] == first["id"]
    with pytest.raises(RequestRefused, match="one at a time"):
        service.claim()
    service.finish(first["id"], False, "做不到")
    with pytest.raises(RequestRefused, match="already taken"):
        service.claim(first["id"])
    assert service.claim()["request"]["id"] == second["id"]


def test_a_waiting_request_can_be_taken_back_but_not_one_being_worked_on(tmp_path):
    service = AgentRequests(_State(tmp_path))
    first, second = service.submit("一", []), service.submit("二", [])
    gone = service.cancel(first["id"])
    assert gone["state"] == "failed" and gone["reason"]["text"] == "You took this request back"
    service.claim()
    with pytest.raises(RequestRefused, match="already on it"):
        service.cancel(second["id"])


def test_a_request_about_a_part_no_longer_open_fails_and_the_next_one_is_taken(tmp_path):
    state = _State(tmp_path)
    service = AgentRequests(state)
    old = service.submit("一", [])
    state.notebook = tmp_path / "other.py"
    new = service.submit("二", [])
    assert service.claim()["request"]["id"] == new["id"]
    assert service.list()[0]["state"] == "failed" and "no longer open" in service.list()[0]["summary"]
    assert old["id"] == 1


def test_an_agent_that_goes_silent_loses_the_request(tmp_path, monkeypatch):
    import simplecadapi.editor.agent_requests as module

    monkeypatch.setattr(module, "TIMEOUT_S", 60)
    service = AgentRequests(_State(tmp_path))
    made = service.submit("一", [])
    service.claim()
    service.expire(now=time.monotonic() + 30)
    assert service.list()[0]["state"] == "working"
    service.expire(now=time.monotonic() + 120)
    done = service.list()[0]
    assert done["state"] == "failed" and done["reason"]["text"].startswith("The AI said nothing for")
    assert made["id"] == done["id"]


def test_request_ids_go_on_after_a_restart_a_waiting_one_still_waits_and_a_working_one_says_it_was_cut(tmp_path):
    state = _State(tmp_path)
    first = AgentRequests(state)
    first.submit("一", [])
    first.submit("二", [])
    first.claim(1)

    again = AgentRequests(state)  # the editor restarted
    kept = again.list()
    assert [r["id"] for r in kept] == [1, 2]
    assert kept[0]["state"] == "failed" and kept[0]["reason"]["text"].startswith("The editor restarted")
    assert kept[1]["state"] == "waiting"
    assert again.submit("三", [])["id"] == 3  # never an id a page has seen


def test_an_empty_request_is_refused(tmp_path):
    service = AgentRequests(_State(tmp_path))
    with pytest.raises(ValueError, match="one sentence"):
        service.submit("   ", [TOP_FACE])
    assert service.list() == []


def test_outside_cell_commands_while_no_request_is_worked_on_belong_to_nobody(tmp_path):
    state = _State(tmp_path)
    state.features = _Features()
    service = AgentRequests(state)
    service.touch(None, {"a"})
    assert service._touched == {}
    service.touch("7", {"a"})
    service.touch(7, {"n"})
    service._record_changes(7, [{"id": "a", "code": "a = 0"}], state.notebook)
    assert state.features.calls[-1]["only"] == {"a", "n"}


def test_a_closed_notebook_drops_the_undo_step_without_an_error(tmp_path):
    """The person closed the notebook while the agent ran (state.notebook is None): nothing to record, and no TypeError."""
    state = _State(tmp_path)
    state.features = _Features()
    state.cells = [{"id": "a", "code": "a = 1"}]
    service = AgentRequests(state)
    service.touch(3, {"a"})
    notebook = state.notebook
    state.notebook = None
    service._record_changes(3, [{"id": "a", "code": "a = 0"}], notebook)
    assert state.features.calls == []


@pytest.mark.parametrize("tag", [None, "7"])
def test_sca_sends_the_request_id_of_the_agent_that_runs_it_and_nothing_without_one(tag, monkeypatch):
    # the real `sca` call, not a stand-in: it must work with and without the variable an agent's bridge sets
    import io

    from simplecadapi.editor import cli

    sent = {}

    class Opener:
        def open(self, request, timeout=None):
            sent.update({k.lower(): v for k, v in request.header_items()})
            return io.BytesIO(b'{"ok": true}')

    monkeypatch.setattr(cli, "_opener", lambda: Opener())
    if tag is None:
        monkeypatch.delenv("SCA_AGENT_REQUEST", raising=False)
    else:
        monkeypatch.setenv("SCA_AGENT_REQUEST", tag)
    assert cli._call("http://127.0.0.1:1", "/api/cells") == {"ok": True}
    assert sent.get("x-sca-agent-request") == tag


# -- one agent: the bridge (sca request serve) ---------------------------------------------------------------------------
def test_the_agents_answer_is_read_from_its_json_or_its_text():
    assert parse_result(json.dumps({"result": "加了凸台", "is_error": False})) == (True, "加了凸台")
    assert parse_result(json.dumps({"result": "做不到", "is_error": True})) == (False, "做不到")
    assert parse_result("plain words") == (True, "plain words")
    assert parse_result("") == (False, "")


def test_claude_codes_tool_calls_become_steps_in_a_persons_words_with_their_stage():
    assert describe_step("Skill", {}, False) == (words("Reading the SimpleCAD manual"), 0)
    assert describe_step("Bash", {"command": "sca cell get 15"}, False) == (words("Reading the code of step {{n}}", n=15), 1)
    assert describe_step("Bash", {"command": "sca cell put 15 <<'EOF'"}, False) == (words("Changing step {{n}}", n=15), 2)
    assert describe_step("Bash", {"command": "sca cell insert --after 9"}, False) == (words("Writing a new step"), 2)
    assert describe_step("Bash", {"command": "sca cell ls"}, False) == (words("Looking at the part's steps"), 1)
    assert describe_step("Bash", {"command": "sca cell ls"}, True) == (words("Checking for errors"), 3)
    assert spoken(words("Reading the code of step {{n}}", n=15)) == "Reading the code of step 15"


def test_an_agents_own_progress_report_is_not_said_twice():
    from simplecadapi.editor.agent_bridge import _claude_steps

    line = json.dumps({"type": "assistant", "message": {"content": [
        {"type": "tool_use", "name": "Bash", "input": {"command": 'sca request step 3 "正在看零件" --phase 1'}},
        {"type": "tool_use", "name": "Bash", "input": {"command": "sca cell ls"}},
    ]}})
    assert _claude_steps(line, False) == [(words("Looking at the part's steps"), 1)]


def test_the_bridge_runs_claude_code_with_only_the_editors_commands_and_finishes_the_request(tmp_path):
    state = _State(tmp_path)
    service = AgentRequests(state)
    made = service.submit("加一个凸台", [TOP_FACE])
    task = service.claim(agent="claude-code")
    steps = (_tool("Skill", skill="simplecadapi"), _tool("Bash", command="sca cell get 9"),
             _tool("Bash", command="sca cell insert --after 9"), _tool("Bash", command="sca cell ls"))
    result = json.dumps({"type": "result", "result": "在顶面上加了凸台，可调「凸台外径」", "is_error": False})
    reporter = _Reporter(service, made["id"])
    env = agent_env(made["id"], None, state.snapshot_dir / "bin")

    ok, message = run_task(task, reporter, _agent(tmp_path, result, steps), claude=True, env=env)
    finish_unless_done(reporter, ok, message)

    done = service.list()[0]
    assert done["state"] == "done" and "凸台" in done["summary"]
    argv = json.loads((tmp_path / "argv.json").read_text())
    assert argv[0] == "-p" and "加一个凸台" in argv[1]
    allowed = argv[argv.index("--allowedTools") + 1 : argv.index("--disallowedTools")]
    assert allowed == list(ALLOWED_TOOLS) and "Edit" not in allowed and "Bash(sca request:*)" in allowed
    assert set(DENIED_TOOLS) <= set(argv[argv.index("--disallowedTools") + 1 :])
    assert argv[argv.index("--output-format") + 1] == "stream-json" and "--verbose" in argv
    assert [spoken(step) for step in done["steps"]] == [
        "Reading the SimpleCAD manual", "Reading the code of step 9", "Writing a new step", "Checking for errors"]
    assert [phase for _said, phase in reporter.steps] == [0, 1, 2, 3]  # the bar only moves forward
    assert (state.snapshot_dir / "bin" / "sca").exists()  # the agent's `sca` is this SDK
    assert (tmp_path / "tag.txt").read_text() == str(made["id"])  # its `sca cell` commands say which request they serve


def test_any_command_that_reads_the_prompt_on_stdin_can_be_the_agent(tmp_path):
    reporter = _Reporter()
    ok, message = run_task(_task(tmp_path), reporter, _agent(tmp_path, "改好了：加了凸台"), claude=False)
    assert (ok, message) == (True, "改好了：加了凸台")
    assert "加一个凸台" in (tmp_path / "stdin.txt").read_text(encoding="utf-8")
    assert json.loads((tmp_path / "argv.json").read_text()) == []  # its own flags only, nothing of Claude Code's


def test_an_agent_that_ended_the_request_itself_is_not_ended_again(tmp_path):
    service = AgentRequests(_State(tmp_path))
    made = service.submit("一", [])
    service.claim()
    service.finish(made["id"], True, "它自己说的")
    reporter = _Reporter(service, made["id"])
    finish_unless_done(reporter, True, "bridge words")
    assert service.list()[0]["summary"] == "它自己说的"


def test_an_agent_that_fails_is_reported_with_its_reason(tmp_path):
    ok, message = run_task(_task(tmp_path), _Reporter(), _agent(tmp_path, json.dumps({"result": "这个面不是平面", "is_error": True})), claude=True)
    assert not ok and "不是平面" in message


def test_an_agent_that_writes_a_lot_to_stderr_still_finishes(tmp_path):
    """More than a pipe holds (~64 KB) on stderr while stdout streams: the run must not stall until the timeout."""
    script = tmp_path / "noisy.py"
    result = json.dumps({"type": "result", "result": "做完了", "is_error": False})
    script.write_text("import sys\nsys.stderr.write('warning ' * 40000)\nsys.stderr.flush()\n" f"print({result!r})\n", encoding="utf-8")
    assert run_task(_task(tmp_path), _Reporter(), [sys.executable, str(script)], claude=True, timeout=15) == (True, "做完了")


def test_an_agent_cut_off_by_the_timeout_is_reported_as_timed_out(tmp_path):
    script = tmp_path / "slow.py"
    script.write_text("import time\ntime.sleep(30)\n", encoding="utf-8")
    ok, message = run_task(_task(tmp_path), _Reporter(), [sys.executable, str(script)], claude=True, timeout=0.5)
    assert not ok and message["text"].startswith("The AI was not done after")


def test_the_agents_stream_is_read_as_utf8_whatever_the_locale(tmp_path, monkeypatch):
    script = tmp_path / "utf8.py"
    result = json.dumps({"type": "result", "result": "已在顶面加了凸台", "is_error": False}, ensure_ascii=False)
    script.write_text(f"import sys\nsys.stdout.buffer.write(({result!r} + '\\n').encode('utf-8'))\n", encoding="utf-8")
    monkeypatch.setenv("PYTHONIOENCODING", "latin-1")  # a locale that is not UTF-8 must not matter
    assert run_task(_task(tmp_path), _Reporter(), [sys.executable, str(script)], claude=True) == (True, "已在顶面加了凸台")


def test_the_agent_command_is_split_as_a_shell_would_and_claude_is_known_by_name(tmp_path, monkeypatch):
    monkeypatch.setenv("SCA_AGENT_CMD", f'"{tmp_path / "my agent"}" --flag')
    assert agent_command() == ([str(tmp_path / "my agent"), "--flag"], False)
    assert agent_command("/opt/bin/claude --x")[1] is True
    assert agent_command("codex exec -") == (["codex", "exec", "-"], False)


# -- over HTTP: any agent, any harness -----------------------------------------------------------------------------------
def test_an_agent_subscribes_over_http_claims_and_ends_a_request(tmp_path):
    import asyncio
    import socket

    import uvicorn

    from simplecadapi.editor import agent_bridge
    from simplecadapi.editor.server import WorkspaceState, create_app

    (tmp_path / "plate.py").write_text("# a notebook\n", encoding="utf-8")
    state = WorkspaceState(tmp_path)
    state.notebook = tmp_path / "plate.py"
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    server = uvicorn.Server(uvicorn.Config(create_app(state), host="127.0.0.1", port=port, log_level="error"))
    threading.Thread(target=server.run, daemon=True).start()
    state.hub.attach_loop(asyncio.new_event_loop())
    url = f"http://127.0.0.1:{port}"
    deadline = time.monotonic() + 20
    while not server.started and time.monotonic() < deadline:
        time.sleep(0.05)
    try:
        got: dict = {}
        waiter = threading.Thread(target=lambda: got.update(task=agent_bridge.next_task(url, agent="test-agent", timeout=20)))
        waiter.start()
        deadline = time.monotonic() + 10
        while state.requests.agents == 0 and time.monotonic() < deadline:  # it listens before anything waits
            time.sleep(0.05)
        assert agent_bridge.call(url, "/api/requests")["agents"] == 1

        made = agent_bridge.call(url, "/api/requests", {"note": "加一个凸台", "items": [TOP_FACE]})["request"]
        waiter.join(20)
        task = got["task"]
        assert task["request"]["id"] == made["id"] and task["request"]["agent"] == "test-agent"
        assert "selected_face" in task["prompt"]

        assert agent_bridge.call(url, f"/api/requests/{made['id']}/step", {"step": "看零件", "phase": 1})["ok"]
        assert agent_bridge.call(url, f"/api/requests/{made['id']}/done", {"summary": "加好了"})["ok"]
        again = agent_bridge.call(url, f"/api/requests/{made['id']}/done", {"summary": "again"})
        assert not again["ok"] and "not being worked on" in again["error"]
        listed = agent_bridge.call(url, "/api/requests")["requests"]
        assert listed[0]["state"] == "done" and listed[0]["summary"] == "加好了" and listed[0]["steps"] == ["看零件"]
    finally:
        server.should_exit = True
