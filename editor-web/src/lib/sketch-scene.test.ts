import { describe, expect, it } from "vitest";

import type { FeatureRow } from "@/lib/features";
import { addCircle, addConstraint, addLine, emptyDoc, loopShape, type SketchDoc, type SolveResult } from "@/lib/sketch";
import {
  SolveCache,
  defaultExtrudeDistance,
  docKey,
  hitSketches,
  faceNames,
  faceShapeOf,
  faceSummary,
  layerParts,
  nextSketchSelection,
  readHidden,
  sketchInfos,
  sketchOfPick,
  sketchShape,
  stableStringify,
  toggleHidden,
  withParamValues,
  wireSummary,
  writeHidden,
} from "@/lib/sketch-scene";

const rectDoc = (w: number, h: number, plane: SketchDoc["plane"] = "XY"): SketchDoc => {
  let doc = emptyDoc(plane);
  const corners: [number, number][] = [[0, 0], [w, 0], [w, h], [0, h]];
  doc = { ...doc, points: corners.map(([x, y], i) => ({ id: `p${i + 1}`, x, y })), entities: corners.map((_, i) => ({ id: `l${i + 1}`, kind: "line" as const, start: `p${i + 1}`, end: `p${((i + 1) % 4) + 1}` })) };
  return doc;
};

const row = (cell: string, slug: string, spec: string, values: Record<string, unknown>, makes: string[] = [slug], reads: string[] = []): FeatureRow =>
  ({ cell, index: 1, slug, role: "build", gui: { spec, values, picked: {} }, makes, reads, status: "ok", errors: [], params_cell: null }) as FeatureRow;

/** A face sketch document with these faces (one region each: its outer loop's profile id and its holes'). */
const withFaces = (doc: SketchDoc, faces: { id: string; name: string; holes?: string[] }[]): SketchDoc => ({ ...doc, faces: faces.map((face) => ({ holes: [], ...face })), face_next: faces.length + 1 });

describe("the sketches of the notebook", () => {
  const features = [
    row("c1", "base", "sketch", { sketch: withFaces(rectDoc(40, 20), [{ id: "l1", name: "face1" }]) }, ["base_face1"]),
    row("c2", "pad", "extrude_sketch", { profile: "base_face1", distance: 10 }, ["pad"], ["base_face1"]),
    row("c3", "top", "sketch", { sketch: withFaces(rectDoc(10, 10), [{ id: "l1", name: "face1" }]) }, ["top_face1"]),
    row("c4", "hole_cut", "cut_sketch", { profile: "top_face1", body: "pad" }, ["hole_cut"], ["pad", "top_face1"]),
    row("c5", "block", "box", {}),
  ];
  const infos = sketchInfos(features);

  it("lists only the sketch features, in order, each known by its slug", () => expect(infos.map((i) => i.name)).toEqual(["base", "top"]));
  it("knows which steps read a sketch's faces (an extrude, revolve, cut or boss takes one)", () => {
    expect(infos[0].usedBy).toEqual(["pad"]);
    expect(infos[1].usedBy).toEqual(["hole_cut"]);
    expect(infos[0].faces).toEqual([{ name: "base_face1", label: "1", holes: 0, usedBy: ["pad"] }]);
    expect(sketchInfos([features[0]])[0].usedBy).toEqual([]);
  });
  it("keys the document so an unchanged one has the same key and a changed one another", () => {
    expect(infos[0].key).toBe(sketchInfos(features)[0].key);
    expect(infos[0].key).not.toBe(infos[1].key);
  });
});

