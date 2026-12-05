import { useEffect, useRef, useState, type ReactNode } from "react";
import { ChevronsRight, ScanSearch } from "lucide-react";

import { useFloatingDrag } from "@/lib/useFloatingDrag";
import { useSizeTransition } from "@/lib/useSizeTransition";
import { cn } from "@/lib/utils";
import { t } from "@/i18n";

/** Whether a card is open, remembered in this browser (a convenience: without a remembered choice, or when storage is
 * unavailable, it reads as *initial*). The second setter changes it for this page only: what the page does on its
 * own (opening on a pick) is not the person's choice, so it is not remembered. */
function useRemembered(
  key: string,
  initial = true,
): [boolean, (open: boolean) => void, (open: boolean) => void] {
  const [open, setOpen] = useState(() => {
    try {
      const saved = window.localStorage.getItem(key);
      return saved === null ? initial : saved !== "closed";
    } catch {
      return initial;
    }
  });
  return [
    open,
    (next) => {
      setOpen(next);
      try {
        window.localStorage.setItem(key, next ? "open" : "closed");
      } catch {
        // storage blocked: the choice lasts until the page reloads
      }
    },
    setOpen,
  ];
}

const CARD = "pointer-events-auto border-2 border-primary bg-popover/95 shadow-[4px_4px_0_var(--shadow-hard)] backdrop-blur-sm";
/** The content of a folded card: what it is, on one line. */
const PILL = "flex shrink-0 items-center gap-1.5 whitespace-nowrap px-2 py-1 text-[10px] font-semibold uppercase tracking-[0.08em]";

/** What floats over the viewport in both modes (the panels are the left column):
 *
 * - right, under the axis gizmo: the inspector of the selection, collapsible, with the partial-model notice under it;
 * - top centre: the selection kinds and "fit";
 * - top left: the notice of split tags. */
export function FloatingPanels({
  inspector,
  chips,
  selectionCount,
  task,
  locked,
  leftNotice,
  rightNotice,
}: {
  inspector: ReactNode;
  chips: ReactNode;
  selectionCount: number;
  task: boolean;
  locked: boolean;
  leftNotice: ReactNode;
  rightNotice: ReactNode;
}) {
  // folded until something is picked: with nothing picked it only says how to pick, over the model's corner
  const [inspectorOpen, setInspectorOpen, setInspectorOpenForNow] = useRemembered("sca.floating.inspector", false);
  // and folded again when the pick is cleared, if it was the pick that opened it
  const hadSelection = useRef(selectionCount > 0);
  const openedByPick = useRef(false);
  useEffect(() => {
    const has = selectionCount > 0;
    if (has && !hadSelection.current && !inspectorOpen) {
      openedByPick.current = true;
      setInspectorOpenForNow(true);
    } else if (!has && hadSelection.current && openedByPick.current) {
      openedByPick.current = false;
      setInspectorOpenForNow(false);
    }
    hadSelection.current = has;
    // eslint-disable-next-line react-hooks/exhaustive-deps -- follows the pick only
  }, [selectionCount]);
  const inspectorBox = useSizeTransition<HTMLDivElement>(inspectorOpen);
  // the person moves these out of each other's way: the inspector by its header, the notice anywhere on it
  const inspectorDrag = useFloatingDrag("sca.floating.inspector.at");
  const noticeDrag = useFloatingDrag("sca.floating.notice.at", { anywhere: true });
  return (
    <div inert={locked} className={cn("pointer-events-none absolute inset-0 z-[5]", locked && "opacity-40")} data-testid="floating-panels">
      {!task && leftNotice && <div className="pointer-events-none absolute left-2 top-14 flex w-[min(420px,45%)] flex-col">{leftNotice}</div>}
      <div className="pointer-events-none absolute bottom-16 right-2 top-[156px] flex w-[min(300px,34%)] flex-col items-end gap-2">
        <div
          {...inspectorDrag.bind}
          ref={(element: HTMLDivElement | null) => {
            inspectorBox.current = element;
            inspectorDrag.bind.ref(element);
          }}
          className={cn(CARD, "relative flex flex-col overflow-hidden", inspectorOpen ? "max-h-[70%] w-full" : "hover:bg-accent")}
          data-testid={inspectorOpen ? "floating-inspector" : undefined}
        >
          {inspectorOpen ? (
            <div className="flex min-h-0 flex-col">
              <div className="min-h-0 overflow-y-auto">{inspector}</div>
              <button
                type="button"
                className="absolute right-0 top-0 z-10 flex h-9 w-8 items-center justify-center border-l-2 border-border bg-popover text-muted-foreground hover:text-foreground"
                aria-label={t("Collapse the inspector")}
                title={t("Collapse the inspector")}
                onClick={() => {
                  openedByPick.current = false;
                  setInspectorOpen(false);
                }}
              >
                <ChevronsRight className="size-3.5" />
              </button>
            </div>
          ) : (
            <button type="button" className={PILL} onClick={() => {
                openedByPick.current = false;
                setInspectorOpen(true);
              }} aria-label={t("Open the inspector")}>
              <ScanSearch className="size-3.5" />
              {t("inspector")}{selectionCount > 0 ? ` · ${selectionCount}` : ""}
            </button>
          )}
        </div>
        {rightNotice && (
          <div className="pointer-events-auto w-full cursor-move" title={t("Drag to move · double-click to put it back")} {...noticeDrag.bind}>
            {rightNotice}
          </div>
        )}
      </div>
      {!task && (
        <div className={cn(CARD, "scroll-row absolute left-1/2 top-2 max-w-[calc(100%-1rem)] -translate-x-1/2 items-center gap-1 px-1 py-1")} data-testid="selection-kinds">
          {chips}
        </div>
      )}
    </div>
  );
}
