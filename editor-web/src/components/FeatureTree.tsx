import { Eye, EyeOff, Pencil, Redo2, Trash2, Undo2 } from "lucide-react";
import { plainGuiError, sdkErrorParts } from "@/lib/plain-label";
import { useEffect, useRef, useState } from "react";

import { CODE_FEATURE_ICON, FEATURE_ICONS } from "@/components/feature-icons";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { ScrollArea } from "@/components/ui/scroll-area";
import { plainLabel } from "@/lib/commands";
import { historyWords } from "@/lib/history-words";
import { candidateLabel, fetchRefStatus, refState, refTone, type Catalog, type FeatureRow, type FeatureState, type RefStatus, type Spec } from "@/lib/features";
import type { SketchInfo } from "@/lib/sketch-scene";
import { cn } from "@/lib/utils";
import { t } from "@/i18n";

/** Undo and redo with their counts; each says on hover what it would change (`undoWords`, `redoWords`). */
export function UndoRedo({
  state,
  busy,
  onUndo,
  onRedo,
  undoWords,
  redoWords,
}: {
  state: Pick<FeatureState, "undo" | "redo">;
  busy?: boolean;
  onUndo: () => void;
  onRedo: () => void;
  undoWords?: string | null;
  redoWords?: string | null;
}) {
  return (
    <span className="flex items-center gap-1">
      <Button
        type="button"
        size="sm"
        variant="outline"
        className="h-6 px-1.5"
        disabled={busy || state.undo === 0}
        title={undoWords ? t("Undo: {{what}} (Ctrl/Cmd+Z)", { what: undoWords }) : t("Undo the last feature change (Ctrl/Cmd+Z)")}
        onClick={onUndo}
      >
        <Undo2 /> {t("undo")} {state.undo > 0 && <span className="text-muted-foreground">{state.undo}</span>}
      </Button>
      <Button
        type="button"
        size="sm"
        variant="outline"
        className="h-6 px-1.5"
        disabled={busy || state.redo === 0}
        title={redoWords ? t("Redo: {{what}} (Ctrl/Cmd+Shift+Z)", { what: redoWords }) : t("Redo (Ctrl/Cmd+Shift+Z)")}
        onClick={onRedo}
      >
        <Redo2 /> {t("redo")} {state.redo > 0 && <span className="text-muted-foreground">{state.redo}</span>}
      </Button>
    </span>
  );
}

/** The texts a failed step carries (the SDK's message, possibly also a cut-short summary of it). */
function errorTexts(feature: FeatureRow): string[] {
  return feature.errors.map((error) =>
    typeof error === "string" ? error : String((error as Record<string, unknown>).message ?? (error as Record<string, unknown>).error ?? JSON.stringify(error)),
  );
}

function isFailed(feature: FeatureRow): boolean {
  return feature.errors.length > 0 || feature.status === "error" || feature.status === "exception";
}

function statusColor(feature: FeatureRow): string {
  if (isFailed(feature)) return "bg-fail";
  if (feature.status === "running" || feature.status === "queued") return "bg-focus";
  if (feature.status === "done" || feature.status === "ok" || feature.status === "idle") return "bg-pass";
  return "bg-muted-foreground";
}

/** What the status dot means, in words (its tooltip). */
function statusWord(feature: FeatureRow): string {
  if (isFailed(feature)) return t("Failed");
  if (feature.status === "running") return t("Running");
  if (feature.status === "queued") return t("Waiting to run");
  if (feature.status === "stale") return t("Changed, not run yet");
  if (feature.status === "done" || feature.status === "ok" || feature.status === "idle") return t("Ran fine");
  return t("Not run yet");
}

const TONE: Record<"pass" | "warn" | "fail", string> = { pass: "text-pass", warn: "text-amber-600", fail: "text-fail" };

/** The references of a failing feature's selections: their state (green / amber / red) and, for a split or a lost one,
 * the candidates; choosing one asks the server to write it into the reference (`piece=`, or a new reference). */
