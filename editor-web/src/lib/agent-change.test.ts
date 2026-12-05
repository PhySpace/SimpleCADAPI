import { afterEach, describe, expect, it } from "vitest";

import i18n from "@/i18n";
import { changedSteps, describeAgentChange, parseAgentChange, stepToShow } from "@/lib/agent-change";

const t = (key: string, vars?: Record<string, string | number>) => i18n.t(key, vars) as string;
const steps = [
  { cell: "a", index: 1, title: "毛坯" },
  { cell: "b", index: 2, title: "通孔" },
];

afterEach(async () => {
  await i18n.changeLanguage("en");
});

describe("what an agent just changed", () => {
  it("reads the message and drops an empty one", () => {
    expect(parseAgentChange({ cells: ["p", "a"], numbers: [{ name: "r", label: "", unit: "mm", from: 2, to: 5 }, { bogus: 1 }] })).toEqual({
      cells: ["p", "a"],
      numbers: [{ name: "r", label: "", unit: "mm", from: 2, to: 5 }],
    });
    expect(parseAgentChange({ cells: [], numbers: [] })).toBeNull();
  });

  it("names the steps in the tree's order and the numbers, in Chinese", async () => {
    await i18n.changeLanguage("zh-CN");
    const change = { cells: ["params", "b", "a"], numbers: [{ name: "corner_r", label: "", unit: "mm", from: 2, to: 5.0 }] };
    expect(changedSteps(change, steps).map((step) => step.cell)).toEqual(["a", "b"]);
    expect(describeAgentChange(change, steps, t)).toBe("AI 刚刚改了：第 1 步「毛坯」、第 2 步「通孔」（corner_r 2 → 5 mm）");
    expect(describeAgentChange({ cells: ["b"], numbers: [] }, steps, t)).toBe("AI 刚刚改了：第 2 步「通孔」");
    expect(describeAgentChange({ cells: ["params"], numbers: [] }, steps, t)).toBeNull();
  });

  it("shows the last changed step on the model", () => {
    expect(stepToShow({ cells: ["a", "b"], numbers: [] }, steps)).toBe("b");
    expect(stepToShow({ cells: ["params"], numbers: [] }, steps)).toBeNull();
  });
});
