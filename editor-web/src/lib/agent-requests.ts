/** Requests left on picked geometry for whatever agent is connected to the editor (server: editor/agent_requests.py).
 * The editor only queues them; an agent subscribes (`sca request serve`, or `sca request next` from any harness) and takes
 * one: `waiting` → `working` → `done` / `failed`. */

import { t } from "@/i18n";
import type { Words } from "@/lib/words";

export { say, type Words } from "@/lib/words";

export type AgentRequestState = "waiting" | "working" | "done" | "failed";
export type AgentRequest = {
  id: number;
  note: string;
  /** What was picked, in English words ("1 face"); `counts` says it in the person's language. */
  targets: string;
  counts?: Record<string, number>;
  state: AgentRequestState;
  /** The agent's one sentence when done, or why it failed (in English when the editor gave the reason: see `reason`). */
  summary: string | null;
  reason?: Words;
  created: number;
  /** When an agent took it (seconds since the epoch). */
  claimed?: number;
  notebook: string;
  /** The name the agent that took it gave (e.g. "claude-code"), once one did. */
  agent?: string | null;
  /** How far it has come: an index of `phases` (the stages the server names), and what the agent did so far. */
  phase?: number;
  phases?: string[];
  steps?: (string | Words)[];
};


/** Whether a key press in the request box sends it: Enter without Shift, and never while an input method is composing (the
 * Enter that picks a pinyin candidate is not a send). */
export function isSendKey(event: { key: string; shiftKey: boolean; isComposing?: boolean; keyCode?: number }): boolean {
  if (event.isComposing || event.keyCode === 229) return false;
  return event.key === "Enter" && !event.shiftKey;
}

/** "0:42" for a number of seconds. */
export function clock(seconds: number): string {
  const s = Math.max(0, Math.floor(seconds));
  return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;
}

/** How many of a kind, in the person's language (English: "1 face", "2 edges"; Chinese: "2 条边线"). */
const KIND_WORDS: Record<string, [one: string, many: string]> = {
  face: ["{{n}} face", "{{n}} faces"],
  edge: ["{{n}} edge", "{{n}} edges"],
  vertex: ["{{n}} vertex", "{{n}} vertices"],
  solid: ["{{n}} solid", "{{n}} solids"],
  component: ["{{n}} component", "{{n}} components"],
};

/** What is picked, in a person's words ("1 个面、2 条边线"); empty when nothing is. */
export function describeTargets(items: readonly { kind: string }[]): string {
  const counts = new Map<string, number>();
  for (const item of items) counts.set(item.kind, (counts.get(item.kind) ?? 0) + 1);
  return describeCounts(Object.fromEntries(counts));
}

/** The same from counts per kind (what the server keeps for a request). */
export function describeCounts(counts: Record<string, number>): string {
  return Object.entries(counts)
    .map(([kind, n]) => {
      const forms = KIND_WORDS[kind];
      return forms ? t(n === 1 ? forms[0] : forms[1], { n }) : `${n} ${kind}`;
    })
    .join(t(", "));
}

/** The list with one request put in: replaced where it is (same id), else added; oldest first. */
export function mergeRequest(list: readonly AgentRequest[], next: AgentRequest): AgentRequest[] {
  const at = list.findIndex((item) => item.id === next.id);
  if (at === -1) return [...list, next].sort((a, b) => a.id - b.id);
  const copy = list.slice();
  copy[at] = next;
  return copy;
}

/** Whether a value the server pushed is a request (the socket carries data from another process: check it). */
export function isAgentRequest(value: unknown): value is AgentRequest {
  const item = value as Partial<AgentRequest> | null;
  return !!item && typeof item.id === "number" && typeof item.note === "string" && (item.state === "waiting" || item.state === "working" || item.state === "done" || item.state === "failed");
}

/** Whether a request is not finished yet: waiting for an agent, or being worked on. */
export function isOpen(item: Pick<AgentRequest, "state">): boolean {
  return item.state === "waiting" || item.state === "working";
}

/** The requests so far, and how many agents listen for new ones (null: the server did not say). */
export async function fetchRequests(): Promise<{ requests: AgentRequest[]; agents: number | null }> {
  const response = await fetch("/api/requests");
  if (!response.ok) return { requests: [], agents: null };
  const body = (await response.json()) as { requests?: unknown[]; agents?: unknown };
  return { requests: (body.requests ?? []).filter(isAgentRequest), agents: typeof body.agents === "number" ? body.agents : null };
}

/** Take back a request no agent has taken yet. */
export async function cancelRequest(id: number): Promise<AgentRequest> {
  const response = await fetch(`/api/requests/${id}/cancel`, { method: "POST", headers: { "content-type": "application/json" }, body: "{}" });
  const body = (await response.json()) as { ok?: boolean; error?: string; said?: Words; request?: unknown };
  if (!response.ok || !body.ok || !isAgentRequest(body.request)) throw new Error(body.said ? body.said.text : body.error || `HTTP ${response.status}`);
  return body.request;
}

export async function submitRequest(note: string, items: Record<string, unknown>[]): Promise<AgentRequest> {
  const response = await fetch("/api/requests", { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify({ note, items }) });
  const body = (await response.json()) as { ok?: boolean; error?: string; request?: unknown };
  if (!response.ok || !body.ok || !isAgentRequest(body.request)) throw new Error(body.error || `HTTP ${response.status}`);
  return body.request;
}

/** An agent installed on this computer that the page can connect with one click (server: editor/local_agents.py). */
export type LocalAgentOption = { id: string; label: string; auto_approve: boolean };
/** The agents found on this computer, the one the editor runs (null: none), and why the last one stopped by itself. */
export type LocalAgentStatus = { available: LocalAgentOption[]; running: string | null; error: string | null };

export function isLocalAgentStatus(value: unknown): value is LocalAgentStatus {
  if (!value || typeof value !== "object") return false;
  const status = value as Record<string, unknown>;
  return Array.isArray(status.available) && (status.running === null || typeof status.running === "string");
}

/** Start (`connect`, with the agent's id) or stop (`disconnect`) the agent of this computer that answers requests. */
export async function commandLocalAgent(action: "connect" | "disconnect", id?: string): Promise<LocalAgentStatus> {
  const response = await fetch("/api/agents/local", { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify({ action, id }) });
  const body = (await response.json()) as { ok?: boolean; error?: string } & Partial<LocalAgentStatus>;
  if (!response.ok || !body.ok || !isLocalAgentStatus(body)) throw new Error(body.error || `HTTP ${response.status}`);
  return { available: body.available, running: body.running, error: body.error ?? null };
}