export function ReferenceHealth({ cell, version, busy, onRepair }: { cell: string; version: string; busy: boolean; onRepair: (slot: string, index: number, choice: number) => void }) {
  const [status, setStatus] = useState<RefStatus | null>(null);
  const [failure, setFailure] = useState<string | null>(null);
  useEffect(() => {
    let live = true;
    fetchRefStatus(cell).then(
      (found) => live && (setStatus(found), setFailure(null)),
      (error: Error) => live && (setStatus(null), setFailure(error.message)),
    );
    return () => void (live = false);
  }, [cell, version]);
  if (failure) return <p className="mt-1 pl-[22px] text-[11px] text-muted-foreground">{t("references:")} {failure}</p>;
  if (!status || status.badge === null) return null;
  const rows = Object.entries(status.slots).flatMap(([slot, list]) => list.map((row, index) => ({ slot, index, row, state: refState(row) })));
  // every picked face/edge is still found: that is not why the step failed, so say nothing
  if (rows.every(({ state }) => state === "ok" || state === "merged")) return null;
  return (
    <div className="mt-1 space-y-1 pl-[22px] text-[11px]" data-testid={`refs-${cell}`}>
      {rows.map(({ slot, index, row, state }) => {
          const what = t(SLOT_WORD[slot] ?? slot);
          return (
            <div key={`${slot}-${index}`}>
              <span className={cn("font-medium", TONE[refTone(state)])} title={state === "lost" && row.reason ? `${row.reason}${row.lost_at ? ` at ${row.lost_at}` : ""}` : undefined}>
                {t("{{what}} {{n}}: {{state}}", { what, n: index + 1, state: t(STATE_WORD[state]) })}
              </span>
              {(state === "split" || state === "lost") && row.candidates.length > 0 && (
                <div className="mt-0.5 flex flex-wrap gap-1">
                  {row.candidates.map((candidate, choice) => (
                    <Button key={choice} type="button" size="sm" variant="outline" className="h-6 px-1.5" disabled={busy}
                      title={state === "split" ? t("Use this piece") : t("Accept this look-alike")} onClick={() => onRepair(slot, index, choice)}>
                      {state === "split" ? t("piece {{n}}: {{what}}", { n: choice + 1, what: candidateLabel(candidate) }) : t("use instead: {{what}}", { what: candidateLabel(candidate) })}
                    </Button>
                  ))}
                </div>
              )}
            </div>
          );
        })}
    </div>
  );
}

const SLOT_WORD: Record<string, string> = { faces: "face", edges: "edge", vertices: "vertex", face: "face", edge: "edge" };
const STATE_WORD: Record<string, string> = { ok: "still there", merged: "still there (merged)", split: "split into pieces: pick one", lost: "can't be found" };

/** A failed step in a person's words: what did not work, what to do, and the SDK's own message folded away. */
function FailureNote({ name, texts }: { name: string; texts: string[] }) {
  const parts = sdkErrorParts(texts);
  return (
    <div className="mt-1 pl-[22px] text-[11px]">
      <p className="font-medium text-fail">{t("{{name}} did not work", { name })}</p>
      <p className="text-muted-foreground">{t("Try changing its numbers, or select the part and ask the AI to find out why and fix it.")}</p>
      {parts.full && (
        <details className="mt-0.5">
          <summary className="cursor-pointer select-none text-muted-foreground">{t("Details (the SDK's message, in English)")}</summary>
          <div className="mt-0.5 space-y-0.5 break-words text-muted-foreground">
            {parts.what && <p>{parts.what}</p>}
            {parts.causes.length > 0 && <p>{t("Possible causes:")} {parts.causes.join("; ")}</p>}
            {parts.fixes.length > 0 && <p>{t("How to fix:")} {parts.fixes.join("; ")}</p>}
            {!parts.what && <p className="whitespace-pre-wrap">{parts.full.slice(0, 600)}</p>}
          </div>
        </details>
      )}
    </div>
  );
}

/** The sketches of the notebook as the tree shows them: visibility (an eye), selection and the hover shared with the viewport. */
/** A step pointed at in the tree, shown on the model (App finds its faces): `pinned` by a click, `hover` while the pointer is on
 * its row (by cell); `found`: what is lit up for the pinned step (null: not known yet), its own faces or the whole part.
 * Hovering only lights up the model; the text of the rows changes on a click alone, so nothing moves under the pointer. */
export type TreeShow = {
  pinned: string | null;
  hover: string | null;
  found: { faces: number; whole: boolean } | null;
  onPin: (slug: string | null) => void;
  onHover: (slug: string | null) => void;
  /** Steps an agent's commands just changed (marked for a while). */
  recent?: ReadonlySet<string>;
};

