import { Badge } from "@/components/ui/badge";
import { ScrollArea } from "@/components/ui/scroll-area";
import { JsonTree } from "@/components/JsonTree";
import type { SelectionItem } from "@/lib/selection";
import type { SyncState } from "@/lib/selection-sync";
import { MANUAL_MODE } from "@/lib/manual-mode";
import { measureItem, measureMany, measurePair, type MeasureRow } from "@/lib/measure";
import { t } from "@/i18n";

/** Right-hand inspector: what is selected in the viewport, each item with
 * the variable the selection cell assigns it to and its data as a tree. */
/** `sketches`: the named values picked with the sketch selection mode, sketches and 3D curves (`kind`: the badge). */
export function Inspector({ selection, sketches = [], sync = "idle" }: { selection: SelectionItem[]; sync?: SyncState; sketches?: { name: string; kind?: "sketch" | "curve" | "surface"; rows: { label: string; value: string }[] }[] }) {
  const count = selection.length + sketches.length;
  return (
    <div className="flex h-full flex-col">
      <div className="flex h-9 shrink-0 cursor-move items-center justify-between gap-2 border-b-2 border-border pl-3 pr-10" data-drag-handle title={t("Drag to move · double-click to put it back")}>
        <span className="label shrink-0 text-foreground">{t("selection")}</span>
        <span className="flex items-center gap-2">
          {selection.length > 0 && sync !== "idle" && (
            <span data-testid="selection-sync" className={`label truncate ${sync === "failed" ? "text-destructive" : sync === "synced" ? "text-foreground" : ""}`}>
              {sync === "synced" ? t("sent to AI ✓") : sync === "failed" ? t("not sent to AI, pick again") : t("sending to AI…")}
            </span>
          )}
          {count > 0 && <span className="label">{count}</span>}
        </span>
      </div>
      <ScrollArea className="min-h-0 flex-1">
        {count === 0 ? (
          <p className="p-3 text-[11px] text-muted-foreground">
            {MANUAL_MODE ? (
              // a person picking for themselves: the variable the pick is written to is the agent's business
              t("Click a solid, face, edge, vertex, sketch, 3D curve or surface on the model (pick the kind with the chips above). Ctrl/Cmd+click picks more than one.")
            ) : (
              <>
                {t("Click a solid, face, edge or vertex in the viewport (pick the kind with the chips). Ctrl/Cmd+click adds to the selection; picked model items are written to the notebook as")}{" "}
                <span className="text-name">selected_item</span>.
              </>
            )}
          </p>
        ) : (
          <ul>
            {sketches.map((sketch) => (
              <li key={`sketch:${sketch.name}`} className="border-b-2 border-border" data-testid="inspector-sketch">
                <div className="flex items-center gap-2 px-3 py-2">
                  <Badge variant="focus">{sketch.kind ?? "sketch"}</Badge>
                  <span className="min-w-0 flex-1 truncate text-name" title={sketch.name}>
                    {sketch.name}
                  </span>
                </div>
                <dl className="space-y-0.5 px-3 pb-2 text-[11px]">
                  {sketch.rows.map((row) => (
                    <Line key={row.label} label={row.label} value={row.value} />
                  ))}
                </dl>
              </li>
            ))}
            {selection.length >= 2 && selection.every((item) => !item.pending) && (
              <li className="border-b-2 border-border bg-accent/40 px-3 py-2" data-testid="inspector-between">
                <p className="label mb-1 text-foreground">{selection.length === 2 ? t("Between the two") : t("Altogether")}</p>
                <Rows rows={selection.length === 2 ? measurePair(selection[0], selection[1]) : measureMany(selection)} />
              </li>
            )}
            {selection.map((item) => {
              const measured = measureItem(item);
              const title = measured.titleValues
                ? t(measured.title, { kind: t(measured.titleValues.kind), way: t(measured.titleValues.way) })
                : t(measured.title);
              return (
                <li key={item.key} className="border-b-2 border-border">
                  <div className="flex items-center gap-2 px-3 pt-2">
                    <Badge variant="focus">{t(item.kind)}</Badge>
                    <span className="min-w-0 flex-1 truncate font-medium">{item.pending ? t("loading details…") : title}</span>
                  </div>
                  {/* while the details load there is nothing to measure yet: say nothing rather than "nothing to measure" */}
                  {!item.pending && (
                    <div className="px-3 py-2">
                      <Rows rows={measured.rows} />
                    </div>
                  )}
                  {/* what the code and the AI use: kept, out of the way */}
                  <details className="border-t border-border px-3 py-1.5 text-[11px]">
                    <summary className="cursor-pointer select-none text-muted-foreground">{t("Details (for the AI and developers)")}</summary>
                    <dl className="mt-1 space-y-0.5">
                      <Line label={t("variable")} value={item.variable} />
                      <Line label={t("entity")} value={item.entityId ?? "—"} />
                      <Line label={t("node")} value={item.nodeId} />
                      {item.definitionId && <Line label={t("definition")} value={item.definitionId} />}
                    </dl>
                    {(item.properties || item.geometry) && (
                      <div className="mt-2 space-y-2">
                        {item.properties && <Group title={t("properties")} value={item.properties} />}
                        {item.geometry && <Group title={t("geometry")} value={item.geometry} />}
                        {item.tags && item.tags.length > 0 && <Group title={t("tags")} value={item.tags} />}
                      </div>
                    )}
                  </details>
                </li>
              );
            })}
          </ul>
        )}
      </ScrollArea>
    </div>
  );
}

/** Measured numbers: a label, the value with its unit, and a button that copies the plain number. */
function Rows({ rows }: { rows: MeasureRow[] }) {
  if (!rows.length) return <p className="text-[11px] text-muted-foreground">{t("Nothing to measure here")}</p>;
  return (
    <dl className="space-y-1 text-[12px]">
      {rows.map((row) => (
        <div key={row.label} className="group flex items-baseline gap-2">
          <dt className="w-[5.5rem] shrink-0 text-muted-foreground">{t(row.label)}</dt>
          <dd className="min-w-0 flex-1 whitespace-nowrap tabular-nums" title={`${row.value} ${row.unit ?? ""}`}>
            {row.value} {row.unit && <span className="text-muted-foreground">{row.unit}</span>}
          </dd>
          {row.copy && (
            <button
              type="button"
              className="shrink-0 text-[10px] text-muted-foreground opacity-0 hover:text-foreground focus:opacity-100 group-hover:opacity-100"
              title={t("Copy")}
              onClick={() => {
                try {
                  void navigator.clipboard?.writeText(row.copy ?? row.value).catch(() => undefined);
                } catch {
                  /* the clipboard may be refused; the number is on screen to select */
                }
              }}
            >
              {t("Copy")}
            </button>
          )}
        </div>
      ))}
    </dl>
  );
}

function Line({ label, value }: { label: string; value: string }) {
  return (
    <div className="flex items-baseline gap-2">
      <dt className="w-[5.5rem] shrink-0 text-muted-foreground">{label}</dt>
      <dd className="min-w-0 flex-1 break-all" title={value}>
        {value}
      </dd>
    </div>
  );
}

function Group({ title, value }: { title: string; value: unknown }) {
  return (
    <div>
      <p className="label mb-1">{title}</p>
      <JsonTree value={value} openDepth={2} />
    </div>
  );
}
