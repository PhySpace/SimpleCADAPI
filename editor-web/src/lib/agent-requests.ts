/** Requests left for the coding agent on picked geometry (server: editor/agent_requests.py). */

import { t } from "@/i18n";

export type AgentRequestState = "working" | "done" | "failed";
/** Something the server says to a person: English text with {{name}} slots, translated and filled on the page. */
export type Words = { text: string; vars?: Record<string, string> };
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
  notebook: string;
  /** How far it has come: an index of `phases` (the stages the server names), and what the agent did so far. */
  phase?: number;
  phases?: string[];
  steps?: (string | Words)[];
};

/** A server's words in the person's language (plain strings come from older editors and are shown through `t` too). */
export function say(t: (key: string, vars?: Record<string, string | number>) => string, words: string | Words): string {
  return typeof words === "string" ? t(words) : t(words.text, words.vars);
}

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
  return !!item && typeof item.id === "number" && typeof item.note === "string" && (item.state === "working" || item.state === "done" || item.state === "failed");
}

export async function fetchRequests(): Promise<AgentRequest[]> {
  const response = await fetch("/api/requests");
  if (!response.ok) return [];
  const body = (await response.json()) as { requests?: unknown[] };
  return (body.requests ?? []).filter(isAgentRequest);
}

export async function submitRequest(note: string, items: Record<string, unknown>[]): Promise<AgentRequest> {
  const response = await fetch("/api/requests", { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify({ note, items }) });
  const body = (await response.json()) as { ok?: boolean; error?: string; request?: unknown };
  if (!response.ok || !body.ok || !isAgentRequest(body.request)) throw new Error(body.error || `HTTP ${response.status}`);
  return body.request;
}
