import { describe, expect, it } from "vitest";

import { clampToView } from "@/lib/useFloatingDrag";

const view = { width: 1440, height: 900 };
// the inspector as the layout puts it: against the right edge, below the top bar
const inspector = { left: 1130, top: 156, width: 300, height: 400 };

describe("clampToView", () => {
  it("leaves an offset that keeps the card on screen as it is", () => {
    expect(clampToView({ x: -400, y: 200 }, inspector, view)).toEqual({ x: -400, y: 200 });
  });

  it("stops a card at the right edge from being pushed out to the right", () => {
    // the right-hand limit is relative to the card: it may go only until 48 px of it are left on screen
    expect(clampToView({ x: 600, y: 0 }, inspector, view).x).toBe(1440 - 48 - 1130);
  });

  it("stops a card going out to the left, above the window, or below it", () => {
    const kept = clampToView({ x: -5000, y: -5000 }, inspector, view);
    expect(kept).toEqual({ x: 48 - 1130 - 300, y: -156 });
    expect(clampToView({ x: 0, y: 5000 }, inspector, view).y).toBe(900 - 48 - 156);
  });
});
