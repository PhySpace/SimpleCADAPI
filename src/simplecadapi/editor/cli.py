"""The ``sca edit`` command (see :mod:`simplecadapi.cli`).

::

    sca edit [WORKSPACE]            # open the editor on a directory of notebooks
    sca edit path/to/model.py       # ... starting at one notebook
    sca edit --port 7180 --no-browser
    sca snapshot [WORKSPACE]        # what the person has selected / is looking at
    sca viewport [WORKSPACE] [--out PATH]  # the image of what the person sees
    sca cell ls|get|put|insert|rm|run   # edit the cells of the notebook the editor has open
    sca cell open NOTEBOOK [--wait S]   # have the editor open another notebook
    sca new NAME [--kind part|assembly|sample] # a new notebook (a part starts empty); the editor lists it at once
    sca feature specs|ls|add|edit|rm|undo|redo   # the features the buttons make, from the command line
    sca sketch ls|get|put|solve|op              # edit a sketch feature's document (trim, extend, ...)
    sca request ls|watch|next|step|done|fail|cancel|serve   # answer the requests a person leaves for an AI
"""

from __future__ import annotations

import argparse
from pathlib import Path
from typing import Any

DEFAULT_PORT = 0  # the system picks a free port; the real one is in the READY line and the record


def configure(subparsers: argparse._SubParsersAction) -> None:
    parser = subparsers.add_parser(
        "edit",
        help="open the web editor on a workspace of SimpleCAD notebooks",
        description="Serve the code-first CAD editor for WORKSPACE (default: the "
        "current directory): a directory of notebooks with [tool.simplecadapi] "
        "headers, or one such notebook.  Needs the 'editor' extra.",
    )
    parser.add_argument("workspace", type=Path, nargs="?", default=Path.cwd())
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument(
        "--port", type=int, default=DEFAULT_PORT,
        help="the port to listen on (default 0: a free one the system picks).  Once listening, one line "
        "`SCA_EDITOR_READY {json}` on stdout gives the url, instance id and workspace of this editor",
    )
    parser.add_argument("--no-browser", action="store_true", help="do not open a browser tab")
    parser.set_defaults(handler=_execute, printer=lambda report: None)

    snapshot = subparsers.add_parser(
        "snapshot",
        help="print what the editor user has selected and is looking at",
        description="Print the editor's snapshot for WORKSPACE (default: the current "
        "directory) as JSON: the selection (the ql code is in the notebook's selection "
        "cell, saved in the file), the cells' state and errors, the parameter values, and "
        "the path of the viewport image (a PNG an agent can look at).  The editor keeps "
        "it in WORKSPACE/.sca-editor/ while it runs.",
    )
    snapshot.add_argument("workspace", type=Path, nargs="?", default=Path.cwd())
    snapshot.set_defaults(handler=_snapshot, printer=_print_snapshot)

    viewport = subparsers.add_parser(
        "viewport",
        help="the image of what the editor user sees, to look at or copy out",
        description="Locate the editor's viewport image (the PNG of what the person sees, "
        "kept in WORKSPACE/.sca-editor/ while the editor runs), tell its path, age and "
        "size, and with --out copy it somewhere an agent's image reader reaches.  A stale "
        "age means the page has not redrawn since then; there is no image until the page "
        "showed a model at least once.",
    )
    viewport.add_argument("workspace", type=Path, nargs="?", default=Path.cwd())
    viewport.add_argument("--out", type=Path, default=None, help="copy the PNG to this path")
    viewport.set_defaults(handler=_viewport, printer=_print_json)

    cell = subparsers.add_parser(
        "cell",
        help="read and edit the cells of a notebook through the running editor",
        description="Edit a notebook's cells through the editor that has it open: the page "
        "shows the change live (no reload) and the editor, the one writer of the file, saves "
        "it, so nothing is overwritten.  Cells are named by number (see `sca cell ls`), by key "
        "or by id.  When the editor is not running, or has another notebook open, `ls` and "
        "`get` read the file and the write commands refuse: `sca cell open NOTEBOOK` switches "
        "(or pass --open to switch and write in one step), or edit the file directly then — "
        "nothing else holds it.",
    )
    cell_sub = cell.add_subparsers(dest="cell_command", required=True)

    def common(parser: argparse.ArgumentParser) -> None:
        _pin_options(parser)
        parser.add_argument("--notebook", "-n", type=Path, default=None, help="the notebook (default: the one the editor has open)")
        parser.add_argument("--workspace", "-w", type=Path, default=None, help="the workspace the editor serves (default: found from the current directory)")

    def writable(parser: argparse.ArgumentParser) -> None:
        common(parser)
        parser.add_argument(
            "--open", action="store_true",
            help="when the editor has another notebook open, open this one first "
            "(the editor switches and the notebook's kernel restarts)",
        )
        parser.add_argument(
            "--wait", type=float, default=None,
            help="seconds to wait for a notebook opened by --open to be ready "
            "(default: SCA_EDITOR_OPEN_WAIT or 120)",
        )

    ls = cell_sub.add_parser("ls", help="list the cells with their state")
    common(ls)
    ls.add_argument("--code", action="store_true", help="include each cell's code")
    ls.set_defaults(handler=_cell_ls, printer=_print_json)
    get = cell_sub.add_parser("get", help="print one cell: its code, state, errors and output")
    common(get)
    get.add_argument("cell")
    get.set_defaults(handler=_cell_get, printer=_print_json)
    put = cell_sub.add_parser("put", help="replace a cell's code (the code comes from --file or stdin) and run it")
    writable(put)
    put.add_argument("cell")
    put.add_argument("--file", "-f", type=Path, default=None, help="read the code from this file (default: stdin)")
    put.add_argument("--no-run", action="store_true", help="save the code without running the cell")
    put.set_defaults(handler=_cell_put, printer=_print_json)
    insert = cell_sub.add_parser("insert", help="add a cell (the code comes from --file or stdin)")
    writable(insert)
    insert.add_argument("--after", default="end", help="a cell, or `start` / `end` (default)")
    insert.add_argument("--name", default=None, help="the cell's function name")
    insert.add_argument("--file", "-f", type=Path, default=None)
    insert.add_argument("--no-run", action="store_true")
    insert.set_defaults(handler=_cell_insert, printer=_print_json)
    rm = cell_sub.add_parser("rm", help="delete a cell")
    writable(rm)
    rm.add_argument("cell")
    rm.set_defaults(handler=_cell_rm, printer=_print_json)
    run = cell_sub.add_parser("run", help="run cells (default: all) and what they feed")
    writable(run)
    run.add_argument("cells", nargs="*")
    run.set_defaults(handler=_cell_run, printer=_print_json)
    open_ = cell_sub.add_parser(
        "open",
        help="have the running editor open another notebook of this workspace",
        description="Switch the editor to NOTEBOOK: the page shows it at once and its "
        "kernel restarts, so `sca cell` writes go to it.  Waits until the kernel is "
        "up so a following write does not race the boot.",
    )
    _pin_options(open_)
    open_.add_argument("notebook", type=Path, help="the notebook file (workspace-relative, or absolute inside the workspace)")
    open_.add_argument("--workspace", "-w", type=Path, default=None, help="the workspace the editor serves (default: found from the current directory)")
    open_.add_argument("--wait", type=float, default=None, help="seconds to wait for the notebook's kernel (default: SCA_EDITOR_OPEN_WAIT or 120)")
    open_.set_defaults(handler=_cell_open, printer=_print_json)

    new = subparsers.add_parser(
        "new",
        help="create a notebook in the workspace (the running editor lists it at once)",
        description="Write a new notebook from the template into WORKSPACE (default: the "
        "current directory).  A running editor on that workspace lists it without a reload.",
    )
    new.add_argument("name")
    _pin_options(new)
    new.add_argument("--kind", choices=("part", "assembly", "sample", "blank"), default="part")
    new.add_argument("--workspace", "-w", type=Path, default=None)
    new.set_defaults(handler=_new_notebook, printer=_print_json)
    _configure_features(subparsers)
    _configure_requests(subparsers)


