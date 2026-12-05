/** What an agent's cell commands just changed (server: `agent.changed`, sent once the change has run): the cells it
 * wrote and those reading a number it changed, and the numbers.  The page lights those steps up and says it in a line,
 * so a person watching sees where the model changed. */

import { plainParamLabel } from "@/lib/plain-label";

export type ChangedNumber = { name: string; label: string; unit: string; from: number | boolean; to: number | boolean };
export type AgentChange = { cells: string[]; numbers: ChangedNumber[] };
type Step = { cell: string; index: number; title: string };
type Translate = (key: string, vars?: Record<string, string | number>) => string;

/** How long the line stays (the steps stay lit until the person points elsewhere). */
export const AGENT_NOTE_MS = 12_000;

export function parseAgentChange(envelope: Record<string, unknown>): AgentChange | null {
  const cells = Array.isArray(envelope["cells"]) ? envelope["cells"].map(String) : [];
  const numbers = Array.isArray(envelope["numbers"])
    ? (envelope["numbers"] as Record<string, unknown>[])
        .filter((row) => typeof row?.["name"] === "string")
        .map((row) => ({
          name: String(row["name"]),
          label: typeof row["label"] === "string" ? row["label"] : "",
          unit: typeof row["unit"] === "string" ? row["unit"] : "",
          from: row["from"] as number | boolean,
          to: row["to"] as number | boolean,
        }))
    : [];
  return cells.length || numbers.length ? { cells, numbers } : null;
}

function shown(value: number | boolean, t: Translate): string {
  if (typeof value === "boolean") return value ? t("switched on") : t("switched off");
  return String(Math.round(value * 1000) / 1000);
}

/** The steps of *change* in the tree's order (only cells that are steps of the tree). */
export function changedSteps(change: AgentChange, steps: readonly Step[]): Step[] {
  const wanted = new Set(change.cells);
  return steps.filter((step) => wanted.has(step.cell));
}

/** The line that says it: "AI 刚刚改了：第 2 步「毛坯」（圆角半径 2 → 5）". */
export function describeAgentChange(change: AgentChange, steps: readonly Step[], t: Translate): string | null {
  const named = changedSteps(change, steps).map((step) => t("step {{n}} «{{title}}»", { n: step.index, title: step.title }));
  const numbers = change.numbers.map((number) => {
    const label = number.label ? plainParamLabel(number.label) : number.name;
    const unit = number.unit && typeof number.to === "number" ? ` ${number.unit}` : "";
    return `${label} ${shown(number.from, t)} → ${shown(number.to, t)}${unit}`;
  });
  const sep = t(", ");
  if (named.length && numbers.length) return t("Just changed by the AI: {{steps}} ({{numbers}})", { steps: named.join(sep), numbers: numbers.join(sep) });
  if (named.length) return t("Just changed by the AI: {{steps}}", { steps: named.join(sep) });
  if (numbers.length) return t("Just changed by the AI: {{numbers}}", { numbers: numbers.join(sep) });
  return null;
}

/** The step to light up on the model: the last changed one (what was built last shows the change best). */
export function stepToShow(change: AgentChange, steps: readonly Step[]): string | null {
  const found = changedSteps(change, steps);
  return found.length ? found[found.length - 1].cell : null;
}
