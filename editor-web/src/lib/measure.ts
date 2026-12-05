/** What picked geometry measures, in a person's words: the inspector's top block (Onshape-style: picking is measuring).
 *
 * Built from what a pick already carries (properties: bounds, area, length, volume, surface_area, centroid, position;
 * geometry: type, normal, radius), so nothing is asked of the kernel.  Two items give the distance between their centres
 * with its X/Y/Z parts, and for two flat faces the angle between them and, when they are parallel, the distance between the
 * planes; more items give the total area or length.  Words are English keys of the translation table. */

export type MeasureItem = { kind: string; properties?: Record<string, unknown> | null; geometry?: Record<string, unknown> | null };
/** One line: `label` and `unit` are translation keys; `value` is the number as shown; `copy` the plain number to copy. */
export type MeasureRow = { label: string; value: string; unit?: string; copy?: string };
export type Measured = { title: string; titleValues?: Record<string, string>; rows: MeasureRow[] };

type V3 = [number, number, number];

const vec = (value: unknown): V3 | null =>
  Array.isArray(value) && value.length >= 3 && value.slice(0, 3).every((n) => typeof n === "number" && Number.isFinite(n)) ? [value[0], value[1], value[2]] : null;
const num = (value: unknown): number | null => (typeof value === "number" && Number.isFinite(value) ? value : null);
const sub = (a: V3, b: V3): V3 => [a[0] - b[0], a[1] - b[1], a[2] - b[2]];
const dot = (a: V3, b: V3) => a[0] * b[0] + a[1] * b[1] + a[2] * b[2];
const norm = (a: V3) => Math.hypot(a[0], a[1], a[2]);

/** A number for a person: at most two decimals, no trailing zeros, no "-0". */
export function fmt(value: number): string {
  const rounded = Math.round(value * 100) / 100;
  return String(Object.is(rounded, -0) ? 0 : rounded);
}

const row = (label: string, value: number, unit?: string): MeasureRow => ({ label, value: fmt(value), unit, copy: fmt(value) });

/** Which way a flat face points, when it points along an axis (Z is up in this editor). */
export function facing(normal: V3 | null): string | null {
  if (!normal) return null;
  const n = norm(normal);
  if (!(n > 0)) return null;
  const [x, y, z] = normal.map((c) => c / n);
  const sides: [number, string][] = [
    [z, "facing up (+Z)"], [-z, "facing down (−Z)"], [x, "facing +X"], [-x, "facing −X"], [y, "facing +Y"], [-y, "facing −Y"],
  ];
  const best = sides.find(([c]) => c > 0.999);
  return best ? best[1] : "slanted";
}

function center(item: MeasureItem): V3 | null {
  return vec(item.properties?.centroid) ?? vec(item.properties?.position) ?? vec(item.geometry?.position);
}

function extents(item: MeasureItem): V3 | null {
  const bounds = item.properties?.bounds as { min?: unknown; max?: unknown } | undefined;
  const min = vec(bounds?.min);
  const max = vec(bounds?.max);
  return min && max ? sub(max, min) : null;
}