def _configure_requests(subparsers: argparse._SubParsersAction) -> None:
    """``sca request``: the requests a person leaves on picked geometry, for any agent (agent_requests.py, agent_bridge.py)."""
    request = subparsers.add_parser(
        "request",
        help="take and answer the requests a person leaves for an AI in the editor",
        description="A person picks geometry in the editor and writes what to do with it.  The editor queues the "
        "request and publishes it (server-sent events at /api/requests/events); any agent takes it: `sca request next` "
        "waits for one and claims it (the answer holds a ready prompt), the agent edits with `sca cell` and ends it with "
        "`sca request done ID \"<one sentence>\"`.  `sca request serve` does all of that with Claude Code, or any command "
        "that reads the prompt on stdin.",
    )
    sub = request.add_subparsers(dest="request_command", required=True)

    def where(parser: argparse.ArgumentParser) -> None:
        _pin_options(parser)
        parser.add_argument("--workspace", "-w", type=Path, default=None, help="the workspace the editor serves (default: found from the current directory)")

    ls = sub.add_parser("ls", help="the requests and their state, and how many agents listen")
    where(ls)
    ls.set_defaults(handler=_request_ls, printer=_print_json)
    watch = sub.add_parser("watch", help="print the editor's request events as JSON lines, as they come (Ctrl+C stops)")
    where(watch)
    watch.set_defaults(handler=_request_watch, printer=lambda report: None)
    nxt = sub.add_parser("next", help="wait for a request and claim it; prints the task (with a ready prompt)")
    where(nxt)
    nxt.add_argument("--id", type=int, default=None, help="claim this request (default: the oldest waiting)")
    nxt.add_argument("--agent", default="", help="a name for the agent, shown to the person")
    nxt.add_argument("--timeout", type=float, default=None, help="give up after this many seconds (exit 1); default: wait")
    nxt.add_argument("--prompt", action="store_true", help="print only the prompt, not the JSON task")
    nxt.set_defaults(handler=_request_next, printer=_print_task)
    step = sub.add_parser("step", help="tell the person what the agent does now (a few words)")
    where(step)
    step.add_argument("id", type=int)
    step.add_argument("text")
    step.add_argument("--phase", type=int, default=None, help="how far it is: 1 looking, 2 changing the model, 3 checking")
    step.set_defaults(handler=_request_step, printer=_print_json)
    for name, text in (("done", "end a request: what was changed, in one sentence for the person"),
                       ("fail", "end a request that could not be done: why, in one sentence")):
        end = sub.add_parser(name, help=text)
        where(end)
        end.add_argument("id", type=int)
        end.add_argument("summary")
        end.set_defaults(handler=_request_end, printer=_print_json, ok=name == "done")
    cancel = sub.add_parser("cancel", help="take back a request no agent has claimed")
    where(cancel)
    cancel.add_argument("id", type=int)
    cancel.set_defaults(handler=_request_cancel, printer=_print_json)
    serve = sub.add_parser(
        "serve",
        help="answer requests with an agent command, one after another (default: Claude Code)",
        description="Listen for requests and run an agent for each: Claude Code (`claude -p`, allowed only the editor's "
        "commands) by default, or --cmd, a command that reads the prompt on stdin and edits with `sca cell` "
        "(SCA_AGENT_REQUEST is set for it).  It may end the request itself with `sca request done`; otherwise its "
        "output's last line does.",
    )
    where(serve)
    serve.add_argument("--cmd", default=None, help="the agent command (default: SCA_AGENT_CMD, else claude)")
    serve.add_argument("--claude", action="store_true", default=None, help="treat --cmd as Claude Code (its flags and stream)")
    serve.add_argument("--agent", default="", help="a name for the agent, shown to the person")
    serve.add_argument("--model", default=None, help="Claude Code's model (default: SCA_AGENT_MODEL, else its own)")
    serve.add_argument("--once", action="store_true", help="answer one request, then stop")
    serve.set_defaults(handler=_request_serve, printer=lambda report: None)


