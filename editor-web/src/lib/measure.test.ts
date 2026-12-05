import { describe, expect, it } from "vitest";

import { facing, fmt, measureItem, measureMany, measurePair, type MeasureItem } from "@/lib/measure";

const topFace: MeasureItem = {
  kind: "face",
  properties: { area: 1200, centroid: [0, 0, 20], bounds: { min: [-20, -15, 20], max: [20, 15, 20] } },
  geometry: { type: "plane", normal: [0, 0, 1] },
};
const bottomFace: MeasureItem = {
  kind: "face",
  properties: { area: 1200, centroid: [0, 0, 0], bounds: { min: [-20, -15, 0], max: [20, 15, 0] } },
  geometry: { type: "plane", normal: [0, 0, -1] },
};
const sideFace: MeasureItem = {
  kind: "face",
  properties: { area: 600, centroid: [20, 0, 10] },
  geometry: { type: "plane", normal: [1, 0, 0] },
};

describe("fmt", () => {
  it("keeps two decimals at most and drops -0", () => {
    expect(fmt(12.3456)).toBe("12.35");
    expect(fmt(40)).toBe("40");
    expect(fmt(-0.001)).toBe("0");
  });
});

describe("facing", () => {
  it("names an axis direction and calls anything else slanted", () => {
    expect(facing([0, 0, 1])).toBe("facing up (+Z)");
    expect(facing([0, 0, -2])).toBe("facing down (−Z)");
    expect(facing([0.7, 0, 0.7])).toBe("slanted");
  });
});

describe("measureItem", () => {
  it("gives a flat face its direction, area, size and centre", () => {
    const m = measureItem(topFace);
    expect(m.titleValues).toEqual({ kind: "Flat face", way: "facing up (+Z)" });
    expect(m.rows.map((r) => [r.label, r.value])).toEqual([
      ["Area", "1200"],
      ["Size", "40 × 30"],
      ["Centre", "(0, 0, 20)"],
    ]);
  });

  it("gives a hole's wall its diameter", () => {
    const m = measureItem({ kind: "face", properties: { area: 754 }, geometry: { type: "cylinder", radius: 6 } });
    expect(m.title).toBe("Cylindrical face");
    expect(m.rows[0]).toMatchObject({ label: "Diameter", value: "12" });
  });

  it("tells a full circle from an arc, and gives a straight edge its length", () => {
    expect(measureItem({ kind: "edge", properties: { length: 2 * Math.PI * 6 }, geometry: { type: "circle", radius: 6 } }).title).toBe("Circle");
    expect(measureItem({ kind: "edge", properties: { length: Math.PI * 6 }, geometry: { type: "circle", radius: 6 } }).title).toBe("Arc");
    const line = measureItem({ kind: "edge", properties: { length: 40 }, geometry: { type: "line" } });
    expect(line.title).toBe("Straight edge");
    expect(line.rows[0]).toMatchObject({ label: "Length", value: "40" });
  });

  it("gives a solid its size, volume and surface area", () => {
    const m = measureItem({ kind: "solid", properties: { bounds: { min: [-20, -15, 0], max: [20, 15, 20] }, volume: 24000, surface_area: 5200 } });
    expect(m.rows.map((r) => [r.label, r.value])).toEqual([
      ["Size (X × Y × Z)", "40 × 30 × 20"],
      ["Volume", "24000"],
      ["Surface area", "5200"],
    ]);
  });
});

describe("measurePair", () => {
  it("measures two parallel faces: the distance between them, no angle, and the centre offset", () => {
    const rows = Object.fromEntries(measurePair(topFace, bottomFace).map((r) => [r.label, r.value]));
    expect(rows["Distance between the faces"]).toBe("20");
    expect(rows.Angle).toBe("0");
    expect(rows["Centre distance"]).toBe("20");
    expect(rows["ΔX / ΔY / ΔZ"]).toBe("0 / 0 / 20");
  });

  it("gives two faces at a right angle their angle and no face distance", () => {
    const rows = Object.fromEntries(measurePair(topFace, sideFace).map((r) => [r.label, r.value]));
    expect(rows.Angle).toBe("90");
    expect(rows["Distance between the faces"]).toBeUndefined();
  });
});

describe("measureMany", () => {
  it("adds up the faces' area and the edges' length", () => {
    const rows = measureMany([topFace, bottomFace, sideFace, { kind: "edge", properties: { length: 40 } }]);
    expect(rows.map((r) => [r.label, r.value])).toEqual([
      ["Total area", "3000"],
      ["Total length", "40"],
    ]);
  });
});
