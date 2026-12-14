import { t } from "@/i18n";
import { plainLabel } from "@/lib/commands";

/** What a step written as code does, guessed from the name in its code (an agent writes `corner_hole`, `boss`) and,
 * failing that, from its role: the word a person reads and the operation whose icon it takes.  A step with a written
 * name (`# 名称：…`) keeps that name; this only stands in for a missing one, so the tree never shows a code name. */
const BY_WORD: readonly { words: readonly string[]; label: string; icon: string }[] = [
  { words: ["hole", "holes", "bore", "drill", "counterbore", "countersink"], label: "Hole", icon: "hole" },
  { words: ["boss", "bosses", "pad", "standoff"], label: "Boss", icon: "boss_sketch" },
  { words: ["fillet", "fillets", "round", "rounds"], label: "Fillet", icon: "fillet" },
  { words: ["chamfer", "chamfers", "bevel"], label: "Chamfer", icon: "chamfer" },
  { words: ["shell"], label: "Shell", icon: "shell" },
  { words: ["pattern", "array"], label: "Pattern", icon: "linear_pattern" },
  { words: ["mirror", "mirrored"], label: "Mirror", icon: "mirror" },
  { words: ["slot", "slots", "pocket", "groove", "cut", "cutout"], label: "Cut", icon: "cut" },
];

const BY_ROLE: Record<string, { label: string; icon: string | null }> = {
  build: { label: "Base shape", icon: "extrude_sketch" },
  add: { label: "Added material", icon: "union" },
  subtract: { label: "Cut", icon: "cut" },
  modifier: { label: "Change", icon: null },
  modify: { label: "Change", icon: null },
  intersect: { label: "Intersect", icon: "intersect" },
  datum: { label: "Reference", icon: "workplane" },
};

/** The word (an English key, translated by the caller) and the operation's icon id for a step written as code. */
export function codeStepKind(slug: string, role: string | null | undefined): { label: string; icon: string | null } {
  const words = slug.toLowerCase().split(/[^a-z]+/).filter(Boolean);
  const found = BY_WORD.find((kind) => kind.words.some((word) => words.includes(word)));
  if (found) return { label: found.label, icon: found.icon };
  return BY_ROLE[role ?? ""] ?? { label: "Code step", icon: null };
}

type Named = { cell: string; slug: string; role?: string | null; title?: string | null; gui?: { spec: string } | null };
type Specs = { specs: readonly { id: string; label: string }[] } | null | undefined;

/** A step's name for a person: the name written for it (`# 名称：…`), else its operation in their language (方块), else what
 * its code does (孔, 凸台); numbered when another step has the same name ("孔 2"). */
export function stepName(feature: Named, features: readonly Named[], catalog: Specs): string {
  if (feature.title) return feature.title;
  const base = (item: Named): string => {
    const spec = item.gui ? catalog?.specs.find((entry) => entry.id === item.gui?.spec) : undefined;
    return spec ? t(plainLabel(spec.id, spec.label)) : t(codeStepKind(item.slug, item.role).label);
  };
  const name = base(feature);
  const same = features.filter((other) => !other.title && base(other) === name);
  return same.length > 1 ? `${name} ${same.indexOf(feature) + 1}` : name;
}