def _configure_features(subparsers: argparse._SubParsersAction) -> None:
    """``sca feature`` and ``sca sketch``: what the GUI does, for an agent (JSON in, JSON out, same rules as the buttons)."""

    def where(parser: argparse.ArgumentParser) -> None:
        _pin_options(parser)
        parser.add_argument("--workspace", "-w", type=Path, default=None, help="the workspace the editor serves (default: found from the current directory)")
        parser.add_argument("--notebook", "-n", type=Path, default=None)

    def jsonable(parser: argparse.ArgumentParser, name: str, what: str) -> None:
        parser.add_argument(f"--{name}", default=None, help=f"{what} as JSON, or @file.json")

    feature = subparsers.add_parser(
        "feature",
        help="add, edit, remove and undo the features the editor's buttons make",
        description="The same operations as the editor's command bar, with the same checks: every command carries the code it was "
        "made from, so a concurrent edit is refused (409), not overwritten.  `specs` lists the operations and their typed slots; "
        "values are plain JSON (lengths in mm, angles in degrees, bodies by name).  Selections are lists of picked items as the "
        "viewport sends them ({kind, properties, geometry, tags}).",
    )
    sub = feature.add_subparsers(dest="feature_command", required=True)
    specs = sub.add_parser("specs", help="the operations and their slots")
    where(specs)
    specs.add_argument("spec", nargs="?", help="one operation")
    specs.set_defaults(handler=_feature_specs, printer=_print_json)
    ls = sub.add_parser("ls", help="the features, bodies, product and defaults of the open notebook")
    where(ls)
    ls.set_defaults(handler=_feature_ls, printer=_print_json)
    add = sub.add_parser("add", help="add a feature")
    where(add)
    add.add_argument("spec")
    add.add_argument("--name", default=None)
    jsonable(add, "values", "slot values")
    jsonable(add, "selections", "picked items per selection slot")
    add.add_argument("--after", default=None, help="insert after this cell")
    add.set_defaults(handler=_feature_add, printer=_print_json)
    edit = sub.add_parser("edit", help="change the values of a GUI feature")
    where(edit)
    edit.add_argument("cell")
    jsonable(edit, "values", "slot values to change")
    jsonable(edit, "selections", "picked items per selection slot")
    edit.set_defaults(handler=_feature_edit, printer=_print_json)
    rm = sub.add_parser("rm", help="remove a feature (its params cell goes with it)")
    where(rm)
    rm.add_argument("cell")
    rm.set_defaults(handler=_feature_rm, printer=_print_json)
    for name in ("undo", "redo"):
        one = sub.add_parser(name, help=f"{name} the last GUI command")
        where(one)
        one.set_defaults(handler=_feature_history, printer=_print_json, history=name)

    sketch = subparsers.add_parser(
        "sketch",
        help="edit the document of a sketch feature: solve, trim, extend",
        description="A sketch feature is a document (plane, points, entities, constraints) inside a cell.  `op` applies one edit "
        "operation to it (a pure function of the document: ids are deterministic and the answer lists what was created, removed "
        "and dropped) and writes the result back; `--dry-run` only prints it.  Operations: trim {entity, at:[x,y], against?}, "
        "extend {entity, end:start|end, to?}, fillet_corner, chamfer_corner, project, insert_spline_anchor {spline, at:[x,y]}, "
        "remove_spline_anchor {spline, anchor}, convert_spline_to_anchors {spline}; each is the SDK function of the same name "
        "(scad.trim_rsketch, scad.insert_spline_anchor_rsketch, ...), which "
        "an agent can equally call in a notebook cell.",
    )
    ssub = sketch.add_subparsers(dest="sketch_command", required=True)
    sls = ssub.add_parser("ls", help="the sketch features")
    where(sls)
    sls.set_defaults(handler=_sketch_ls, printer=_print_json)
    sget = ssub.add_parser("get", help="print a sketch feature's document")
    where(sget)
    sget.add_argument("cell")
    sget.set_defaults(handler=_sketch_get, printer=_print_json)
    sput = ssub.add_parser("put", help="replace a sketch feature's document")
    where(sput)
    sput.add_argument("cell")
    sput.add_argument("--file", "-f", required=True, help="the document, JSON")
    sput.set_defaults(handler=_sketch_put, printer=_print_json)
    ssolve = ssub.add_parser("solve", help="solve a document (a sketch feature, or --file) and print status, dof, points, diagnostics")
    where(ssolve)
    ssolve.add_argument("cell", nargs="?")
    ssolve.add_argument("--file", "-f", default=None)
    ssolve.set_defaults(handler=_sketch_solve, printer=_print_json)
    sop = ssub.add_parser("op", help="apply an edit operation to a sketch feature's document")
    where(sop)
    sop.add_argument("cell")
    sop.add_argument("operation")
    jsonable(sop, "args", "the operation's arguments")
    sop.add_argument("--dry-run", action="store_true", help="print the result and write nothing")
    sop.set_defaults(handler=_sketch_op, printer=_print_json)


