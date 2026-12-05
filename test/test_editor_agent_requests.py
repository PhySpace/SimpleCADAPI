"""Requests left on picked geometry: recorded, handed to the agent with the picks as ql, and their outcome pushed to the pages.

The agent is a stand-in script (``SCA_AGENT_CMD``) that prints what ``claude -p --output-format json`` prints, so these
tests run without a coding agent and check the editor's side: the prompt, the tools it allows, the states it reports.
"""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path

import pytest

from simplecadapi.editor.agent_requests import (
    ALLOWED_TOOLS,
    DENIED_TOOLS,
    PHASES,
    AgentRequests,
    build_prompt,
    describe_step,
    describe_targets,
    parse_result,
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


def _tool(name: str, **tool_input) -> str:
    """One line of the agent's stream: an assistant message that calls a tool."""
    return json.dumps({"type": "assistant", "message": {"content": [{"type": "tool_use", "name": name, "input": tool_input}]}})


def _agent(tmp_path: Path, body: str, steps: tuple[str, ...] = ()) -> str:
    """A stand-in agent: records its argv, prints its tool calls as stream lines, then *body* (the result line)."""
    script = tmp_path / "agent.py"
    script.write_text(
        "import json, sys, pathlib\n"
        f"pathlib.Path({str(tmp_path / 'argv.json')!r}).write_text(json.dumps(sys.argv[1:]))\n"
        "import os\n"
        f"pathlib.Path({str(tmp_path / 'tag.txt')!r}).write_text(os.environ.get('SCA_AGENT_REQUEST', ''))\n"
        + "".join(f"print({line!r}, flush=True)\n" for line in steps)
        + f"print({body!r})\n",
        encoding="utf-8",
    )
    return f"{sys.executable} {script}"


def _wait(service: AgentRequests, request_id: int, timeout: float = 20.0) -> dict:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        item = next(r for r in service.list() if r["id"] == request_id)
        if item["state"] != "working":
            return item
        time.sleep(0.05)
    raise AssertionError("the request never finished")


def test_the_picked_items_are_described_in_a_persons_words():
    assert describe_targets([TOP_FACE]) == "1 face"
    assert describe_targets([TOP_FACE, {"kind": "edge"}, {"kind": "edge"}]) == "1 face, 2 edges"
    assert describe_targets([]) == "the whole part"
    assert target_counts([TOP_FACE, {"kind": "edge"}, {"kind": "edge"}]) == {"face": 1, "edge": 2}


def test_the_prompt_carries_the_request_and_the_picks_as_ql(tmp_path):
    prompt = build_prompt(tmp_path / "plate.py", tmp_path, "  加一个凸台  ", [TOP_FACE])
    assert "加一个凸台" in prompt
    assert "scad.ql.faces()" in prompt and "selected_face" in prompt
    assert "sca cell insert" in prompt and "selection" in prompt


def test_the_agents_answer_is_read_from_its_json_or_its_text():
    assert parse_result(json.dumps({"result": "加了凸台", "is_error": False})) == (True, "加了凸台")
    assert parse_result(json.dumps({"result": "做不到", "is_error": True})) == (False, "做不到")
    assert parse_result("plain words") == (True, "plain words")
    assert parse_result("") == (False, "")


def test_the_agents_tool_calls_become_steps_in_a_persons_words_with_their_stage():
    assert describe_step("Skill", {}, False) == (words("Reading the SimpleCAD manual"), 0)
    assert describe_step("Bash", {"command": "sca cell get 15"}, False) == (words("Reading the code of step {{n}}", n=15), 1)
    assert describe_step("Bash", {"command": "sca cell put 15 <<'EOF'"}, False) == (words("Changing step {{n}}", n=15), 2)
    assert describe_step("Bash", {"command": "sca cell insert --after 9"}, False) == (words("Writing a new step"), 2)
    assert describe_step("Bash", {"command": "sca cell ls"}, False) == (words("Looking at the part's steps"), 1)
    assert describe_step("Bash", {"command": "sca cell ls"}, True) == (words("Checking for errors"), 3)
    assert spoken(words("Reading the code of step {{n}}", n=15)) == "Reading the code of step 15"


def test_a_request_runs_the_agent_with_only_the_editors_cell_commands_and_reports_done(tmp_path, monkeypatch):
    steps = (_tool("Skill", skill="simplecadapi"), _tool("Bash", command="sca cell get 9"),
             _tool("Bash", command="sca cell insert --after 9"), _tool("Bash", command="sca cell ls"))
    result = json.dumps({"type": "result", "result": "在顶面上加了凸台，可调「凸台外径」", "is_error": False})
    monkeypatch.setenv("SCA_AGENT_CMD", _agent(tmp_path, result, steps))
    state = _State(tmp_path)
    service = AgentRequests(state)

    made = service.submit("加一个凸台", [TOP_FACE])
    assert made["state"] == "working" and made["targets"] == "1 face" and made["counts"] == {"face": 1}
    done = _wait(service, made["id"])

    assert done["state"] == "done" and "凸台" in done["summary"]
    argv = json.loads((tmp_path / "argv.json").read_text())
    assert argv[0] == "-p" and "加一个凸台" in argv[1]
    allowed = argv[argv.index("--allowedTools") + 1 : argv.index("--disallowedTools")]
    assert allowed == list(ALLOWED_TOOLS) and "Edit" not in allowed and "Write" not in allowed
    assert set(DENIED_TOOLS) <= set(argv[argv.index("--disallowedTools") + 1 :])
    assert [spoken(step) for step in done["steps"]] == [
        "Reading the SimpleCAD manual", "Reading the code of step 9", "Writing a new step", "Checking for errors"]
    assert done["phase"] == len(PHASES) - 1 and done["phases"] == list(PHASES)
    pushed = [m["request"] for m in state.hub.messages if m["type"] == "request"]
    assert [r["phase"] for r in pushed] == [0, 0, 1, 2, 3, 4]  # the bar only moves forward, step by step
    assert pushed[-1]["state"] == "done" and all(r["state"] == "working" for r in pushed[:-1])
    assert argv[argv.index("--output-format") + 1] == "stream-json" and "--verbose" in argv
    assert json.loads((state.snapshot_dir / "requests.json").read_text())[0]["state"] == "done"
    assert (state.snapshot_dir / "bin" / "sca").exists()  # the agent's `sca` is this editor's SDK
    assert (tmp_path / "tag.txt").read_text() == str(made["id"])  # its `sca cell` commands say which request they serve


def test_an_agent_that_fails_is_reported_with_its_reason(tmp_path, monkeypatch):
    monkeypatch.setenv("SCA_AGENT_CMD", _agent(tmp_path, json.dumps({"result": "这个面不是平面，没法加凸台", "is_error": True})))
    service = AgentRequests(_State(tmp_path))
    done = _wait(service, service.submit("加一个凸台", [TOP_FACE])["id"])
    assert done["state"] == "failed" and "不是平面" in done["summary"]


def test_an_empty_request_is_refused_before_any_agent_runs(tmp_path):
    service = AgentRequests(_State(tmp_path))
    with pytest.raises(ValueError, match="one sentence"):
        service.submit("   ", [TOP_FACE], run=False)
    assert service.list() == []


def test_an_agent_that_writes_a_lot_to_stderr_still_finishes(tmp_path, monkeypatch):
    """More than a pipe holds (~64 KB) on stderr while stdout streams: the run must not stall until the timeout."""
    script = tmp_path / "noisy.py"
    result = json.dumps({"type": "result", "result": "做完了", "is_error": False})
    script.write_text(
        "import sys\n"
        "sys.stderr.write('warning ' * 40000)\n"  # ~320 KB
        "sys.stderr.flush()\n"
        f"print({result!r})\n",
        encoding="utf-8",
    )
    monkeypatch.setenv("SCA_AGENT_CMD", f"{sys.executable} {script}")
    service = AgentRequests(_State(tmp_path))
    done = _wait(service, service.submit("加一个凸台", [TOP_FACE])["id"], timeout=15.0)
    assert done["state"] == "done" and done["summary"] == "做完了"


def test_request_ids_go_on_after_a_restart_and_a_request_cut_short_says_so(tmp_path, monkeypatch):
    monkeypatch.setenv("SCA_AGENT_CMD", _agent(tmp_path, json.dumps({"type": "result", "result": "好了", "is_error": False})))
    state = _State(tmp_path)
    first = AgentRequests(state)
    _wait(first, first.submit("加一个凸台", [TOP_FACE])["id"])
    first.submit("再加一个", [TOP_FACE], run=False)  # still "working" when the editor stops

    again = AgentRequests(state)  # the editor restarted
    kept = again.list()
    assert [r["id"] for r in kept] == [1, 2]
    assert kept[0]["state"] == "done"
    assert kept[1]["state"] == "failed" and "cut this request short" in kept[1]["summary"]
    assert kept[1]["reason"]["text"].startswith("The editor restarted")
    assert again.submit("第三条", [TOP_FACE], run=False)["id"] == 3  # never an id a page has seen


def test_a_steps_name_and_note_for_a_person_are_read_from_its_comment_lines():
    from simplecadapi.editor.gui_features import feature_words

    code = "# ---- feature: flange (build) ----\n# 名称：法兰\n# 说明：带凸台和 6 个螺栓孔的法兰\nflange = 1\n"
    assert feature_words(code) == ("法兰", "带凸台和 6 个螺栓孔的法兰")
    assert feature_words("# ---- feature: a (build) ----\na = 1\n") == (None, None)
    assert feature_words("# name: Flange\n# note: a flange\n") == ("Flange", "a flange")


def test_without_a_note_line_a_steps_first_plain_comment_says_what_it_does():
    from simplecadapi.editor.gui_features import feature_words

    code = (
        "# ---- feature: flange (build) ----\n"
        "# gui: {\"spec\": \"box\"}\n"
        "# 法兰 = 圆盘 + 中间凸台，再打中心通孔\n"
        "_t = 1  # noqa: F841\n"
        "# 中心通孔：切穿\n"
    )
    assert feature_words(code) == (None, "法兰 = 圆盘 + 中间凸台，再打中心通孔")
    assert feature_words("# ---- feature: a (build) ----\n# 名称：甲\n# 说明：一句话\n# 别的注释\n") == ("甲", "一句话")
    assert feature_words("# 名称：甲\n# 后面这句才是说明\n") == ("甲", "后面这句才是说明")


def test_the_prompt_asks_the_agent_for_a_name_and_a_note_and_the_known_roles(tmp_path):
    from simplecadapi.editor.gui_features import feature_words

    prompt = build_prompt(tmp_path / "plate.py", tmp_path, "加一个凸台", [TOP_FACE])
    assert "# name: <" in prompt and "# note: <" in prompt
    # and what it writes is read back as the step's name and note
    assert feature_words("# ---- feature: boss (add) ----\n# name: 凸台\n# note: 在顶面加一个凸台\nboss = 1\n") == ("凸台", "在顶面加一个凸台")
    assert "modifier" in prompt


class _Features:
    def __init__(self) -> None:
        self.calls: list[dict] = []

    def record_changes(self, before, after, *, only=None):
        self.calls.append({"before": before, "after": after, "only": only})
        return 0


def test_only_the_cells_the_agents_own_commands_touched_go_into_its_undo_step(tmp_path):
    state = _State(tmp_path)
    state.features = _Features()
    state.cells = [{"id": "a", "code": "a = 1"}, {"id": "b", "code": "b = 2"}]
    service = AgentRequests(state)
    service.touch("7", {"a"})
    service.touch(7, {"n"})
    service._record_changes(7, [{"id": "a", "code": "a = 0"}], state.notebook)
    assert state.features.calls[-1]["only"] == {"a", "n"}

    # nothing touched (the agent changed nothing, or only the person edited meanwhile): nothing is recorded
    service._record_changes(8, [{"id": "a", "code": "a = 0"}], state.notebook)
    assert len(state.features.calls) == 1


@pytest.mark.parametrize("tag", [None, "7"])
def test_sca_sends_the_request_id_of_the_agent_that_runs_it_and_nothing_without_one(tag, monkeypatch):
    # the real `sca` call, not a stand-in: it must work with and without the variable the editor sets for its agent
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


def test_an_agent_cut_off_by_the_timeout_is_reported_as_timed_out(tmp_path, monkeypatch):
    """The timer's own flag says it stopped the agent (a killed process's return code is 1 on Windows, not negative)."""
    import simplecadapi.editor.agent_requests as module

    script = tmp_path / "slow.py"
    script.write_text("import time\ntime.sleep(30)\n", encoding="utf-8")
    monkeypatch.setenv("SCA_AGENT_CMD", f"{sys.executable} {script}")
    monkeypatch.setattr(module, "TIMEOUT_S", 0.5)
    service = AgentRequests(_State(tmp_path))
    done = _wait(service, service.submit("加一个凸台", [TOP_FACE])["id"], timeout=15.0)
    assert done["state"] == "failed" and done["reason"]["text"].startswith("The AI was not done after")


def test_the_agents_stream_is_read_as_utf8_whatever_the_locale(tmp_path, monkeypatch):
    """Chinese in the stream decodes as UTF-8 (on Windows the default code page would be GBK)."""
    script = tmp_path / "utf8.py"
    result = json.dumps({"type": "result", "result": "已在顶面加了凸台", "is_error": False}, ensure_ascii=False)
    script.write_text(f"import sys\nsys.stdout.buffer.write(({result!r} + '\\n').encode('utf-8'))\n", encoding="utf-8")
    monkeypatch.setenv("SCA_AGENT_CMD", f"{sys.executable} {script}")
    monkeypatch.setenv("PYTHONIOENCODING", "latin-1")  # a locale that is not UTF-8 must not matter
    service = AgentRequests(_State(tmp_path))
    done = _wait(service, service.submit("加一个凸台", [TOP_FACE])["id"])
    assert done["state"] == "done" and done["summary"] == "已在顶面加了凸台"


def test_the_agent_command_is_split_as_a_shell_would(tmp_path, monkeypatch):
    from simplecadapi.editor.agent_requests import agent_command

    monkeypatch.setenv("SCA_AGENT_CMD", f'"{tmp_path / "my agent"}" --flag')
    assert agent_command() == [str(tmp_path / "my agent"), "--flag"]
