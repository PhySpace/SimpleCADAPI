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

- The person picks faces, edges, solids or components and opens "Ask AI" (in the context bar or the command bar).
- `POST /api/requests {note, items}` makes a request. `AgentRequests` (`src/simplecadapi/editor/agent_requests.py`) starts
  `claude -p` in the workspace. The prompt holds the note, the picks as `ql` selectors (the code the selection cell holds),
  the notebook's steps and the instruction to name a new step with `# 名称：` / `# 说明：` lines (the feature tree shows them).
- **What the agent may use:** `sca cell`, `sca snapshot`, `sca ops`, Read/Glob/Grep, and the SDK skill. Edit, Write, web
  access and other shell commands are denied. So the running editor stays the one writer of the notebook, and the page
  shows each edit live.
- **Progress:** the agent's stream (`--output-format stream-json`) is turned into stages (理解需求 → 查看零件 → 修改模型 → 检查结果 →
  完成) and steps in plain words. They reach the pages as `request` messages.
- **One undo step:** the agent's cell commands carry its request id (`SCA_AGENT_REQUEST` in its environment, sent as the
  header `X-Sca-Agent-Request` by `sca`). The server notes the cells each one touched. When the request ends, only those
  cells' changes are recorded as one history entry (`FeatureService.record_changes(..., only=...)`). Edits the person made
  meanwhile are not taken back by undoing the agent.
- **Kept across restarts:** requests are stored in `.sca-editor/requests.json` and ids go on from the last one. A request
  cut off by a restart is marked failed.
- **Choosing an agent:** `SCA_AGENT_CMD` replaces the executable (the tests use a stand-in). `SCA_AGENT_MODEL` picks the
  model, otherwise the CLI's default.

## Open

- **Cost:** a request is a full agent run. The user raised this. There is no budget or per-request limit yet.
- **Other agents:** another coding agent would need the same contract: edit only through `sca cell`, and pass the request id.
- **No cancel button:** a request ends by itself, after 10 minutes at most.
