# Ask AI: a request on picked geometry, done by a coding agent

Status: built on branch `feat/editor-manual-mode-ux` (2026-11-29), manual mode only.

## The need

A person modelling in the editor's manual mode often knows what they want ("a boss around this hole, 20 mm across") but not
the operations that make it. They asked to write that sentence right on the picked geometry.

## What was tried

Three clickable prototypes (2026-11-28):

1. **Stored comments.** The note is kept on the geometry; an agent reads them later. Rejected by the user: "还不如不加留言功能".
   A person wants the change, not a note waiting for someone.
2. **Comment thread with replies.** Too heavy for one sentence.
3. **Request run at once.** Chosen: the note starts an agent right away and the page shows the result.

## How it works

Changed on 2026-12-02 (branch `feat/editor-8-agent-in-step`): the editor no longer starts `claude -p` itself. It publishes
the requests, and any agent on any harness takes them. Not every CAD engineer has Claude Code, and the editor should not be
tied to one agent.

- The person picks faces, edges, solids or components and opens "Ask AI" (in the context bar or the command bar).
- `POST /api/requests {note, items}` queues a request (`waiting`). `AgentRequests` (`src/simplecadapi/editor/agent_requests.py`)
  tells every subscriber of `GET /api/requests/events` (server-sent events: `hello` with the open requests, then each
  `request` change; a comment line every 15 s).
- **Taking one:** `POST /api/requests/claim {id?, agent?}` (or `sca request next`) turns the oldest waiting request
  `working` and answers with the task: the note, the picks as `ql` selectors (the code the selection cell holds), the
  notebook's cells and a ready prompt (with the instruction to name a new step with `# 名称：` / `# 说明：` lines). One
  request is worked on at a time; a request about a part that is no longer open fails at the claim.
- **Progress:** the agent may say what it does (`POST /api/requests/{id}/step {step, phase?}`, `sca request step`). Its cell
  writes move the bar to "修改模型" by themselves. The stages: 理解需求 → 查看零件 → 修改模型 → 检查结果 → 完成.
- **The end:** `POST /api/requests/{id}/done|fail {summary}` (`sca request done|fail`). An agent that says nothing for 10
  minutes (no step, no cell command) loses the request (`failed`).
- **One undo step:** cell commands that carry the request id (header `X-Sca-Agent-Request`, which `sca` sends from
  `SCA_AGENT_REQUEST`), and without one every outside cell command while a request is worked on, are noted as that
  request's. When it ends, only those cells' changes are recorded as one history entry
  (`FeatureService.record_changes(..., only=...)`). Edits the person made on the page meanwhile are not taken back.
- **The page** says how many agents listen (`agents` in `hello`, the `agents` message, `GET /api/requests`). With none, the
  panel says so and how to connect one; a waiting request can be taken back (`POST /api/requests/{id}/cancel`).
- **Kept across restarts:** requests are stored in `.sca-editor/requests.json` and ids go on from the last one. A waiting
  request still waits; a working one cut off by a restart is marked failed.
- **The Claude Code bridge** (`src/simplecadapi/editor/agent_bridge.py`, `sca request serve`) is one subscriber among
  others: for each request it runs `claude -p` with only the editor's commands allowed (`sca cell`, `sca snapshot`,
  `sca ops`, `sca request`, Read/Glob/Grep, the SDK skill), turns its stream into steps, and ends the request with its last
  sentence unless the agent ended it itself. `--cmd` runs any other command instead, with the prompt on stdin.
  `SCA_AGENT_CMD` and `SCA_AGENT_MODEL` still choose the command and Claude's model.

- **One-click connect** (2026-12-10): the panel lists the agents installed on this computer (Claude Code, opencode, agy;
  `src/simplecadapi/editor/local_agents.py`) and starts `sca request serve` for the one picked, as a child of the editor,
  so a person never opens a terminal. The page names an agent by id, never a command; `POST /api/agents/local` answers
  only a local caller with a local Origin. The choice is kept in `.sca-editor/agent.json` and connected again at start.
  Agents other than Claude Code run with their own auto-approve flag (the page says "acts on its own"); a command may
  take the prompt as an argument with `{prompt}` (agy) instead of stdin.
- **The list** shows the requests still open and the newest finished one; older ones fold under "更早的留言".

## Open

- **Cost:** a request is a full agent run. The user raised this. There is no budget or per-request limit yet.
- **No cancel for a request being worked on:** only a waiting one can be taken back.
- **Several agents at once:** they can all listen, but only one works at a time (the notebook has one writer).