def _editor_url(args: argparse.Namespace) -> str:
    url, _notebook, _name, _editor = _session(_cell_args(args), write=True)
    assert url is not None
    return url


def _cell_args(args: argparse.Namespace) -> argparse.Namespace:
    return argparse.Namespace(
        workspace=args.workspace, notebook=args.notebook, open=False, wait=None,
        editor=getattr(args, "editor", None), instance=getattr(args, "instance", None),
    )


def _json_arg(value: str | None, what: str) -> Any:
    import json

    if value is None:
        return None
    text = Path(value[1:]).read_text(encoding="utf-8") if value.startswith("@") else value
    try:
        return json.loads(text)
    except ValueError as error:
        raise ValueError(f"{what}: not valid JSON ({error})") from error


def _feature_specs(args: argparse.Namespace) -> tuple[dict[str, Any], int]:
    report = _call(_editor_url(args), "/api/features/specs")
    if args.spec:
        found = [s for s in report["specs"] if s["id"] == args.spec]
        if not found:
            return {"error": f"unknown operation {args.spec!r}; run `sca feature specs`"}, 1
        return found[0], 0
    return {"specs": [{"id": s["id"], "group": s["group"], "label": s["label"], "slots": [x["name"] for x in s["slots"]]} for s in report["specs"]]}, 0


def _feature_ls(args: argparse.Namespace) -> tuple[dict[str, Any], int]:
    state = _call(_editor_url(args), "/api/features")
    state.pop("taken", None)
    return state, 0


def _feature_command(args: argparse.Namespace, body: dict[str, Any]) -> tuple[dict[str, Any], int]:
    report = _call(_editor_url(args), "/api/features", body)
    return report, 0 if report.get("ok") else 1


def _feature_add(args: argparse.Namespace) -> tuple[dict[str, Any], int]:
    body: dict[str, Any] = {"op": "add", "spec": args.spec, "values": _json_arg(args.values, "--values") or {}}
    if args.name:
        body["name"] = args.name
    if args.selections:
        body["selections"] = _json_arg(args.selections, "--selections")
    if args.after:
        body["after"] = args.after
    return _feature_command(args, body)


def _feature_edit(args: argparse.Namespace) -> tuple[dict[str, Any], int]:
    body: dict[str, Any] = {"op": "edit", "cell": args.cell, "values": _json_arg(args.values, "--values") or {}}
    if args.selections:
        body["selections"] = _json_arg(args.selections, "--selections")
    return _feature_command(args, body)


def _feature_rm(args: argparse.Namespace) -> tuple[dict[str, Any], int]:
    return _feature_command(args, {"op": "delete", "cell": args.cell})


def _feature_history(args: argparse.Namespace) -> tuple[dict[str, Any], int]:
    return _feature_command(args, {"op": args.history})


def _sketch_feature(args: argparse.Namespace, ref: str) -> tuple[str, dict[str, Any]]:
    url = _editor_url(args)
    state = _call(url, "/api/features")
    for feature in state.get("features", []):
        gui = feature.get("gui")
        if ref in (feature["cell"], feature["slug"]) and gui and gui["spec"] == "sketch":
            return url, feature
    raise ValueError(f"{ref!r} is not a sketch feature of the open notebook; run `sca sketch ls`")


def _sketch_ls(args: argparse.Namespace) -> tuple[dict[str, Any], int]:
    state = _call(_editor_url(args), "/api/features")
    rows = [
        {"cell": f["cell"], "slug": f["slug"], "plane": (f["gui"]["values"].get("sketch") or {}).get("plane"), "status": f["status"], "errors": f["errors"]}
        for f in state.get("features", [])
        if f.get("gui") and f["gui"]["spec"] == "sketch"
    ]
    return {"sketches": rows}, 0


def _sketch_get(args: argparse.Namespace) -> tuple[dict[str, Any], int]:
    _url, feature = _sketch_feature(args, args.cell)
    return {"slug": feature["slug"], "cell": feature["cell"], "sketch": feature["gui"]["values"]["sketch"]}, 0


def _sketch_write(args: argparse.Namespace, url: str, feature: dict[str, Any], doc: dict[str, Any]) -> tuple[dict[str, Any], int]:
    report = _call(url, "/api/features", {"op": "edit", "cell": feature["cell"], "values": {"sketch": doc}})
    return report, 0 if report.get("ok") else 1


def _sketch_put(args: argparse.Namespace) -> tuple[dict[str, Any], int]:
    url, feature = _sketch_feature(args, args.cell)
    return _sketch_write(args, url, feature, _json_arg("@" + args.file, "--file"))


def _sketch_solve(args: argparse.Namespace) -> tuple[dict[str, Any], int]:
    if args.file:
        url, doc = _editor_url(args), _json_arg("@" + args.file, "--file")
    elif args.cell:
        url, feature = _sketch_feature(args, args.cell)
        doc = feature["gui"]["values"]["sketch"]
    else:
        raise ValueError("give a sketch feature (cell or slug) or --file")
    report = _call(url, "/api/sketch/solve", {"sketch": doc})
    return report, 0 if report.get("ok") else 1


def _sketch_op(args: argparse.Namespace) -> tuple[dict[str, Any], int]:
    url, feature = _sketch_feature(args, args.cell)
    doc = feature["gui"]["values"]["sketch"]
    answer = _call(url, "/api/sketch/op", {"sketch": doc, "op": args.operation, "args": _json_arg(args.args, "--args") or {}})
    if not answer.get("ok") or args.dry_run:
        return answer, 0 if answer.get("ok") else 1
    written, code = _sketch_write(args, url, feature, answer["sketch"])
    return {**{k: answer[k] for k in ("created", "removed", "changed", "created_constraints", "removed_constraints", "changed_constraints", "notes")}, "written": written.get("ok", False), **({"error": written.get("error")} if code else {})}, code


