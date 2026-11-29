import { describe, expect, it } from "vitest";

import { clock, describeTargets, isSendKey, isAgentRequest, mergeRequest, type AgentRequest } from "@/lib/agent-requests";

const request = (id: number, state: AgentRequest["state"] = "working"): AgentRequest => ({
  id, note: "加一个凸台", targets: "1 个面", state, summary: null, created: 0, notebook: "plate.py",
});

describe("mergeRequest", () => {
  it("adds a new request in id order", () => {
    expect(mergeRequest([request(2)], request(1)).map((r) => r.id)).toEqual([1, 2]);
  });

  it("replaces a request it already has (its state moved on)", () => {
    const list = mergeRequest([request(1)], { ...request(1, "done"), summary: "加了凸台" });
    expect(list).toHaveLength(1);
    expect(list[0].state).toBe("done");
    expect(list[0].summary).toBe("加了凸台");
  });
});

describe("isAgentRequest", () => {
  it("accepts what the server sends and refuses anything else", () => {
    expect(isAgentRequest(request(1))).toBe(true);
    expect(isAgentRequest({ id: 1, note: "x", state: "odd" })).toBe(false);
    expect(isAgentRequest(null)).toBe(false);
  });
});

describe("describeTargets", () => {
  it("counts what is picked in a person's words", () => {
    expect(describeTargets([{ kind: "face" }])).toBe("1 个面");
    expect(describeTargets([{ kind: "face" }, { kind: "edge" }, { kind: "edge" }])).toBe("1 个面、2 条边");
    expect(describeTargets([])).toBe("");
  });
});

describe("clock", () => {
  it("shows minutes and seconds", () => {
    expect(clock(0)).toBe("0:00");
    expect(clock(42.7)).toBe("0:42");
    expect(clock(125)).toBe("2:05");
  });
});

describe("isSendKey", () => {
  it("sends on Enter, not on Shift+Enter", () => {
    expect(isSendKey({ key: "Enter", shiftKey: false })).toBe(true);
    expect(isSendKey({ key: "Enter", shiftKey: true })).toBe(false);
    expect(isSendKey({ key: "a", shiftKey: false })).toBe(false);
  });

  it("does not send the Enter that confirms an input method candidate (pinyin)", () => {
    expect(isSendKey({ key: "Enter", shiftKey: false, isComposing: true })).toBe(false);
    expect(isSendKey({ key: "Process", shiftKey: false, keyCode: 229 })).toBe(false);
    expect(isSendKey({ key: "Enter", shiftKey: false, keyCode: 229 })).toBe(false);
  });
});
