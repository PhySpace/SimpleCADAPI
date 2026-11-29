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
_KIND_WORD = {"face": "面", "edge": "边", "vertex": "顶点", "solid": "实体", "component": "组件"}
PHASES = ("理解需求", "查看零件", "修改模型", "检查结果", "完成")
"""The stages a request goes through, for the page's progress bar (an agent cannot say how many steps it will take)."""
MAX_STEPS = 12


def describe_step(tool: str, tool_input: Mapping[str, Any], wrote: bool) -> tuple[str, int]:
    """One tool call of the agent in a person's words, and the stage it belongs to (an index of PHASES)."""
    if tool == "Bash":
        command = str(tool_input.get("command", "")).strip()
        words = command.split()
        if command.startswith("sca cell ls"):
            return ("检查有没有报错", 3) if wrote else ("查看零件有哪些步骤", 1)
        if command.startswith("sca cell get"):
            return (f"读第 {words[3]} 步的代码" if len(words) > 3 else "读一步的代码"), 1
        if command.startswith("sca cell insert"):
            return "写入新的一步", 2
        if command.startswith("sca cell put"):
            return (f"修改第 {words[3]} 步" if len(words) > 3 else "修改一步"), 2
        if command.startswith("sca cell run"):
            return "重新运行，检查结果", 3
        if command.startswith("sca snapshot"):
            return "查看你选中了什么", 1
        if command.startswith("sca ops"):
            return "查 SimpleCAD 的用法", 1
        return "运行命令", 1
    if tool == "Skill":
        return "阅读 SimpleCAD 使用手册", 0
    if tool in ("Read", "Glob", "Grep"):
        return "查阅资料", 1
    return f"使用工具 {tool}", 1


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
own params cell as scad.var(...) with a Chinese comment and label (`# ui: slider(min, max, step=..., label="中文名")`), then \
a feature cell headed `# ---- feature: <name> (<role>) ----` that reads them (<role> is one of build, add, subtract, \
modifier, intersect). Right under that header write two comment lines for the person, in plain Chinese: \
`# 名称：<2–6 个字，比如 法兰、居中、凸台>` and `# 说明：<一句话，这一步做了什么>`. When you change an existing feature cell, \
keep those two lines true (add them if it has none). Keep design intent: derive positions and sizes \
from the existing parameters instead of hard-coding coordinates wherever you can.

When done, run `sca cell ls` and make sure no cell has an error; fix it if one does.
Finish with ONE short sentence in Chinese for the person: what you changed, and which new sliders they can tune. If you \
could not do it, say why in one Chinese sentence.
"""


def describe_targets(items: Sequence[Mapping[str, Any]]) -> str:
    """The picked items in a person's words: "1 个面、2 条边"."""
    counts: dict[str, int] = {}
    for item in items:
        kind = str(item.get("kind", ""))
        counts[kind] = counts.get(kind, 0) + 1
    units = {"edge": "条", "face": "个", "vertex": "个", "solid": "个", "component": "个"}
    parts = [f"{n} {units.get(kind, '个')}{_KIND_WORD.get(kind, kind)}" for kind, n in counts.items()]
    return "、".join(parts) or "整个零件"


def agent_command() -> list[str] | None:
    """The agent executable: ``SCA_AGENT_CMD`` (split on spaces), else ``claude`` on PATH; None when there is none."""
    override = os.environ.get("SCA_AGENT_CMD")
    if override:
        return override.split()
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
                item["summary"] = "编辑器重启，这条留言被中断了，请重新发送"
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
            raise ValueError("请写一句话告诉 AI 要做什么")
        notebook = getattr(self.state, "notebook", None)
        if notebook is None:
            raise ValueError("编辑器还没有打开零件")
        picked = [dict(item) for item in items if isinstance(item, Mapping)]
        with self._lock:
            request = {
                "id": self._next,
                "note": note,
                "targets": describe_targets(picked),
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
                self._finish(request_id, False, "没有找到 AI 助手（claude 命令）：请先安装 Claude Code")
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
            errors = tempfile.TemporaryFile(mode="w+", encoding="utf-8")
            try:
                process = subprocess.Popen(argv, cwd=workspace, env=self._env(request_id), stdout=subprocess.PIPE, stderr=errors, text=True)
            except OSError as error:
                errors.close()
                self._finish(request_id, False, f"AI 助手启动失败：{error}")
                return
            timer = threading.Timer(TIMEOUT_S, process.kill)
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
            if process.returncode not in (0, None) and process.returncode < 0:
                errors.close()
                self._finish(request_id, False, f"AI 超过 {TIMEOUT_S // 60} 分钟还没做完，已停止")
                return
            ok, message = parse_result(last)
            if process.returncode != 0 and not message:
                errors.seek(0)
                message = errors.read().strip()[-300:] or f"AI 助手异常退出（{process.returncode}）"
                ok = False
            errors.close()
            self._finish(request_id, ok, message or "AI 没有说明做了什么")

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
        if features is None or not touched or Path(getattr(self.state, "notebook", notebook)) != notebook:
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
            env["PATH"] = f"{bin_dir}{os.pathsep}{env.get('PATH', '')}"
        except OSError:
            pass  # an installed `sca` on PATH does the same
        return env

    def _finish(self, request_id: int, ok: bool, message: str) -> None:
        with self._lock:
            request = next((item for item in self.items if item["id"] == request_id), None)
            if request is None:
                return
            request["state"] = "done" if ok else "failed"
            request["summary"] = message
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


__all__ = ["PHASES", "AgentRequests", "describe_step", "ALLOWED_TOOLS", "DENIED_TOOLS", "agent_command", "build_prompt", "describe_targets", "parse_result"]
