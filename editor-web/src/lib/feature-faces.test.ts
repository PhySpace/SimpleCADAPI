import { describe, expect, it } from "vitest";

import { parseStepFaces, stepHighlight } from "@/lib/feature-faces";

const face = { nodeId: "node/part", entityId: "entity/part/face/face_6" };

describe("parseStepFaces", () => {
  it("reads the server's faces and nodes", () => {
    expect(parseStepFaces({ faces: [{ node_id: "node/part", entity_id: "entity/part/face/face_6" }], nodes: ["node/part"] })).toEqual({
      faces: [face],
      nodes: ["node/part"],
    });
  });

  it("counts a malformed answer as nothing found", () => {
    expect(parseStepFaces(null)).toEqual({ faces: [], nodes: [] });
    expect(parseStepFaces({ error: "cell: …" })).toEqual({ faces: [], nodes: [] });
    expect(parseStepFaces({ faces: [{ node_id: 3 }, "x"], nodes: [1] })).toEqual({ faces: [], nodes: [] });
  });
});

describe("stepHighlight", () => {
  it("lights up the step's own faces", () => {
    expect(stepHighlight({ faces: [face], nodes: ["node/part"] }, true)).toEqual({ faces: [face], wholeNodes: [], whole: false });
  });

  it("lights up the whole part for a step that made it without new faces (a move, a scale)", () => {
    expect(stepHighlight({ faces: [], nodes: ["node/part"] }, true)).toEqual({ faces: [], wholeNodes: ["node/part"], whole: true });
  });

  it("lights up nothing for a step whose faces are all gone", () => {
    expect(stepHighlight({ faces: [], nodes: ["node/part"] }, false)).toEqual({ faces: [], wholeNodes: [], whole: false });
  });
});
