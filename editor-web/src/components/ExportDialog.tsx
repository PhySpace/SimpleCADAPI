import { Check, Copy, Download, Loader2 } from "lucide-react";
import { useState } from "react";

import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { useI18n } from "@/i18n";

/** Where an export stands: being made, written (the folder and the file names), or failed. */
export type ExportState = { phase: "working" } | { phase: "done"; dir: string; files: string[] } | { phase: "error"; message: string } | null;

/** What each kind of file is for, in a person's words (English keys of the translation table). */
const PURPOSE: Record<string, string> = {
  step: "STEP: opens in other CAD programs (SolidWorks, FreeCAD, Fusion 360)",
  stl: "STL: for a 3D printer's slicer",
  scadpkg: "SimpleCAD package: the full model with its history, for this SDK",
};

type SavePicker = (options: { suggestedName: string }) => Promise<{ createWritable: () => Promise<{ write: (data: Blob) => Promise<void>; close: () => Promise<void> }> }>;

/** Save one exported file where the person chooses: the system "save as" dialog where the browser has one, else a download. */
async function saveAs(name: string): Promise<"saved" | "downloaded" | "cancelled"> {
  const picker = (window as unknown as { showSaveFilePicker?: SavePicker }).showSaveFilePicker;
  if (picker) {
    let handle;
    try {
      handle = await picker({ suggestedName: name });
    } catch {
      return "cancelled"; // the person closed the dialog
    }
    try {
      const response = await fetch(`/api/export/file/${encodeURIComponent(name)}`);
      if (!response.ok) throw new Error(`HTTP ${response.status}`);
      const writable = await handle.createWritable();
      await writable.write(await response.blob());
      await writable.close();
      return "saved";
    } catch {
      // some browsers (an embedded one) show the dialog but refuse the write: a plain download still works
    }
  }
  const link = document.createElement("a");
  link.href = `/api/export/file/${encodeURIComponent(name)}`;
  link.download = name;
  link.click();
  return "downloaded";
}

/** The export dialog: it waits for the files, then says where they were written and offers "save as" for each. */
export function ExportDialog({ state, onClose }: { state: ExportState; onClose: () => void }) {
  const { t } = useI18n();
  const [copied, setCopied] = useState(false);
  const [saved, setSaved] = useState<Record<string, string>>({});
  const open = state !== null;
  const copy = (text: string) => {
    void navigator.clipboard?.writeText(text).then(() => {
      setCopied(true);
      window.setTimeout(() => setCopied(false), 1500);
    });
  };
  const save = (name: string) => {
    saveAs(name)
      .then((outcome) => {
        if (outcome === "saved") setSaved((s) => ({ ...s, [name]: t("Saved where you chose.") }));
        if (outcome === "downloaded") setSaved((s) => ({ ...s, [name]: t("Downloaded: look in the browser's downloads (usually the Downloads folder).") }));
      })
      .catch(() => setSaved((s) => ({ ...s, [name]: t("Could not save it here. Use the folder above: the file is already there.") })));
  };
  // every way out (the close button, Esc, a click outside) forgets what was saved: the next export starts clean
  const close = () => {
    setSaved({});
    onClose();
  };
  return (
    <Dialog
      open={open}
      onOpenChange={(next) => {
        if (!next) close();
      }}
    >
      <DialogContent className="max-w-lg">
        <DialogHeader>
          <DialogTitle>{t("Export")}</DialogTitle>
          <DialogDescription>
            {state?.phase === "working" && t("Making the files from the model; this takes a few seconds…")}
            {state?.phase === "done" && t("The files were written to this folder (next to the notebook):")}
            {state?.phase === "error" && t("The export failed:")}
          </DialogDescription>
        </DialogHeader>
        {state?.phase === "working" && (
          <div className="flex items-center gap-2 text-muted-foreground">
            <Loader2 className="size-4 animate-spin" />
            {t("building the package")}
          </div>
        )}
        {state?.phase === "error" && <p className="whitespace-pre-wrap text-[12px] text-fail">{state.message}</p>}
        {state?.phase === "done" && (
          <div className="flex flex-col gap-3">
            <div className="flex items-center gap-2 border-2 border-border px-2 py-1.5">
              <code className="min-w-0 flex-1 break-all text-[12px]">{state.dir}</code>
              <Button size="sm" variant="ghost" onClick={() => copy(state.dir)} title={t("Copy the folder path")}>
                {copied ? <Check /> : <Copy />}
                {copied ? t("copied") : t("Copy path")}
              </Button>
            </div>
            <ul className="flex flex-col gap-2">
              {state.files.map((name) => {
                const kind = name.split(".").pop()?.toLowerCase() ?? "";
                return (
                  <li key={name} className="flex flex-col gap-1">
                    <div className="flex items-center gap-2">
                      <div className="min-w-0 flex-1">
                        <div className="text-name">{name}</div>
                        {PURPOSE[kind] && <div className="text-[11px] text-muted-foreground">{t(PURPOSE[kind])}</div>}
                      </div>
                      <Button size="sm" variant="outline" className="shrink-0" onClick={() => save(name)}>
                        <Download />
                        {t("Save as…")}
                      </Button>
                    </div>
                    {saved[name] && <p className="text-[11px] text-pass">{saved[name]}</p>}
                  </li>
                );
              })}
            </ul>
          </div>
        )}
        <DialogFooter>
          <Button size="sm" onClick={close}>
            {t("Close")}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