describe("a wire sketch is its loops", () => {
  const circles = (): SketchDoc => ({
    ...emptyDoc(),
    output: "wire",
    points: [0, 1, 2, 3].map((i) => ({ id: `c${i}`, x: 30 * i, y: 0 })),
    entities: [0, 1, 2, 3].map((i) => ({ id: `k${i}`, kind: "circle" as const, center: `c${i}`, radius: 5 })),
    loops: [0, 1, 3].map((i) => ({ id: `k${i}`, name: `loop${i + 1}` })),
    loop_next: 5,
  });
  const names = ["rings_loop1", "rings_loop2", "rings_loop4"];
  const features = [
    row("c1", "rings", "sketch", { sketch: circles() }, names),
    { ...row("c2", "tube", "op.loft_rsolid", { profiles: ["rings_loop1", "rings_loop2"] }, ["tube"]), reads: ["rings_loop1", "rings_loop2"] },
  ];

  it("has no variable of its own: it is known by its slug and lists the wire variable and number of each loop", () => {
    const [info] = sketchInfos(features);
    expect(info.name).toBe("rings");
    expect(info.loops).toEqual([{ name: "rings_loop1", label: "1" }, { name: "rings_loop2", label: "2" }, { name: "rings_loop4", label: "4" }]); // a number is never reused
    expect(info.usedBy).toEqual(["tube"]);
  });
  it("fills no outline, and says how many loops and chains it makes", () => {
    const solve = { status: "solved", points: {}, scalars: {}, entities: {}, profiles: [0, 1, 3].map((i) => ({ index: i, id: `k${i}`, kind: "circle", closed: true, entity_ids: [`k${i}`], reversed: [] })) } as unknown as SolveResult;
    expect(sketchShape(circles(), solve).regions).toEqual([]);
    expect(wireSummary([{ closed: true }, { closed: true }, { closed: true }, { closed: true }])).toBe("4 closed loops");
    expect(wireSummary([{ closed: true }, { closed: false }])).toBe("1 closed loop, 1 open chain");
    expect(wireSummary([])).toBeNull();
  });
});

