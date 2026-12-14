import { describe, expect, it } from "vitest";

import { codeStepKind, stepName } from "@/lib/step-names";

describe("codeStepKind", () => {
  it("reads what a step does from the name in its code", () => {
    expect(codeStepKind("corner_hole", "subtract")).toEqual({ label: "Hole", icon: "hole" });
    expect(codeStepKind("corner-hole-2", "subtract").label).toBe("Hole");
    expect(codeStepKind("boss", "add")).toEqual({ label: "Boss", icon: "boss_sketch" });
    expect(codeStepKind("edge_fillets", "modifier").label).toBe("Fillet");
  });

  it("falls back to the step's role, then to a plain word, never to the code name", () => {
    expect(codeStepKind("thing", "subtract").label).toBe("Cut");
    expect(codeStepKind("plate", "build").label).toBe("Base shape");
    expect(codeStepKind("xyz", "add").label).toBe("Added material");
    expect(codeStepKind("xyz", "unknown")).toEqual({ label: "Code step", icon: null });
  });

  it("does not take a word that only contains another (\"background\" is not \"round\")", () => {
    expect(codeStepKind("background", "add").label).toBe("Added material");
  });
});

describe("stepName", () => {
  const steps = [
    { cell: "a", slug: "boss", role: "add" },
    { cell: "b", slug: "corner_hole", role: "subtract" },
    { cell: "c", slug: "corner_hole_2", role: "subtract", title: "对角孔" },
    { cell: "d", slug: "center_hole", role: "subtract" },
  ];

  it("keeps a written name and numbers the steps that share a guessed one", () => {
    expect(steps.map((step) => stepName(step, steps, null))).toEqual(["Boss", "Hole 1", "对角孔", "Hole 2"]);
  });
});