def _execute(args: argparse.Namespace) -> tuple[dict[str, Any], int]:
    try:
        from .server import serve_workspace
    except ModuleNotFoundError as error:
        raise ValueError(
            f"the editor needs the 'editor' extra ({error.name} is missing): "
            'pip install "simplecadapi[editor]"'
        ) from error
    target = args.workspace.expanduser().resolve()
    notebook = None
    if target.is_file():
        notebook, target = target, target.parent
    elif not target.is_dir():
        raise ValueError(f"{args.workspace}: no such file or directory")
    code = serve_workspace(
        target,
        host=args.host,
        port=args.port,
        open_browser=not args.no_browser,
        notebook=notebook,
    )
    return {}, code


def _snapshot(args: argparse.Namespace) -> tuple[dict[str, Any], int]:
    import json

    root = args.workspace.expanduser().resolve()
    if root.is_file():
        root = root.parent
    path = root / ".sca-editor" / "snapshot.json"
    if not path.is_file():
        raise ValueError(f"{root}: no editor snapshot; is `sca edit` running on this workspace?")
    return json.loads(path.read_text(encoding="utf-8")), 0


def _print_snapshot(report: dict[str, Any]) -> None:
    import json

    print(json.dumps(report, indent=2, ensure_ascii=False))


def _viewport(args: argparse.Namespace) -> tuple[dict[str, Any], int]:
    import time

    root = args.workspace.expanduser().resolve()
    if root.is_file():
        root = root.parent
    png = root / ".sca-editor" / "viewport.png"
    if not png.is_file():
        # The record knows the editor's workspace even when this directory is
        # one of its children; the image the person sees lives next to it.
        found = _find_editor(root)
        if found is not None:
            png = found[0] / ".sca-editor" / "viewport.png"
    if not png.is_file():
        raise ValueError(
            f"{root}: no viewport image; is `sca edit` running with the page showing a model?"
        )
    stat = png.stat()
    report: dict[str, Any] = {
        "path": str(png),
        "bytes": stat.st_size,
        "age_seconds": round(time.time() - stat.st_mtime, 1),
    }
    if args.out is not None:
        target = args.out.expanduser().resolve()
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(png.read_bytes())
        report["copied_to"] = str(target)
    return report, 0


# -- sca cell / sca new ---------------------------------------------------------


def _print_json(report: dict[str, Any]) -> None:
    import json

    print(json.dumps(report, indent=2, ensure_ascii=False))


def _opener() -> Any:
    """An opener that bypasses the proxy environment for the local editor.

    The editor is on this machine (its url is 127.0.0.1); a container's
    ``http_proxy`` does not know that and swallows the request, which once
    read as "no editor is running" while one was.
    """
    import urllib.request

    return urllib.request.build_opener(urllib.request.ProxyHandler({}))


def _pid_alive(pid: int) -> bool:
    """Probe a pid without signalling it.

    ``os.kill(pid, 0)`` is a POSIX liveness probe: on Windows ``os.kill``
    maps every signal except the two CTRL events to ``TerminateProcess``,
    so probing the editor's pid that way kills the editor.
    """
    import os

    if os.name == "nt":
        import ctypes

        process_query_limited_information = 0x1000
        still_active = 259
        kernel32 = ctypes.windll.kernel32
        handle = kernel32.OpenProcess(process_query_limited_information, False, pid)
        if not handle:
            return False
        try:
            code = ctypes.c_ulong()
            if not kernel32.GetExitCodeProcess(handle, ctypes.byref(code)):
                return False
            return code.value == still_active
        finally:
            kernel32.CloseHandle(handle)
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        pass  # a live process we cannot signal
    return True


def _pin_options(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--editor", metavar="URL", default=None,
        help="talk to this editor, not the one found from the workspace (default: SCA_EDITOR_URL); needs --instance",
    )
    parser.add_argument(
        "--instance", metavar="ID", default=None,
        help="the instance id of that editor, from its SCA_EDITOR_READY line (default: SCA_EDITOR_INSTANCE)",
    )


def _pinned(args: argparse.Namespace) -> tuple[str, str] | None:
    """``(url, instance)`` the caller named, or None to find the editor from the workspace.

    Both are required: a url alone can be another process after a restart, and that
    is the mistake pinning exists to prevent.
    """
    import os

    url = getattr(args, "editor", None) or os.environ.get("SCA_EDITOR_URL")
    instance = getattr(args, "instance", None) or os.environ.get("SCA_EDITOR_INSTANCE")
    if not url and not instance:
        return None
    if not (url and instance):
        raise ValueError(
            "pin an editor with both its url and its instance id "
            "(--editor and --instance, or SCA_EDITOR_URL and SCA_EDITOR_INSTANCE)"
        )
    return url.rstrip("/"), instance


def _health(opener: Any, url: str) -> dict[str, Any]:
    """The editor's own answer, or ``OSError``/``ValueError`` when it gives none."""
    import json

    with opener.open(f"{url}/api/health", timeout=1.5) as response:
        health = json.loads(response.read())
    if not isinstance(health, dict):
        raise ValueError("the health answer is not a report")
    return health


def _check_editor(opener: Any, url: str, workspace: Path, instance: str | None) -> str | None:
    """Why *url* is not the editor of *workspace* (and *instance*, when known), or None when it is."""
    try:
        health = _health(opener, url)
    except (OSError, ValueError) as error:
        return f"{url} does not answer ({error})"
    served = health.get("workspace")
    if not isinstance(served, str) or Path(served).resolve() != workspace.resolve():
        return f"{url} answers for workspace {served!r}, not {workspace}: another editor holds that port"
    if instance is not None and health.get("instance") != instance:
        return f"{url} is instance {health.get('instance')!r}, not {instance!r}: the editor was restarted or replaced"
    return None


