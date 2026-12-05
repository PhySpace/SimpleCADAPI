import { afterEach, describe, expect, it, vi } from "vitest";

import { isApiUrl, isBackendDown, reportLink, unreachableResponse } from "@/lib/backend-link";

describe("the link to the background service", () => {
  afterEach(() => {
    reportLink(true);
    vi.useRealTimers();
  });

  it("shows the banner only once the service has been unreachable for a moment", () => {
    vi.useFakeTimers();
    reportLink(false);
    expect(isBackendDown()).toBe(false); // a restart the socket rides out must not flash it
    vi.advanceTimersByTime(1600);
    expect(isBackendDown()).toBe(true);
    reportLink(true);
    expect(isBackendDown()).toBe(false);
  });

  it("does not show it when the service answers again in time", () => {
    vi.useFakeTimers();
    reportLink(false);
    vi.advanceTimersByTime(500);
    reportLink(true);
    vi.advanceTimersByTime(2000);
    expect(isBackendDown()).toBe(false);
  });

  it("watches requests to the service only, and answers a lost one with the error in words", async () => {
    expect(isApiUrl("/api/features")).toBe(true);
    expect(isApiUrl("http://localhost:5180/api/sketch/solve")).toBe(true);
    expect(isApiUrl("/assets/index.js")).toBe(false);
    const response = unreachableResponse();
    expect(response.status).toBe(503);
    const body = (await response.json()) as { ok: boolean; error: string };
    expect(body.ok).toBe(false);
    expect(body.error.length).toBeGreaterThan(10);
  });
});