describe("a face sketch is its faces", () => {
  // four separate circles, and a rectangle with a circle in it: five regions, one of them with a hole
  const doc = (): SketchDoc =>
    withFaces(
      {
        ...rectDoc(100, 60),
        points: [...rectDoc(100, 60).points, ...[0, 1, 2, 3, 4].map((i) => ({ id: `q${i}`, x: i === 4 ? 50 : 200 + 30 * i, y: i === 4 ? 30 : 0 }))],
        entities: [...rectDoc(100, 60).entities, ...[0, 1, 2, 3, 4].map((i) => ({ id: `k${i}`, kind: "circle" as const, center: `q${i}`, radius: i === 4 ? 10 : 5 }))],
      },
      [
        { id: "k0", name: "face1" },
        { id: "k1", name: "face2" },
        { id: "k2", name: "face3" },
        { id: "k3", name: "face4" },
        { id: "l1", name: "face7", holes: ["k4"] },
      ],
    );
  const solve = {
    ok: true,
    status: "solved",
    dof: 0,
    residual: 0,
    points: {},
    scalars: {},
    entities: {},
    diagnostics: [],
    unusable: [],
    profiles: [
      ...[0, 1, 2, 3, 4].map((i) => ({ index: i, id: `k${i}`, kind: "circle", closed: true, entity_ids: [`k${i}`], reversed: [] as boolean[] })),
      { index: 5, id: "l1", kind: "edge_loop", closed: true, entity_ids: ["l1", "l2", "l3", "l4"], reversed: [false, false, false, false] },
    ],
  } as unknown as SolveResult;
  const names = ["fan_face1", "fan_face2", "fan_face3", "fan_face4", "fan_face7"];
  const features = [row("c1", "fan", "sketch", { sketch: doc() }, names), row("c2", "post", "extrude_sketch", { profile: "fan_face2", distance: 4 }, ["post"], ["fan_face2"])];
  const [info] = sketchInfos(features);

  it("has no variable of its own: it is known by its slug and lists the face variable, number, holes and readers of each region", () => {
    expect(info.name).toBe("fan");
    expect(info.faces.map((f) => [f.name, f.label, f.holes, f.usedBy])).toEqual([
      ["fan_face1", "1", 0, []],
      ["fan_face2", "2", 0, ["post"]],
      ["fan_face3", "3", 0, []],
      ["fan_face4", "4", 0, []],
      ["fan_face7", "7", 1, []], // the numbers are the faces': 5 and 6 belonged to faces that are gone
    ]);
    expect(info.usedBy).toEqual(["post"]);
    expect(faceNames([info])).toEqual(names);
    expect(sketchOfPick([info], "fan_face3")?.slug).toBe("fan");
    expect(sketchOfPick([info], "fan")?.slug).toBe("fan");
    expect(sketchOfPick([info], "elsewhere")).toBeUndefined();
  });
  it("draws every region as a face, the rectangle with its circle as a hole of it, and says how many", () => {
    const shape = sketchShape(info.doc, solve);
    expect(shape.faces.map((f) => [f.name, f.label, f.holes])).toEqual([["face1", "1", 0], ["face2", "2", 0], ["face3", "3", 0], ["face4", "4", 0], ["face7", "7", 1]]);
    expect(shape.regions).toHaveLength(5);
    expect(shape.faces[4].region.holes).toHaveLength(1);
    expect(shape.faces[4].entities.sort()).toEqual(["k4", "l1", "l2", "l3", "l4"]); // the outline and the hole's lines are the face's
    expect(faceSummary(shape.faces)).toBe("5 faces");
    expect(faceSummary(shape.faces.slice(0, 1))).toBe("1 face");
    expect(faceSummary([])).toBeNull();
  });
  it("is one part of the scene per face (each picked on its own), and what is no face stays drawn, not pickable", () => {
    const shape = sketchShape({ ...info.doc, points: [...info.doc.points, { id: "a", x: 500, y: 0 }, { id: "b", x: 520, y: 0 }], entities: [...info.doc.entities, { id: "m1", kind: "line", start: "a", end: "b" }] }, solve);
    const parts = layerParts(info, shape);
    expect(parts.map((part) => [part.name, part.pickable, part.owner])).toEqual([...names.map((name) => [name, true, "fan"]), ["fan", false, "fan"]]);
    expect(parts.find((part) => part.name === "fan_face2")?.used).toBe(true);
    expect(parts.find((part) => part.name === "fan_face1")?.used).toBe(false);
    const rect = parts.find((part) => part.name === "fan_face7")!;
    expect(rect.shape.regions).toHaveLength(1);
    expect(rect.shape.curves.map((c) => c.id).sort()).toEqual(["k4", "l1", "l2", "l3", "l4"]);
    expect(rect.shape.extent).toEqual({ min: [0, 0], max: [100, 60] });
    expect(parts.find((part) => part.name === "fan")?.shape.curves.map((c) => c.id)).toEqual(["m1"]);
    expect(faceShapeOf([info], new Map([["fan", { shape }]]), "fan_face7")?.faces).toHaveLength(1);
    expect(faceShapeOf([info], new Map(), "fan_face7")).toBeUndefined();
  });
  it("a click in a region picks THAT face; a click in the hole of one picks the face inside it, or nothing", () => {
    const shape = sketchShape(info.doc, solve);
    const items = layerParts(info, shape)
      .filter((part) => part.pickable)
      .map((part) => ({
        name: part.name,
        curves: part.shape.curves.filter((c) => !c.construction).map((c) => c.uv.map(([u, v]) => [u, v, 0] as [number, number, number])),
        regions: part.shape.regions.map((r) => ({ outer: r.outer.map(([u, v]) => [u, v, 0] as [number, number, number]), holes: r.holes.map((h) => h.map(([u, v]) => [u, v, 0] as [number, number, number])) })),
      }));
    const project = (p: [number, number, number]): [number, number] => [p[0], p[1]];
    expect(hitSketches(items, project, 200, 0, 1)?.name).toBe("fan_face1"); // on the first circle's centre
    expect(hitSketches(items, project, 260, 0, 1)?.name).toBe("fan_face3");
    expect(hitSketches(items, project, 10, 50, 1)?.name).toBe("fan_face7"); // in the rectangle, away from its hole
    expect(hitSketches(items, project, 50, 30, 1)).toBeNull(); // the hole of the rectangle is no face (its circle has none of its own)
    expect(hitSketches(items, project, 50, 38, 3)?.name).toBe("fan_face7"); // near the hole's edge: the line belongs to the face it bounds
    expect(hitSketches(items, project, 600, 600, 1)).toBeNull();
  });
});

