import { t } from "@/i18n";
import { plainLabel } from "@/lib/commands";
import { codeStepKind } from "@/lib/step-names";
import type { Catalog, FeatureRow, HistoryLabel } from "@/lib/features";

/** A step of the history by name, for a person: its written name (# 名称：…), else its operation in their language (box →
 * 方块), else the code's name. */
function stepName(slug: string, label: HistoryLabel, features: readonly FeatureRow[], catalog: Catalog | null): string {
  const written = label.titles?.[slug] ?? features.find((feature) => feature.slug === slug)?.title;
  if (written) return written;
  const spec = catalog?.specs.find((item) => item.id === slug.replace(/_\d+$/, ""));
  if (spec) return t(plainLabel(spec.id, spec.label));
  const feature = features.find((item) => item.slug === slug);
  return t(codeStepKind(slug, feature?.role).label); // a step written as code: what it does, never its code name
}

/** What an entry of the history did, in words: 添加「球体」, 删除「方块」, 修改「方块」和「圆柱」, 改「方块」的数值. */
export function historyWords(label: HistoryLabel | null | undefined, features: readonly FeatureRow[], catalog: Catalog | null): string | null {
  if (!label) return null;
  const names = label.names.map((slug) => `「${stepName(slug, label, features, catalog)}」`).join(t(", "));
  if (label.op === "add") return t("add {{names}}", { names });
  if (label.op === "delete") return t("delete {{names}}", { names });
  if (label.op === "numbers") return names ? t("change the numbers of {{names}}", { names }) : t("change some numbers");
  return names ? t("change {{names}}", { names }) : t("a change");
}
