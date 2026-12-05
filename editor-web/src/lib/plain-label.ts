import { t } from "@/i18n";
import { Refusal } from "@/lib/words";

/** A parameter's label in the person's language: the label itself when the table has it, else a point coordinate's label
 * ("Bottom face centre x": the slot's label, then its axis) as the translated slot label and the axis. */
export function plainParamLabel(label: string): string {
  const whole = t(label);
  if (whole !== label) return whole;
  const axis = /^(.*\S) ([xyz])$/.exec(label);
  if (axis) {
    const base = t(axis[1]);
    if (base !== axis[1]) return `${base} ${axis[2]}`;
  }
  // a repeated name, numbered by the code that wrote it ("Width 2": the second width of a sketch)
  const numbered = /^(.*\S) (\d+)$/.exec(label);
  if (numbered) {
    const base = t(numbered[1]);
    if (base !== numbered[1]) return `${base} ${numbered[2]}`;
  }
  return label;
}

/** A feature command's error in the person's words where it is a known one (undo or redo refused because the code changed
 * since, or nothing left to undo), else the error as the server said it (translated when it came as a Refusal). */
export function plainGuiError(error: string | Refusal): string {
  const message = typeof error === "string" ? error : error.plain;
  const refused = /^cannot (undo|redo): the notebook changed since/.exec(message);
  if (refused)
    return refused[1] === "undo"
      ? t("Can't undo: this step's code was changed somewhere else afterwards (in the code, or by the AI). Undo stopped so it won't overwrite that change.")
      : t("Can't redo: the code was changed somewhere else afterwards (in the code, or by the AI). Redo stopped so it won't overwrite that change.");
  if (message === "nothing to undo") return t("Nothing left to undo.");
  if (message === "nothing to redo") return t("Nothing left to redo.");
  return typeof error === "string" ? error : error.message;
}

/** The parts of the SDK's error messages ("What happened:", "Possible causes:", "How to fix:"), from the fullest of the
 * texts a failed step carries (one of them may be a cut-short summary, a single letter). */
export function sdkErrorParts(texts: readonly string[]): { what: string | null; causes: string[]; fixes: string[]; full: string } {
  const full = [...texts].sort((a, b) => b.length - a.length)[0] ?? "";
  const lines = full.split("\n").map((line) => line.trim());
  const what = lines.find((line) => line.startsWith("What happened:"))?.replace("What happened:", "").trim() || null;
  const list = (title: string) => {
    const at = lines.indexOf(title);
    if (at === -1) return [];
    const out: string[] = [];
    for (const line of lines.slice(at + 1)) {
      if (!line.startsWith("-")) break;
      out.push(line.replace(/^-\s*/, ""));
    }
    return out;
  };
  return { what, causes: list("Possible causes:"), fixes: list("How to fix:"), full };
}
