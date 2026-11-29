/** Whether the picked items reached the server (and so the coding agent), shown next to the selection: the person must
 * never believe the AI sees a face that never left the browser. */
export type SyncState = "idle" | "syncing" | "synced" | "failed";

/** How long a pick may wait for its details, or a sent selection for the server's echo, before it counts as lost. */
export const SYNC_TIMEOUT_MS = 8000;

/** The identity of a selection, the same on both sides: the entity ids (or node ids) in order. */
export function selectionKey(items: readonly { entity_id?: unknown; node_id?: unknown }[]): string {
  return items.map((item) => String(item.entity_id ?? item.node_id ?? "")).join("|");
}

/** The state once the server echoes a selection: synced when it is the one last sent, unchanged otherwise. */
export function afterEcho(state: SyncState, sent: string | null, echoed: string): SyncState {
  return state === "syncing" && sent === echoed ? "synced" : state;
}
