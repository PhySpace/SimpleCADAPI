import { describe, expect, it } from "vitest";

import { rowClick } from "@/lib/tree-click";

describe("rowClick", () => {
  it("clears the selection when the only picked row is clicked again", () => {
    expect(rowClick("sketch", ["sketch"], false)).toEqual({ kind: "clear" });
  });

  it("picks a row that is not picked", () => {
    expect(rowClick("sketch", [], false)).toEqual({ kind: "pick", additive: false });
    expect(rowClick("sketch", ["path"], false)).toEqual({ kind: "pick", additive: false });
  });

  it("picks the clicked row alone when several are picked", () => {
    expect(rowClick("sketch", ["sketch", "path"], false)).toEqual({ kind: "pick", additive: false });
  });

  it("leaves Ctrl/Cmd+click to the additive pick", () => {
    expect(rowClick("sketch", ["sketch"], true)).toEqual({ kind: "pick", additive: true });
  });
});
