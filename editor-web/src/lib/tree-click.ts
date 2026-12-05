/** What a click on a row of the feature tree does to the selection, the way every file list does it: a plain click on the one
 * row already picked clears the selection, a plain click on another row picks that row alone, and Ctrl/Cmd+click adds or takes
 * out the row (the caller's additive pick). */
export type RowClick = { kind: "clear" } | { kind: "pick"; additive: boolean };

export function rowClick(name: string, selected: readonly string[], additive: boolean): RowClick {
  if (!additive && selected.length === 1 && selected[0] === name) return { kind: "clear" };
  return { kind: "pick", additive };
}