/** One picked item: what it is and its key numbers. */
export function measureItem(item: MeasureItem): Measured {
  const p = item.properties ?? {};
  const g = item.geometry ?? {};
  const type = typeof g.type === "string" ? g.type : "";
  const radius = num(g.radius);
  const rows: MeasureRow[] = [];
  const middle = center(item);
  if (item.kind === "face") {
    const area = num(p.area);
    if (type === "cylinder" && radius !== null) rows.push(row("Diameter", radius * 2, "mm"));
    if (type === "sphere" && radius !== null) rows.push(row("Diameter", radius * 2, "mm"));
    if (area !== null) rows.push(row("Area", area, "mm²"));
    const size = extents(item);
    if (size && type === "plane") {
      const sides = size.filter((d) => d > 1e-6);
      if (sides.length === 2) rows.push({ label: "Size", value: `${fmt(sides[0])} × ${fmt(sides[1])}`, unit: "mm" });
    }
    if (middle) rows.push({ label: "Centre", value: `(${middle.map(fmt).join(", ")})`, unit: "mm" });
    const kind = { plane: "Flat face", cylinder: "Cylindrical face", sphere: "Spherical face", torus: "Ring face" }[type] ?? "Curved face";
    const way = type === "plane" ? facing(vec(g.normal)) : null;
    return { title: way ? "{{kind}} · {{way}}" : kind, titleValues: way ? { kind, way } : undefined, rows };
  }
  if (item.kind === "edge") {
    const length = num(p.length);
    const full = radius !== null && length !== null && Math.abs(length - 2 * Math.PI * radius) < 1e-3 * Math.max(1, length);
    if (type === "circle" && radius !== null) rows.push(row("Diameter", radius * 2, "mm"));
    if (length !== null) rows.push(row("Length", length, "mm"));
    if (middle) rows.push({ label: "Centre", value: `(${middle.map(fmt).join(", ")})`, unit: "mm" });
    const kind = type === "line" ? "Straight edge" : type === "circle" ? (full ? "Circle" : "Arc") : "Curved edge";
    return { title: kind, rows };
  }
  if (item.kind === "solid" || item.kind === "component") {
    const size = extents(item);
    if (size) rows.push({ label: "Size (X × Y × Z)", value: size.map(fmt).join(" × "), unit: "mm", copy: size.map(fmt).join(" × ") });
    const volume = num(p.volume);
    if (volume !== null) rows.push(row("Volume", volume, "mm³"));
    const surface = num(p.surface_area);
    if (surface !== null) rows.push(row("Surface area", surface, "mm²"));
    if (middle) rows.push({ label: "Centre of mass", value: `(${middle.map(fmt).join(", ")})`, unit: "mm" });
    return { title: item.kind === "component" ? "Component" : "Solid", rows };
  }
  if (item.kind === "vertex") {
    if (middle) rows.push({ label: "Position", value: `(${middle.map(fmt).join(", ")})`, unit: "mm" });
    return { title: "Point", rows };
  }
  return { title: item.kind, rows };
}

/** Two picked items: the distance between their centres and its parts; two flat faces add their angle, and the distance
 * between them when they are parallel. */
export function measurePair(a: MeasureItem, b: MeasureItem): MeasureRow[] {
  const rows: MeasureRow[] = [];
  const ca = center(a);
  const cb = center(b);
  const na = a.geometry?.type === "plane" ? vec(a.geometry?.normal) : null;
  const nb = b.geometry?.type === "plane" ? vec(b.geometry?.normal) : null;
  if (na && nb && norm(na) > 0 && norm(nb) > 0) {
    const cos = Math.min(1, Math.abs(dot(na, nb)) / (norm(na) * norm(nb)));
    const angle = (Math.acos(cos) * 180) / Math.PI;
    if (angle < 0.01 && ca && cb) rows.push(row("Distance between the faces", Math.abs(dot(sub(cb, ca), na)) / norm(na), "mm"));
    rows.push(row("Angle", angle, "°"));
  }
  if (ca && cb) {
    const d = sub(cb, ca);
    rows.push(row("Centre distance", norm(d), "mm"));
    rows.push({ label: "ΔX / ΔY / ΔZ", value: d.map((c) => fmt(Math.abs(c))).join(" / "), unit: "mm", copy: d.map((c) => fmt(Math.abs(c))).join(" / ") });
  }
  return rows;
}

/** Three or more items: the total area of the faces and the total length of the edges among them. */
export function measureMany(items: readonly MeasureItem[]): MeasureRow[] {
  const area = items.filter((i) => i.kind === "face").reduce((sum, i) => sum + (num(i.properties?.area) ?? 0), 0);
  const length = items.filter((i) => i.kind === "edge").reduce((sum, i) => sum + (num(i.properties?.length) ?? 0), 0);
  const rows: MeasureRow[] = [];
  if (area > 0) rows.push(row("Total area", area, "mm²"));
  if (length > 0) rows.push(row("Total length", length, "mm"));
  return rows;
}