export type TreeSketches = {
  infos: readonly SketchInfo[];
  hidden: ReadonlySet<string>;
  /** The faces picked (a face sketch is its faces: one face variable each, and its row picks them all). */
  selected: readonly string[];
  /** The 3D curves picked: a wire sketch's loops are curves (one wire value each), and its row picks them all. */
  curves: readonly string[];
  hover: string | null;
  onToggleHidden: (name: string) => void;
  /** Pick a face or a loop (Ctrl/Cmd: add or take out) by its variable's name; null clears the selection. */
  onSelect: (name: string | null, additive: boolean) => void;
  /** Pick several curves at once (the loops of a wire sketch): Ctrl/Cmd adds them, or takes them out when all are picked. */
  onSelectCurves: (names: string[], additive: boolean) => void;
  /** Pick several faces at once (the faces of a face sketch): Ctrl/Cmd adds them, or takes them out when all are picked. */
  onSelectFaces: (names: string[], additive: boolean) => void;
  onHover: (name: string | null) => void;
};

/** The features of the notebook in order, with edit, delete (arm, then click), and the product marker.
 * A sketch row has an eye (show or hide it in the viewport), selects on click and highlights with the viewport. */
export function FeatureTree({
  catalog,
  state,
  busy,
  error,
  unsure = [],
  onDismissUnsure,
  onEdit,
  onEditCode,
  onDelete,
  onUseProduct,
  onUndo,
  onRedo,
  historyNote,
  onRepairRef,
  sketches,
  show,
  unrun,
}: {
  sketches?: TreeSketches;
  show?: TreeShow;
  /** Cells of the notebook written but not run yet (any cell: a numbers cell is not a step of the tree). */
  unrun?: number;
  /** Write a choice into a reference of a feature's selection (`ref_repair`); without it, no repair buttons. */
  onRepairRef?: (cell: string, slot: string, index: number, choice: number) => void;
  catalog: Catalog | null;
  state: FeatureState;
  busy: boolean;
  error: string | null;
  /** Cells an undo or redo brought back where their old place was not certain; a note asks to check the order. */
  unsure?: string[];
  onDismissUnsure?: () => void;
  onEdit: (feature: FeatureRow, spec: Spec) => void;
  /** A step written as code (by the AI or by hand): its numbers tuned in place, else the code mode opened on it. */
  onEditCode?: (feature: FeatureRow) => void;
  onDelete: (feature: FeatureRow) => void;
  onUseProduct: (body: string) => void;
  onUndo: () => void;
  onRedo: () => void;
  /** What the last undo or redo did ("已撤销：添加「球体」"), shown for a moment. */
  historyNote?: string | null;
}) {
  const [armed, setArmed] = useState<string | null>(null);
  const undoWords = historyWords(state.undo_label, state.features, catalog);
  const redoWords = historyWords(state.redo_label, state.features, catalog);
  const armTimer = useRef<number | null>(null);
  useEffect(() => () => void (armTimer.current !== null && window.clearTimeout(armTimer.current)), []);
  const arm = (cell: string) => {
    setArmed(cell);
    if (armTimer.current !== null) window.clearTimeout(armTimer.current);
    armTimer.current = window.setTimeout(() => setArmed(null), 3000);
  };

  const stale = state.product && state.tip && state.product.body !== state.tip ? state.product : null;
  // steps written but not run yet (an agent writing with --no-run): the model on screen is the last run's, and what the
  // steps make is not known yet, so the part question below would be asked about guesses
  const waiting = unrun ?? state.features.filter((feature) => feature.status === "stale").length;

  /** A feature's name for a person: its operation in their language (Box → 方块), numbered when the operation repeats; a
   * feature with a written name (`# 名称：…`) shows that, other code its own name. */
  const plainName = (feature: (typeof state.features)[number]): string => {
    if (feature.title) return feature.title; // the name written for a person (# 名称：…), by the agent or by hand
    const spec = feature.gui ? catalog?.specs.find((item) => item.id === feature.gui?.spec) : undefined;
    if (!spec) return feature.slug;
    const label = t(plainLabel(spec.id, spec.label));
    const same = state.features.filter((other) => other.gui?.spec === feature.gui?.spec);
    return same.length > 1 ? `${label} ${same.indexOf(feature) + 1}` : label;
  };
  /** The steps behind brought-back cells, by name (a params cell counts as its feature), each once. */
  const unsureNames = (cells: string[]): string[] => {
    const names = cells.map((cell) => {
      const feature = state.features.find((item) => item.cell === cell || item.params_cell === cell);
      return feature ? `「${plainName(feature)}」` : t("a step");
    });
    return [...new Set(names)];
  };
  /** What a step does to what, for its second line when it has no note: "cuts away from «Box»", "fillet on «Box»". */
  const describeStep = (feature: (typeof state.features)[number], spec: Spec | undefined): string => {
    if (feature.reads.length === 0) return t("a new shape");
    const names = feature.reads.map((body) => `「${bodyName(body)}」`).join(t(", "));
    const operation = feature.gui?.values?.operation;
    if (operation === "cut") return t("cuts away from {{names}}", { names });
    if (operation === "join") return t("joined to {{names}}", { names });
    if (operation === "intersect") return t("keeps only what overlaps {{names}}", { names });
    if (spec) return t("{{op}} on {{names}}", { op: t(plainLabel(spec.id, spec.label)), names });
    return t("builds on {{names}}", { names });
  };
  /** The name of the feature that makes a body (bodies are code names). */
  const bodyName = (body: string): string => {
    const maker = state.features.find((feature) => feature.makes.includes(body));
    return maker ? plainName(maker) : body;
  };

  return (
    <div className="flex min-h-0 flex-1 flex-col">
      <div className="flex items-center justify-between border-b border-border px-2 py-1.5">
        <span className="label">{t("features")} {state.features.length > 0 && `(${state.features.length})`}</span>
        <UndoRedo state={state} busy={busy} onUndo={onUndo} onRedo={onRedo} undoWords={undoWords} redoWords={redoWords} />
      </div>
      {(historyNote || undoWords) && (
        // what the undo button would take back, said before it is pressed; after an undo or redo, what it did
        <p className="border-b border-border px-2 py-1 text-[11px] text-muted-foreground" data-testid="history-words">
          {historyNote && <span className="font-medium text-foreground">{historyNote}</span>}
          {historyNote && undoWords && " · "}
          {undoWords && t("next undo: {{what}}", { what: undoWords })}
        </p>
      )}
      {stale && state.tip && (
        <div className="space-y-1.5 border-b-2 border-focus bg-accent px-3 py-2 text-[12px]">
          <p>{t("The finished part is the result of {{name}}.", { name: bodyName(stale.body) })}</p>
          <Button type="button" size="sm" className="h-7 px-2.5" disabled={busy} onClick={() => onUseProduct(state.tip as string)}>
            {t("use {{body}} instead", { body: bodyName(state.tip as string) })}
          </Button>
        </div>
      )}
      {waiting > 0 && (
        <div className="border-b-2 border-focus bg-accent px-3 py-2 text-[12px]" data-testid="tree-waiting">
          {t("{{count}} step(s) written but not run yet: the model shows the last run.", { count: waiting })}
        </div>
      )}
      {waiting === 0 && !state.product && state.open.length > 1 && (
        // the words on their own lines, the choices under them: side by side, a narrow panel squeezed the text into a column
        <div className="space-y-1.5 border-b-2 border-focus bg-accent px-3 py-2 text-[12px]" data-testid="tree-choose-part">
          <p>{t("There are {{count}} separate shapes, and a part is one piece. Which one is the part?", { count: state.open.length })}</p>
          <div className="flex flex-wrap gap-1.5">
            {state.open.map((body) => (
              <Button key={body} type="button" size="sm" className="h-7 px-2.5" disabled={busy} onClick={() => onUseProduct(body)}>
                {t("use {{body}}", { body: bodyName(body) })}
              </Button>
            ))}
          </div>
          <p className="text-[11px] text-muted-foreground">{t("To make them one piece, join them: Boolean → Union.")}</p>
        </div>
      )}
      {error && <div className="border-b border-fail px-3 py-1 text-[11px] text-fail" title={error}>{plainGuiError(error)}</div>}
      {unsure.length > 0 && (
        <div className="flex items-start gap-2 border-b-2 border-focus bg-accent px-3 py-2 text-[12px]" data-testid="tree-unsure">
          <span className="min-w-0 flex-1">
            {t("{{names}} came back, but maybe not in its old place: check the order of the steps.", {
              names: unsureNames(unsure).join(t(", ")),
            })}
          </span>
          {onDismissUnsure && (
            <button type="button" className="shrink-0 text-muted-foreground hover:text-foreground" aria-label={t("Close")} title={t("Close")} onClick={onDismissUnsure}>
              ×
            </button>
          )}
        </div>
      )}
      <ScrollArea
        className="min-h-0 flex-1"
        onClick={(event) => {
          // a click on the empty part of the list (not on a row or a button) clears what the tree picked
          if (!(event.target as HTMLElement).closest("li, button")) {
            sketches?.onSelect(null, false);
            show?.onPin(null);
          }
        }}
      >
        {state.features.length === 0 ? (
          <p className="px-3 py-3 text-[11px] text-muted-foreground">{t("No features yet. Add a Box or another operation from the command bar; each one becomes an ordinary cell in the notebook.")}</p>
        ) : (
          <ul>
            {state.features.map((feature, position) => {
              const spec = feature.gui ? catalog?.specs.find((item) => item.id === feature.gui?.spec) : undefined;
              const name = plainName(feature);
              const failed = isFailed(feature);
              // No "product" badge: in a chain of steps the part is the last one, as in any feature tree. When it is not, or when
              // several solids are open, the banners above the list say so and offer the choice (the product is chosen, never
              // guessed: design-docs/part-holds-one-solid.md).
              const canEdit = Boolean(feature.gui && spec);
              const codeStep = !feature.gui && Boolean(onEditCode); // a step written as code: its numbers, or the code
              const Icon = feature.gui ? FEATURE_ICONS[feature.gui.spec] : CODE_FEATURE_ICON;
              const sketch = sketches?.infos.find((info) => info.cell === feature.cell);
              const hiddenSketch = sketch ? sketches?.hidden.has(sketch.name) : false;
              const loopNames = sketch?.loops.map((loop) => loop.name) ?? [];
              const faceNames = sketch?.faces.map((face) => face.name) ?? [];
              // a sketch is its loops (wire) or its faces (face): the row is picked while all of them are
              const selectedSketch = sketch
                ? loopNames.length > 0
                  ? loopNames.every((name) => sketches?.curves.includes(name))
                  : faceNames.length > 0 && faceNames.every((name) => sketches?.selected.includes(name))
                : false;
              const hoveredSketch = sketch ? sketches?.hover === sketch.name || faceNames.includes(sketches?.hover ?? "") : false;
              // a step that is not a sketch: pointed at, its faces light up on the model
              const pinned = !sketch && show?.pinned === feature.cell;
              const hovered = !sketch && show?.hover === feature.cell;
              // while the pointer is on another row, the model shows that one: the pinned row's bar steps back (no double marking)
              const shownHere = hovered || (pinned && !show?.hover);
              const recent = Boolean(show?.recent?.has(feature.cell));
              return (
                <li
                  key={feature.cell}
                  data-sketch={sketch?.name}
                  data-selected={selectedSketch || undefined}
                  data-hover={hoveredSketch || undefined}
                  data-shown={pinned || undefined}
                  data-recent={recent || undefined}
                  className={cn(
                    "border-b border-border px-3 py-2",
                    (sketch || show) && "cursor-pointer",
                    (hoveredSketch || hovered) && "bg-accent",
                    selectedSketch && "border-l-4 border-l-focus bg-accent",
                    pinned && (shownHere ? "border-l-4 border-l-focus bg-accent" : "border-l-4 border-l-border"),
                    recent && "bg-accent",
                  )}
                  onMouseEnter={sketch ? () => sketches?.onHover(sketch.name) : () => show?.onHover(feature.cell)}
                  onMouseLeave={sketch ? () => sketches?.onHover(null) : () => show?.onHover(null)}
                  onClick={(event) => {
                    if ((event.target as HTMLElement).closest("button")) return;
                    if (!sketch) {
                      show?.onPin(pinned ? null : feature.cell); // the shown row again: nothing shown
                      return;
                    }
                    if (loopNames.length > 0) {
                      // a wire sketch is its loops: the row picks every one of them (a loop alone is picked by its own button below)
                      const held = sketches?.curves ?? [];
                      if (!(event.ctrlKey || event.metaKey) && selectedSketch && held.length === loopNames.length) sketches?.onSelect(null, false);
                      else sketches?.onSelectCurves(loopNames, event.ctrlKey || event.metaKey);
                      return;
                    }
                    if (faceNames.length > 0) {
                      // a face sketch is its faces: the row picks every one of them (a face alone is picked by its own button below)
                      const held = sketches?.selected ?? [];
                      if (!(event.ctrlKey || event.metaKey) && selectedSketch && held.length === faceNames.length) sketches?.onSelect(null, false);
                      else sketches?.onSelectFaces(faceNames, event.ctrlKey || event.metaKey);
                    }
                  }}
                >
                  <div className="flex items-center gap-2">
                    <span className={cn("inline-block h-2 w-2 shrink-0", statusColor(feature))} title={statusWord(feature)} />
                    <span className="w-5 shrink-0 text-[10px] text-muted-foreground" title={t("Step {{n}}", { n: position + 1 })}>{position + 1}</span>
                    {Icon ? <Icon className="size-3.5 shrink-0 text-muted-foreground" aria-hidden /> : <span className="size-3.5 shrink-0" />}
                    <span className="min-w-0 flex-1 truncate font-medium" title={t("Name in the code: {{name}}", { name: feature.slug })}>{name}</span>
                    {recent && <Badge variant="secondary">{t("just changed")}</Badge>}
                    {sketch && sketch.usedBy.length > 0 && (
                      <Badge variant="secondary" title={t("Used by {{users}}: drawn dimmer in the viewport", { users: sketch.usedBy.join(", ") })}>
                        {t("used")}
                      </Badge>
                    )}
                  </div>
                  <div className={cn("mt-1 flex gap-2 pl-[22px]", pinned || selectedSketch ? "items-start" : "items-center")}>
                    {(() => {
                      // what the step does, in a sentence: its note (# 说明：…, or its code's first comment), else what it does to what
                      const lineage = describeStep(feature, spec);
                      const text = feature.note || lineage;
                      // one line in the list; the row clicked (or the sketch picked) opens it whole, with what it builds on under it
                      if (pinned || selectedSketch) {
                        return (
                          <span className="min-w-0 flex-1 whitespace-normal break-words text-[11px] text-muted-foreground" data-testid="step-words">
                            {text}
                            {feature.note && <span className="mt-0.5 block text-muted-foreground/80">{lineage}</span>}
                          </span>
                        );
                      }
                      return (
                        <span className="min-w-0 flex-1 truncate text-[11px] text-muted-foreground" title={feature.note ? `${feature.note}\n${lineage}` : lineage}>
                          {text}
                        </span>
                      );
                    })()}
                    {sketch && (
                      <Button
                        type="button"
                        size="icon"
                        variant="ghost"
                        className="h-6 w-6"
                        data-testid={`sketch-eye-${sketch.name}`}
                        aria-pressed={!hiddenSketch}
                        aria-label={hiddenSketch ? t("show {{name}} in the viewport", { name: sketch.name }) : t("hide {{name}} in the viewport", { name: sketch.name })}
                        title={hiddenSketch ? t("Show this sketch in the viewport") : t("Hide this sketch in the viewport")}
                        onClick={() => sketches?.onToggleHidden(sketch.name)}
                      >
                        {hiddenSketch ? <EyeOff className="text-muted-foreground" /> : <Eye />}
                      </Button>
                    )}
                    <span
                      title={
                        canEdit
                          ? t("Edit this feature")
                          : codeStep
                            ? t("Change this step's numbers (it was written as code, by the AI or by hand: its shape itself is changed in code mode, or by leaving the AI a comment)")
                            : t("This step was written as code (by the AI or by hand): to change it, leave the AI a comment, or edit it in code mode")
                      }
                    >
                      <Button
                        type="button"
                        size="icon"
                        variant="ghost"
                        className="h-6 w-6"
                        disabled={(!canEdit && !codeStep) || busy}
                        aria-label={t("edit {{name}}", { name: feature.slug })}
                        onClick={() => (spec ? onEdit(feature, spec) : codeStep && onEditCode?.(feature))}
                      >
                        <Pencil />
                      </Button>
                    </span>
                    <Button
                      type="button"
                      size="icon"
                      variant={armed === feature.cell ? "destructive" : "ghost"}
                      className="h-6 w-6"
                      disabled={busy}
                      aria-label={armed === feature.cell ? t("confirm delete {{name}}", { name: feature.slug }) : t("delete {{name}}", { name: feature.slug })}
                      title={armed === feature.cell ? t("Click again to delete") : t("Delete this feature")}
                      onClick={() => {
                        if (armed === feature.cell) {
                          setArmed(null);
                          onDelete(feature);
                        } else arm(feature.cell);
                      }}
                    >
                      <Trash2 />
                    </Button>
                  </div>
                  {sketch && sketch.loops.length > 0 && (
                    <div className="mt-1 flex flex-wrap items-center gap-1 pl-[22px]" data-testid={`sketch-loops-${sketch.slug}`}>
                      <span className="text-[10px] text-muted-foreground">{t("wires")}</span>
                      {sketch.loops.map((loop) => {
                        const on = sketches?.curves.includes(loop.name);
                        return (
                          <button
                            key={loop.name}
                            type="button"
                            data-loop={loop.name}
                            aria-pressed={on}
                            title={t("Pick this loop of {{sketch}}: the wire {{name}}", { sketch: sketch.slug, name: loop.name })}
                            className={cn("h-5 min-w-5 border px-1 font-mono text-[10px] font-bold hover:bg-accent", on ? "border-focus text-focus" : "border-input text-name")}
                            onClick={(event) => {
                              event.stopPropagation();
                              sketches?.onSelect(loop.name, event.ctrlKey || event.metaKey);
                            }}
                          >
                            {loop.label}
                          </button>
                        );
                      })}
                    </div>
                  )}
                  {sketch && sketch.faces.length > 0 && (
                    <div className="mt-1 flex flex-wrap items-center gap-1 pl-[22px]" data-testid={`sketch-faces-${sketch.slug}`}>
                      <span className="text-[10px] text-muted-foreground">{t("faces")}</span>
                      {sketch.faces.map((face) => {
                        const on = sketches?.selected.includes(face.name);
                        return (
                          <button
                            key={face.name}
                            type="button"
                            data-face={face.name}
                            aria-pressed={on}
                            title={face.holes === 1 ? t("Pick this face of {{sketch}}: {{name}}, with 1 hole", { sketch: sketch.slug, name: face.name }) : face.holes > 1 ? t("Pick this face of {{sketch}}: {{name}}, with {{count}} holes", { sketch: sketch.slug, name: face.name, count: face.holes }) : t("Pick this face of {{sketch}}: {{name}}", { sketch: sketch.slug, name: face.name })}
                            className={cn("h-5 min-w-5 border px-1 font-mono text-[10px] font-bold hover:bg-accent", on ? "border-focus text-focus" : "border-input text-name")}
                            onMouseEnter={() => sketches?.onHover(face.name)}
                            onMouseLeave={() => sketches?.onHover(sketch.name)}
                            onClick={(event) => {
                              event.stopPropagation();
                              sketches?.onSelect(face.name, event.ctrlKey || event.metaKey);
                            }}
                          >
                            {face.label}
                          </button>
                        );
                      })}
                    </div>
                  )}
                  {pinned && show?.found && show.found.faces === 0 && (
                    <p className="mt-1 pl-[22px] text-[11px] text-muted-foreground" data-testid="tree-no-faces">
                      {show.found.whole
                        ? t("This step made no new faces: it changed the whole part (moved or scaled it, for example), so the whole part is lit up.")
                        : t("None of the faces this step made are left on the finished part (a later step cut them away or covered them).")}
                    </p>
                  )}
                  {failed && <FailureNote name={name} texts={errorTexts(feature)} />}
                  {failed && onRepairRef && spec?.slots.some((slot) => slot.kind === "select") && (
                    <ReferenceHealth cell={feature.cell} version={`${feature.status}:${errorTexts(feature).join("|")}`} busy={busy} onRepair={(slot, index, choice) => onRepairRef(feature.cell, slot, index, choice)} />
                  )}
                </li>
              );
            })}
          </ul>
        )}
      </ScrollArea>
    </div>
  );
}