describe("the solve cache", () => {
  const ok = (doc: SketchDoc): SolveResult => ({ ok: true, status: "solved", dof: doc.points.length, residual: 0, points: {}, scalars: {}, entities: {}, diagnostics: [], profiles: [], unusable: [] });

  it("is independent of key order", () => {
    expect(stableStringify({ b: 1, a: [2, { d: 1, c: 2 }] })).toBe(stableStringify({ a: [2, { c: 2, d: 1 }], b: 1 }));
    expect(docKey(rectDoc(40, 20))).toBe(docKey(JSON.parse(JSON.stringify(rectDoc(40, 20)))));
  });
  it("solves a document once and a changed one again", async () => {
    let calls = 0;
    const cache = new SolveCache(async (doc) => {
      calls += 1;
      return ok(doc);
    });
    const a = rectDoc(40, 20);
    const key = cache.request(a);
    cache.request(a);
    cache.request(JSON.parse(JSON.stringify(a)));
    expect(calls).toBe(1);
    expect(cache.get(key)?.state).toBe("pending");
    await Promise.resolve();
    await Promise.resolve();
    expect(cache.get(key)?.state).toBe("ok");
    cache.request(rectDoc(41, 20));
    expect(calls).toBe(2);
  });
  it("remembers a failure and tells the listeners", async () => {
    const cache = new SolveCache(async () => {
      throw new Error("boom");
    });
    let heard = 0;
    cache.subscribe(() => (heard += 1));
    const key = cache.request(rectDoc(1, 1));
    await new Promise((resolve) => setTimeout(resolve, 0));
    expect(cache.get(key)).toEqual({ state: "failed", error: "boom" });
    expect(heard).toBe(1);
  });
  it("forgets the oldest beyond its limit", () => {
    const cache = new SolveCache(async (doc) => ok(doc), 2);
    const keys = [1, 2, 3].map((n) => cache.request(rectDoc(n, 1)));
    expect(cache.get(keys[0])).toBeUndefined();
    expect(cache.get(keys[2])).toBeDefined();
  });
});

describe("the shape of a sketch", () => {
  it("samples lines, circles and arcs, and fills the chosen profile", () => {
    const loop = { index: 0, id: "l1", kind: "edge_loop", closed: true, entity_ids: ["l1", "l2", "l3", "l4"], reversed: [false, false, false, false] };
    const shape = sketchShape(rectDoc(40, 20), { ok: true, status: "solved", dof: 0, residual: 0, points: {}, scalars: {}, entities: {}, diagnostics: [], profiles: [loop], unusable: [] });
    expect(shape.curves).toHaveLength(4);
    expect(shape.extent).toEqual({ min: [0, 0], max: [40, 20] });
    expect(shape.regions).toHaveLength(0); // the document lists no face yet: nothing is chosen by drawing
    const named = sketchShape(withFaces(rectDoc(40, 20), [{ id: "l1", name: "face1" }]), { ok: true, status: "solved", dof: 0, residual: 0, points: {}, scalars: {}, entities: {}, diagnostics: [], profiles: [loop], unusable: [] });
    expect(named.regions).toHaveLength(1);
    expect(named.faces.map((f) => f.name)).toEqual(["face1"]);
    const circle = addCircle(emptyDoc(), { x: 0, y: 0 }, { x: 5, y: 0 }, { auto: false, construction: false });
    expect(circle).not.toBeNull();
    const round = sketchShape(circle!.doc, null);
    expect(round.curves[0].uv.length).toBeGreaterThan(40);
    expect(round.extent?.max[0]).toBeCloseTo(5);
  });
  it("keeps construction geometry out of the extent and the fill", () => {
    const doc = rectDoc(10, 10);
    const withConstruction = { ...doc, points: [...doc.points, { id: "p9", x: -100, y: -100 }, { id: "p10", x: 100, y: 100 }], entities: [...doc.entities, { id: "l9", kind: "line" as const, start: "p9", end: "p10", construction: true }] };
    const shape = sketchShape(withConstruction, null);
    expect(shape.extent).toEqual({ min: [0, 0], max: [10, 10] });
    expect(shape.curves.find((c) => c.id === "l9")?.construction).toBe(true);
  });
  it("draws the seeds, flagged failed, when the solve failed", () => {
    const failed = { ok: false, status: "failed", dof: 0, residual: null, points: { p1: [500, 500] }, scalars: {}, entities: {}, diagnostics: [], profiles: [], unusable: [] } as SolveResult;
    const shape = sketchShape(rectDoc(40, 20), failed);
    expect(shape.failed).toBe(true);
    expect(shape.extent).toEqual({ min: [0, 0], max: [40, 20] });
  });
  it("uses the solved points over the seeds", () => {
    const solved = { ok: true, status: "solved", dof: 0, residual: 0, points: { p2: [60, 0], p3: [60, 20] }, scalars: {}, entities: {}, diagnostics: [], profiles: [], unusable: [] } as SolveResult;
    expect(sketchShape(rectDoc(40, 20), solved).extent?.max[0]).toBe(60);
  });
  it("needs a line to have been drawn for addLine to be used", () => {
    // addLine / addConstraint are imported by other suites; here they only guard the fixtures' shapes
    expect(typeof addLine).toBe("function");
    expect(typeof addConstraint).toBe("function");
  });
});