def _find_editor(start: Path, pin: tuple[str, str] | None = None) -> tuple[Path, str, str] | None:
    """The running editor: ``(workspace, base url, instance id)``.

    The editor's own answer is the truth.  With *pin* (url and instance id) that
    editor is used wherever *start* is.  Otherwise each editor writes a record,
    ``.sca-editor/editors/<instance>.json``, and the nearest workspace above
    *start* with a live one wins; ``/api/health`` must answer with that record's
    workspace and instance.  A pid says nothing reliable -- a sandbox with its
    own pid namespace cannot see the editor's process while the editor answers
    -- so it only sharpens the error when the server does not answer.

    Several live editors on one workspace is an error that lists them: choosing
    one silently is how a write lands in the wrong editor.  Records that do not
    answer are an error only when no live editor is found: "an editor was
    running here" must not be dropped in silence.
    """
    import json

    opener = _opener()
    if pin is not None:
        url, instance = pin
        try:
            health = _health(opener, url)
        except (OSError, ValueError) as error:
            raise ValueError(f"the pinned editor {url} does not answer ({error})") from error
        if health.get("instance") != instance:
            raise ValueError(
                f"{url} is instance {health.get('instance')!r}, not the pinned {instance!r}: "
                "the editor was restarted or replaced"
            )
        served = health.get("workspace")
        if not isinstance(served, str):
            raise ValueError(f"the pinned editor {url} did not say which workspace it serves")
        return Path(served).resolve(), url, instance

    here = start.expanduser().resolve()
    problems: list[str] = []
    for directory in (here, *here.parents):
        records = directory / ".sca-editor" / "editors"
        live: list[tuple[str, str]] = []
        for record in sorted(records.glob("*.json")) if records.is_dir() else []:
            try:
                body = json.loads(record.read_text(encoding="utf-8"))
                url, instance = body["url"], body["instance"]
            except (OSError, ValueError, KeyError) as error:
                problems.append(f"{record}: unreadable ({error})")
                continue
            reason = _check_editor(opener, url, directory, instance)
            if reason is None:
                live.append((url, instance))
                continue
            pid = body.get("pid")
            if "does not answer" in reason and isinstance(pid, int) and not _pid_alive(pid):
                reason = f"stale record {record} (pid {pid} is gone); {reason}; delete it"
            else:
                reason = f"record {record}: {reason}"
            problems.append(reason)
        if len(live) == 1:
            return directory, live[0][0], live[0][1]
        if len(live) > 1:
            listed = ", ".join(f"{url} (instance {instance})" for url, instance in live)
            raise ValueError(
                f"{len(live)} editors serve {directory}: {listed}; "
                "name one with --editor URL --instance ID (or SCA_EDITOR_URL and SCA_EDITOR_INSTANCE)"
            )
    if problems:
        raise ValueError("; ".join(problems))
    return None


def _call_timeout() -> float:
    """How long one editor call may take; a heavy downstream rerun is on the
    clock of the write that triggered it. ``SCA_EDITOR_CALL_TIMEOUT`` seconds."""
    import os

    return float(os.environ.get("SCA_EDITOR_CALL_TIMEOUT", "300"))


def _call(url: str, path: str, body: dict | None = None, timeout: float | None = None) -> dict[str, Any]:
    import json
    import os
    import socket
    import urllib.error
    import urllib.request

    data = None if body is None else json.dumps(body).encode("utf-8")
    headers = {"Content-Type": "application/json"}
    if os.environ.get("SCA_AGENT_REQUEST"):  # an agent working on a request left on picked geometry (agent_requests.py)
        headers["X-Sca-Agent-Request"] = os.environ["SCA_AGENT_REQUEST"]
    request = urllib.request.Request(url + path, data=data, headers=headers, method="GET" if body is None else "POST")
    seconds = _call_timeout() if timeout is None else timeout
    try:
        with _opener().open(request, timeout=seconds) as response:
            return json.loads(response.read())
    except urllib.error.HTTPError as error:
        try:
            return json.loads(error.read())
        except ValueError:
            return {"error": f"editor answered {error.code}"}
    except (socket.timeout, TimeoutError) as error:
        raise TimeoutError(f"the editor did not answer {path} within {seconds:g}s") from error


def _open_wait_seconds(wait: float | None) -> float:
    """How long to wait for a switched notebook's kernel; ``--wait`` or
    ``SCA_EDITOR_OPEN_WAIT`` seconds (a marimo boot takes a few)."""
    import os

    return float(os.environ.get("SCA_EDITOR_OPEN_WAIT", "120")) if wait is None else float(wait)


def _wait_open(url: str, relative: str, wait: float | None = None) -> dict[str, Any]:
    """Poll until the editor has *relative* open and its kernel is up.

    The switch itself lands in milliseconds; the kernel boot is the slow part,
    and a write sent into it reads as "no kernel yet".  Waiting here is what
    makes `sca cell open` a safe step before a write instead of a race.
    """
    import time

    seconds = _open_wait_seconds(wait)
    deadline = time.monotonic() + seconds
    while True:
        report = _call(url, "/api/cells")
        if report.get("notebook") == relative and report.get("kernel"):
            return {"ok": True, "open": relative}
        if time.monotonic() >= deadline:
            return {
                "ok": False,
                "error": f"the editor is still opening {relative} after {seconds:g}s "
                "(the switch was asked for; check `sca cell ls`; "
                "SCA_EDITOR_OPEN_WAIT or --wait raises the time)",
            }
        time.sleep(0.25)


