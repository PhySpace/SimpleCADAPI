import { afterEach, describe, expect, it } from "vitest";

import i18n from "@/i18n";
import { plainGuiError } from "@/lib/plain-label";
import { Refusal, refusal, refusedMessage, saidIn } from "@/lib/words";

afterEach(async () => {
  await i18n.changeLanguage("en");
});

describe("what the server says", () => {
  it("translates `said` and fills its slots", async () => {
    await i18n.changeLanguage("zh-CN");
    const body = {
      ok: false,
      error: "a.py is the only part of this project: create another before deleting it",
      said: { text: "{{file}} is the only part of this project: create another before deleting it", vars: { file: "a.py" } },
    };
    expect(saidIn(body, "error")).toBe("a.py 是这个项目里唯一的零件，先新建一个才能删除它");
  });

  it("shows a sentence the table does not know in English, its slots filled", async () => {
    await i18n.changeLanguage("zh-CN");
    expect(saidIn({ said: { text: "no table has {{this}}", vars: { this: "x" } } }, "error")).toBe("no table has x");
  });

  it("falls back to the plain field, then to the HTTP status", () => {
    expect(saidIn({ error: "boom" }, "error")).toBe("boom");
    expect(saidIn({ error: "" }, "error")).toBeNull();
    expect(refusedMessage(null, { status: 502, statusText: "Bad Gateway" })).toBe("502 Bad Gateway");
  });

  it("keeps the English of a refusal for code that recognises it", async () => {
    await i18n.changeLanguage("zh-CN");
    const error = refusal({ ok: false, error: "nothing to undo", said: { text: "nothing to undo", vars: {} } }, { status: 400, statusText: "" });
    expect(error).toBeInstanceOf(Refusal);
    expect(error.plain).toBe("nothing to undo");
    expect(error.message).toBe("没有可以撤销的");
    // the curated sentence wins over the plain translation
    expect(plainGuiError(error)).toBe(i18n.t("Nothing left to undo."));
    const other = refusal({ ok: false, error: "no feature 'x'", said: { text: "no feature {{step}}", vars: { step: "'x'" } } }, { status: 400, statusText: "" });
    expect(plainGuiError(other)).toBe("没有「'x'」这一步");
  });
});