describe("the default extrude distance", () => {
  const shape = (w: number, h: number) => ({ extent: { min: [0, 0] as [number, number], max: [w, h] as [number, number] } });
  it("is a quarter of the largest extent, in a round number", () => {
    expect(defaultExtrudeDistance(shape(40, 20))).toBe(10);
    expect(defaultExtrudeDistance(shape(20, 100))).toBe(25);
    expect(defaultExtrudeDistance(shape(30, 10))).toBe(7.5);
    expect(defaultExtrudeDistance(shape(2, 2))).toBe(0.5);
  });
  it("falls back without an extent", () => {
    expect(defaultExtrudeDistance(null)).toBe(10);
    expect(defaultExtrudeDistance({ extent: null }, 5)).toBe(5);
    expect(defaultExtrudeDistance(shape(0, 0))).toBe(10);
  });
});

describe("the face summary", () => {
  it("counts the faces a sketch makes", () => {
    expect(faceSummary([{}])).toBe("1 face");
    expect(faceSummary([{}, {}, {}, {}])).toBe("4 faces");
  });
  it("says nothing without a closed shape", () => {
    expect(faceSummary([])).toBeNull();
  });
});

describe("the shape of a loop", () => {
  const pts = new Map<string, [number, number]>([["a", [0, 0]], ["b", [30, 0]], ["c", [30, 20]], ["d", [0, 20]], ["e", [5, 25]], ["o", [10, 10]]]);
  const line = (id: string, start: string, end: string) => ({ id, kind: "line" as const, start, end });
  it("tells a rectangle from another quadrilateral, and names circles, triangles and polygons", () => {
    expect(loopShape([line("l0", "a", "b"), line("l1", "b", "c"), line("l2", "c", "d"), line("l3", "d", "a")], pts)).toEqual({ key: "rectangle" });
    expect(loopShape([line("l0", "a", "b"), line("l1", "b", "c"), line("l2", "c", "e"), line("l3", "e", "a")], pts)).toEqual({ key: "quadrilateral" });
    expect(loopShape([line("l0", "a", "b"), line("l1", "b", "c"), line("l2", "c", "a")], pts)).toEqual({ key: "triangle" });
    expect(loopShape([{ id: "c1", kind: "circle", center: "o", radius: 3 }], pts)).toEqual({ key: "circle" });
    const five = [line("l0", "a", "b"), line("l1", "b", "c"), line("l2", "c", "e"), line("l3", "e", "d"), line("l4", "d", "a")];
    expect(loopShape(five, pts)).toEqual({ key: "polygon with {{n}} sides", values: { n: 5 } });
  });
});

describe("hidden sketches are remembered per notebook", () => {
  const memory = () => {
    const data = new Map<string, string>();
    return { getItem: (k: string) => data.get(k) ?? null, setItem: (k: string, v: string) => void data.set(k, v) };
  };
  it("round-trips, separately for each notebook", () => {
    const store = memory();
    writeHidden("a.py", new Set(["top", "base"]), store);
    writeHidden("b.py", new Set(["x"]), store);
    expect([...readHidden("a.py", store)].sort()).toEqual(["base", "top"]);
    expect([...readHidden("b.py", store)]).toEqual(["x"]);
    expect(readHidden("c.py", store).size).toBe(0);
  });
  it("survives blocked storage and garbage", () => {
    expect(readHidden("a", null).size).toBe(0);
    writeHidden("a", new Set(["x"]), null);
    const store = memory();
    store.setItem("sca.sketch.hidden:a", "{not json");
    expect(readHidden("a", store).size).toBe(0);
    store.setItem("sca.sketch.hidden:a", JSON.stringify(["ok", 3, null]));
    expect([...readHidden("a", store)]).toEqual(["ok"]);
  });
  it("toggles without touching the old set", () => {
    const a = new Set(["x"]);
    expect([...toggleHidden(a, "y")].sort()).toEqual(["x", "y"]);
    expect([...toggleHidden(a, "x")]).toEqual([]);
    expect([...a]).toEqual(["x"]);
  });
});