def _open_notebook(url: str, relative: str, wait: float | None = None) -> dict[str, Any]:
    """Ask the editor to open *relative* and wait until it is writable."""
    current = _call(url, "/api/cells")
    if current.get("notebook") == relative and current.get("kernel"):
        return {"ok": True, "open": relative, "already": True}
    report = _call(url, "/api/workspace/open", {"path": relative})
    if not report.get("ok"):
        return report
    return _wait_open(url, relative, wait)


def _cell_open(args: argparse.Namespace) -> tuple[dict[str, Any], int]:
    start = (args.workspace or Path.cwd()).expanduser().resolve()
    found = _find_editor(start, _pinned(args))
    if found is None:
        raise ValueError("no editor is running on this workspace (start `sca edit`)")
    workspace, url, _instance = found
    notebook = args.notebook.expanduser().resolve()
    if not notebook.is_relative_to(workspace):
        raise ValueError(f"{args.notebook} is not in the editor's workspace ({workspace})")
    report = _open_notebook(url, notebook.relative_to(workspace).as_posix(), wait=args.wait)
    return report, 0 if report.get("ok") else 1


def _session(
    args: argparse.Namespace, *, write: bool
) -> tuple[str | None, Path | None, str, dict[str, str] | None]:
    """``(editor url or None, notebook path or None, relative notebook name, editor identity or None)``
    for a cell command; the identity (``url`` and ``workspace``) goes into the report so the output says
    which editor answered."""
    start = args.workspace or (args.notebook.parent if args.notebook else Path.cwd())
    pin = _pinned(args)
    try:
        found = _find_editor(start, pin)
    except ValueError as error:
        if write or pin is not None:  # a named editor that cannot be reached is no reason to read a file instead
            raise
        _warn(f"editor not reached: {error}")
        found = None
    notebook = args.notebook.expanduser().resolve() if args.notebook else None
    if found is None:
        if write:
            raise ValueError(
                "no editor is running on this workspace (start `sca edit`), or edit the notebook file "
                "directly: nothing else holds it"
            )
        if notebook is None:
            raise ValueError("no editor is running here; name the notebook with --notebook")
        _warn(f"no editor is running on this workspace; reading the file: {notebook.name}")
        return None, notebook, notebook.name, None
    workspace, url, instance = found
    editor = {"url": url, "workspace": str(workspace), "instance": instance}
    open_path = _call(url, "/api/cells").get("notebook")
    if notebook is None:
        if open_path is None:
            raise ValueError("the editor has no notebook open")
        return url, workspace / open_path, open_path, editor
    relative = notebook.relative_to(workspace).as_posix() if notebook.is_relative_to(workspace) else notebook.name
    if relative == open_path:
        return url, notebook, relative, editor
    if write:
        if getattr(args, "open", False):
            report = _open_notebook(url, relative, wait=getattr(args, "wait", None))
            if report.get("ok"):
                return url, workspace / relative, relative, editor
            raise ValueError(report.get("error") or f"could not open {relative} in the editor")
        raise ValueError(
            f"the editor has {open_path} open, not {relative}: run `sca cell open {relative}` "
            f"(or pass --open to switch and write in one step), or edit {relative} directly "
            "— nothing else holds it"
        )
    _warn(f"the editor has {open_path} open; reading {relative} from the file")
    return None, notebook, relative, None


def _warn(message: str) -> None:
    """Say a fallback out loud: silence once read as "the editor agreed"."""
    import sys

    print(f"warning: {message}", file=sys.stderr)


def _cells_from_file(notebook: Path) -> list[dict[str, Any]]:
    from ..runtime._marimo import parse_notebook

    parsed = parse_notebook(notebook.read_text(encoding="utf-8"))
    cells = []
    for cell in (parsed.cells if parsed is not None else []):
        if getattr(cell, "name", None) == "setup":
            continue
        cells.append({"index": len(cells) + 1, "name": getattr(cell, "name", None), "code": cell.code, "source": "file"})
    return cells


def _slim(report: dict[str, Any], *, code: bool) -> dict[str, Any]:
    if "cells" not in report:
        return report
    keep = ("index", "key", "name", "title", "status", "errors", "output", "console", "upstream", "ref", "readonly")
    return {
        **report,
        "cells": [
            {**{k: c[k] for k in keep if k in c and c[k] not in (None, [], False)}, **({"code": c["code"]} if code else {})}
            for c in report["cells"]
        ],
    }


def _request_editor(args: argparse.Namespace) -> tuple[Path, str, dict[str, str]]:
    start = (getattr(args, "workspace", None) or Path.cwd()).expanduser().resolve()
    found = _find_editor(start, _pinned(args))
    if found is None:
        raise ValueError("no editor is running on this workspace (start `sca edit`)")
    workspace, url, instance = found
    return workspace, url, {"url": url, "workspace": str(workspace), "instance": instance}


def _request_ls(args: argparse.Namespace) -> tuple[dict[str, Any], int]:
    _workspace, url, editor = _request_editor(args)
    return {"editor": editor, **_call(url, "/api/requests")}, 0


def _request_watch(args: argparse.Namespace) -> tuple[dict[str, Any], int]:
    import json

    from .agent_bridge import events

    _workspace, url, _editor = _request_editor(args)
    try:
        while True:
            for event in events(url):
                print(json.dumps(event, ensure_ascii=False), flush=True)
    except KeyboardInterrupt:
        return {}, 0
    except OSError as error:
        raise ValueError(f"the editor's event stream ended: {error}") from error


