import type { ParamMeta } from "@/components/ParamControl";
import { Button } from "@/components/ui/button";
import { t } from "@/i18n";
import { plainParamLabel } from "@/lib/plain-label";

const SHOWN = 3;

/** Numbers tried in the editor and not written into the code (the editor keeps them beside the notebook, in params.json): the
 * model on screen uses them, the code and a run from the command line do not.  Said once, at the top, with the two ways out,
 * so nobody is surprised that the same file builds differently elsewhere. */
export function UnsavedParams({ params, onWrite, onRevert }: { params: readonly ParamMeta[]; onWrite: (names: string[]) => void; onRevert: (names: string[]) => void }) {
  const tried = params.filter((param) => param.modified);
  if (!tried.length) return null;
  const names = tried.map((param) => param.id);
  const words = tried
    .slice(0, SHOWN)
    .map((param) =>
      t("{{name}} {{value}} (the code says {{code}})", {
        name: plainParamLabel(param.label || param.id),
        value: `${String(param.value)}${param.unit ? ` ${param.unit}` : ""}`,
        code: `${String(param.default)}${param.unit ? ` ${param.unit}` : ""}`,
      }),
    )
    .join(t(", "));
  return (
    <div className="space-y-1.5 border-b-2 border-focus bg-accent px-3 py-2 text-[12px]" data-testid="unsaved-params">
      <p>
        {t("{{count}} numbers were tried here and are not in the code yet:", { count: tried.length })} <span className="font-medium">{words}</span>
        {tried.length > SHOWN && t(" and {{more}} more", { more: tried.length - SHOWN })}
      </p>
      <p className="text-[11px] text-muted-foreground">{t("The model here uses them; the file itself, a run from the command line, or someone you send it to still uses the code's numbers.")}</p>
      <div className="flex flex-wrap gap-1.5">
        <Button type="button" size="sm" className="h-7 px-2.5" onClick={() => onWrite(names)}>
          {t("Write them into the code")}
        </Button>
        <Button type="button" size="sm" variant="outline" className="h-7 px-2.5" onClick={() => onRevert(names)}>
          {t("Back to the code's numbers")}
        </Button>
      </div>
    </div>
  );
}