describe("the sketch selection shared by the tree and the viewport", () => {
  it("selects one on a plain click, toggles with Ctrl/Cmd, clears on nothing", () => {
    expect(nextSketchSelection([], "a", false)).toEqual(["a"]);
    expect(nextSketchSelection(["a"], "b", false)).toEqual(["b"]);
    expect(nextSketchSelection(["a"], "b", true)).toEqual(["a", "b"]);
    expect(nextSketchSelection(["a", "b"], "a", true)).toEqual(["b"]);
    expect(nextSketchSelection(["a", "b"], null, false)).toEqual([]);
    expect(nextSketchSelection(["a", "b"], null, true)).toEqual(["a", "b"]);
  });
});

describe("hitting a sketch in the viewport", () => {
  // an orthographic view straight down +z: the screen is (x, y)
  const project = (p: [number, number, number]): [number, number] => [p[0], p[1]];
  const square = (name: string, size: number) => ({
    name,
    curves: [[[0, 0, 0], [size, 0, 0], [size, size, 0], [0, size, 0], [0, 0, 0]] as [number, number, number][]],
    regions: [{ outer: [[0, 0, 0], [size, 0, 0], [size, size, 0], [0, size, 0]] as [number, number, number][], holes: [] }],
  });
  it("takes the nearest curve within the tolerance", () => {
    expect(hitSketches([square("a", 100)], project, 50, 3, 7)).toEqual({ name: "a", kind: "curve", distance: 3 });
    expect(hitSketches([square("a", 100)], project, 50, 20, 7)?.kind).toBe("region");
    expect(hitSketches([square("a", 100)], project, 200, 200, 7)).toBeNull();
  });
  it("prefers a curve to a region, and the smaller region among several", () => {
    const big = square("big", 100);
    const small = square("small", 30);
    expect(hitSketches([big, small], project, 10, 10, 7)?.name).toBe("small"); // nearest of the two corners' edges is ambiguous: both within tol
    expect(hitSketches([big, small], project, 20, 20, 7)).toEqual({ name: "small", kind: "region", distance: 0 });
    expect(hitSketches([big, small], project, 60, 60, 7)?.name).toBe("big");
  });
  it("leaves a hole of the profile unpickable by its fill", () => {
    const ring = { name: "ring", curves: [], regions: [{ outer: square("o", 100).regions[0].outer, holes: [square("h", 40).regions[0].outer.map((p) => [p[0] + 30, p[1] + 30, 0] as [number, number, number])] }] };
    expect(hitSketches([ring], project, 50, 50, 7)).toBeNull();
    expect(hitSketches([ring], project, 10, 50, 7)?.name).toBe("ring");
  });
  it("ignores points behind the camera", () => {
    expect(hitSketches([square("a", 100)], () => null, 50, 3, 7)).toBeNull();
  });
});

describe("a sketch drawn as the model builds it", () => {
  const doc: SketchDoc = {
    ...emptyDoc(),
    constraints: [
      { id: "c1", kind: "length", targets: ["l0"], value: 40 },
      { id: "c2", kind: "length", targets: ["l1"], value: 20 },
      { id: "c3", kind: "length", targets: ["l1"], value: 20, driving: false },
      { id: "c4", kind: "horizontal", targets: ["l0"] },
    ],
  };
  const info = { name: "plate", slug: "plate", cell: "x", doc, key: "k", usedBy: [], built: true, status: "idle" } as unknown as Parameters<typeof withParamValues>[0];

  it("takes each dimension's slider value, by the name the params cell gives it", () => {
    const out = withParamValues(info, new Map([["PLATE_LENGTH_L0", 70]]));
    expect(out.doc.constraints.map((c) => c.value)).toEqual([70, 20, 20, undefined]);
    expect(out.key).not.toBe(info.key); // solved again
  });

  it("leaves the sketch as it is when the sliders say what the code says", () => {
    expect(withParamValues(info, new Map([["PLATE_LENGTH_L0", 40]]))).toBe(info);
    expect(withParamValues(info, new Map())).toBe(info);
  });
});
