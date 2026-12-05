import { useSyncExternalStore } from "react";

import { t } from "@/i18n";

/** Whether the editor's background service (the server `sca edit` runs) can be reached, for a banner that says so in a person's
 * words instead of "Internal Server Error" or "Failed to fetch" wherever a request happened to fail.
 *
 * Two signs, both unambiguous: a request to `/api/…` that cannot connect (fetch rejects; the dev server's proxy answers 502,
 * 503 or 504 with no body), and the live socket closing until it opens again.  A request that fails that way is answered
 * here with `{ok: false, error}` in the person's words, so every caller that shows the server's error shows that.  The banner
 * waits a moment before it appears: a server restart the socket rides out unnoticed must not flash it. */

export const BACKEND_DOWN_ERROR =
  "The editor's background service is not answering, so this change was not saved. Start it again (sca edit), then this page reconnects by itself.";

const SHOW_AFTER_MS = 1500;
const UNREACHABLE = new Set([502, 503, 504]);

let down = false;
let shown = false;
let timer: ReturnType<typeof setTimeout> | null = null;
const listeners = new Set<() => void>();

function notify(): void {
  for (const listener of listeners) listener();
}

/** Record what the last sign said; the banner shows once the service has been unreachable for a moment. */
export function reportLink(reachable: boolean): void {
  if (reachable) {
    down = false;
    if (timer) clearTimeout(timer);
    timer = null;
    if (shown) {
      shown = false;
      notify();
    }
    return;
  }
  if (down) return;
  down = true;
  timer = setTimeout(() => {
    timer = null;
    if (down && !shown) {
      shown = true;
      notify();
    }
  }, SHOW_AFTER_MS);
}

/** Whether a request to this URL goes to the background service. */
export function isApiUrl(url: string): boolean {
  try {
    return new URL(url, globalThis.location?.href ?? "http://localhost/").pathname.startsWith("/api/");
  } catch {
    return false;
  }
}

/** The answer given in place of a request that could not reach the service. */
export function unreachableResponse(): Response {
  return new Response(JSON.stringify({ ok: false, error: t(BACKEND_DOWN_ERROR) }), {
    status: 503,
    statusText: "Service Unavailable",
    headers: { "Content-Type": "application/json" },
  });
}

/** Route every `/api/…` request through the watch (once, at start-up). */
export function installBackendWatch(): void {
  const original = window.fetch.bind(window);
  window.fetch = async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = typeof input === "string" ? input : input instanceof URL ? input.href : input.url;
    if (!isApiUrl(url)) return original(input, init);
    try {
      const response = await original(input, init);
      const unreachable = UNREACHABLE.has(response.status) && !(response.headers.get("Content-Type") ?? "").includes("json");
      reportLink(!unreachable);
      return unreachable ? unreachableResponse() : response;
    } catch (error) {
      if (init?.signal?.aborted || (error instanceof DOMException && error.name === "AbortError")) throw error; // cancelled, not lost
      reportLink(false);
      return unreachableResponse();
    }
  };
}

/** Whether the banner is up now. */
export const isBackendDown = (): boolean => shown;

export function useBackendDown(): boolean {
  return useSyncExternalStore(
    (listener) => {
      listeners.add(listener);
      return () => listeners.delete(listener);
    },
    () => shown,
  );
}
