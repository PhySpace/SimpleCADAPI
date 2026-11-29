import { describe, expect, it } from "vitest";

import { parseFaces } from "@/lib/feature-faces";

describe("parseFaces", () => {
  it("reads the server's faces", () => {
    expect(parseFaces({ faces: [{ node_id: "node/part", entity_id: "entity/part/face/face_6" }] })).toEqual([
      { nodeId: "node/part", entityId: "entity/part/face/face_6" },
    ]);
  });

  it("counts a malformed answer as no faces", () => {
    expect(parseFaces(null)).toEqual([]);
    expect(parseFaces({ error: "slug: a feature's name" })).toEqual([]);
    expect(parseFaces({ faces: [{ node_id: 3 }, "x"] })).toEqual([]);
  });
});
