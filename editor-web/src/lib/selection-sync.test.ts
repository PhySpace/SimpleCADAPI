import { describe, expect, it } from "vitest";

import { afterEcho, selectionKey } from "@/lib/selection-sync";

describe("selection sync", () => {
  it("keys a selection by its entity ids, falling back to the node", () => {
    expect(selectionKey([{ entity_id: "f1", node_id: "n" }, { entity_id: null, node_id: "n2" }])).toBe("f1|n2");
    expect(selectionKey([])).toBe("");
  });

  it("is synced only when the server echoes what was sent", () => {
    expect(afterEcho("syncing", "f1", "f1")).toBe("synced");
    expect(afterEcho("syncing", "f1|f2", "f1")).toBe("syncing");
    expect(afterEcho("failed", "f1", "f1")).toBe("failed");
  });
});
