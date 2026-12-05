import { beforeAll, describe, expect, it } from "vitest";

import i18n from "@/i18n";
import { plainParamLabel, sdkErrorParts } from "@/lib/plain-label";

describe("plainParamLabel", () => {
  beforeAll(async () => {
    await i18n.changeLanguage("zh-CN");
  });

  it("uses the table for a whole label", () => {
    expect(plainParamLabel("Width (x)")).toBe("宽度（x）");
  });

  it("translates a point coordinate's label as its slot label and axis", () => {
    expect(plainParamLabel("Bottom face centre x")).toBe(`${i18n.t("Bottom face centre")} x`);
    expect(plainParamLabel("Bottom face centre x")).not.toContain("Bottom");
  });

  it("names a sketch dimension by what it measures, numbered when it repeats", () => {
    expect(plainParamLabel("Width")).toBe("宽度");
    expect(plainParamLabel("Height 2")).toBe("高度 2");
    expect(plainParamLabel("Horizontal distance")).toBe("水平距离");
  });

  it("keeps a label it cannot translate", () => {
    expect(plainParamLabel("frobnicate z")).toBe("frobnicate z");
  });
});

describe("sdkErrorParts", () => {
  const full = [
    "SimpleCADError: Operation: shell_rsolid",
    "What happened: Failed to apply the shell operation.",
    "Possible causes:",
    "- The thickness is not a positive finite scalar.",
    "- No valid faces were selected for removal.",
    "How to fix:",
    "- Use a positive shell thickness.",
    "Technical details: ValueError: Shell failed",
  ].join("\n");

  it("reads what happened, the causes and the fixes from the fullest text, not a cut-short one", () => {
    const parts = sdkErrorParts(["SimpleCADError: Operation: shell_rsolid\nWhat happened: F", full]);
    expect(parts.what).toBe("Failed to apply the shell operation.");
    expect(parts.causes).toEqual(["The thickness is not a positive finite scalar.", "No valid faces were selected for removal."]);
    expect(parts.fixes).toEqual(["Use a positive shell thickness."]);
  });

  it("gives nothing it cannot find", () => {
    expect(sdkErrorParts(["boom"])).toMatchObject({ what: null, causes: [], fixes: [], full: "boom" });
  });
});