def _request_next(args: argparse.Namespace) -> tuple[dict[str, Any], int]:
    from .agent_bridge import next_task

    _workspace, url, editor = _request_editor(args)
    task = next_task(url, agent=args.agent, timeout=args.timeout, request_id=args.id)
    if task is None:
        return {"ok": False, "error": f"no request came within {args.timeout:g}s"}, 1
    return {"ok": True, "editor": editor, "only_prompt": args.prompt, **task}, 0


def _print_task(report: dict[str, Any]) -> None:
    if report.pop("only_prompt", False) and report.get("ok"):
        print(report["prompt"])
    else:
        _print_json(report)


def _request_step(args: argparse.Namespace) -> tuple[dict[str, Any], int]:
    _workspace, url, _editor = _request_editor(args)
    report = _call(url, f"/api/requests/{args.id}/step", {"step": args.text, "phase": args.phase})
    return report, 0 if report.get("ok") else 1


def _request_end(args: argparse.Namespace) -> tuple[dict[str, Any], int]:
    _workspace, url, _editor = _request_editor(args)
    report = _call(url, f"/api/requests/{args.id}/{'done' if args.ok else 'fail'}", {"summary": args.summary})
    return report, 0 if report.get("ok") else 1


def _request_cancel(args: argparse.Namespace) -> tuple[dict[str, Any], int]:
    _workspace, url, _editor = _request_editor(args)
    report = _call(url, f"/api/requests/{args.id}/cancel", {})
    return report, 0 if report.get("ok") else 1


def _request_serve(args: argparse.Namespace) -> tuple[dict[str, Any], int]:
    from .agent_bridge import serve

    workspace, url, editor = _request_editor(args)
    try:
        code = serve(url, editor, workspace, cmd=args.cmd, claude=args.claude, agent=args.agent, model=args.model, once=args.once)
    except KeyboardInterrupt:
        return {}, 0
    return {}, code


def _cell_ls(args: argparse.Namespace) -> tuple[dict[str, Any], int]:
    url, notebook, name, editor = _session(args, write=False)
    if url is None:
        assert notebook is not None
        return {"notebook": name, "source": "file", "cells": _cells_from_file(notebook)}, 0
    return {"editor": editor, **_slim(_call(url, "/api/cells"), code=args.code)}, 0


def _cell_get(args: argparse.Namespace) -> tuple[dict[str, Any], int]:
    url, notebook, name, editor = _session(args, write=False)
    if url is None:
        assert notebook is not None
        cells = _cells_from_file(notebook)
        if not args.cell.isdigit() or not 1 <= int(args.cell) <= len(cells):
            raise ValueError("without the editor, name a cell by its number (see `sca cell ls`)")
        return {"notebook": name, "source": "file", **cells[int(args.cell) - 1]}, 0
    report = _call(url, "/api/cells")
    for cell in report.get("cells", []):
        if args.cell in (str(cell["index"]), cell.get("key"), cell["id"]):
            return {"editor": editor, "notebook": report.get("notebook"), **cell}, 0
    raise ValueError(f"no cell {args.cell!r}; run `sca cell ls`")


def _read_code(args: argparse.Namespace) -> str:
    import sys

    if args.file is not None:
        return args.file.read_text(encoding="utf-8")
    if sys.stdin.isatty():
        raise ValueError("give the code with --file, or on stdin")
    return sys.stdin.read()


def _write_op(args: argparse.Namespace, op: str, body: dict[str, Any]) -> tuple[dict[str, Any], int]:
    url, _notebook, _name, editor = _session(args, write=True)
    assert url is not None
    try:
        report = _call(url, f"/api/cells/{op}", body)
    except TimeoutError:
        # The server took the write and reruns on its own; the clock that ran
        # out is this call's, not the editor's.
        return {
            "error": "the edit was applied and the rerun is still going; check "
            "`sca cell ls` (SCA_EDITOR_CALL_TIMEOUT raises the wait)"
        }, 1
    if "error" in report:
        return {"editor": editor, **_slim(report, code=False)}, 1
    touched = set(report.get("touched", []))
    report = {"editor": editor, **_slim(report, code=False)}
    # What the change did: the touched cells with their state, plus any cell
    # that is not healthy after the run — a rerun dependent failing is the
    # feedback the edit was after, hiding it once read as "the edit was fine".
    report["cells"] = [
        c for c in report["cells"] if c.get("index") in touched or c.get("errors") or c.get("blocked")
    ] or report["cells"]
    return report, 0


def _cell_put(args: argparse.Namespace) -> tuple[dict[str, Any], int]:
    return _write_op(args, "edit", {"cell": args.cell, "code": _read_code(args), "run": not args.no_run})


def _cell_insert(args: argparse.Namespace) -> tuple[dict[str, Any], int]:
    return _write_op(args, "insert", {"after": args.after, "name": args.name, "code": _read_code(args), "run": not args.no_run})


def _cell_rm(args: argparse.Namespace) -> tuple[dict[str, Any], int]:
    return _write_op(args, "delete", {"cell": args.cell})


def _cell_run(args: argparse.Namespace) -> tuple[dict[str, Any], int]:
    return _write_op(args, "run", {"cells": args.cells})


def _new_notebook(args: argparse.Namespace) -> tuple[dict[str, Any], int]:
    from .templates import create_notebook

    start = (args.workspace or Path.cwd()).expanduser().resolve()
    found = _find_editor(start, _pinned(args))
    root = found[0] if found is not None else start
    # Only the file is written: the running editor lists it on its own and the
    # person's current notebook stays open.
    path = create_notebook(root, args.name, args.kind)
    return {"ok": True, "path": str(path), "editor_listed": found is not None}, 0


__all__ = ["configure"]
