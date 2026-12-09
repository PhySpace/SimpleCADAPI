import { describe, expect, it } from "vitest";

import {
  LatestSolver,
  addArc,
  addCircle,
  addRectangle,
  addConstraint,
  addLine,
  applicableConstraints,
  applySolved,
  constraintTargets,
  docToJson,
  dragDoc,
  dragPoints,
  emptyDoc,
  ensurePoint,
  faceLabel,
  faceLabelSpot,
  faceRegions,
  findLoops,
  gridStep,
  hitTest,
  isFixed,
  measure,
  nextId,
  normalizeDoc,
  parseDimension,
  removeEntity,
  removePoint,
  screenToWorld,
  snap,
  stripTemp,
  worldToScreen,
  zoomAt,
  type SketchDoc,
  type SolveResult,
} from "@/lib/sketch";

const opts = { auto: true, construction: false };

function rectangle(w = 40, h = 20): SketchDoc {
  let doc = emptyDoc();
  const a = ensurePoint(doc, { x: 0, y: 0 });
  doc = a.doc;
  let at = a.id;
  const first = a.id;
  for (const [x, y] of [[w, 0], [w, h], [0, h]] as const) {
    const made = addLine(doc, at, { x, y }, opts)!;
    doc = made.doc;
    at = made.endId;
  }
  return addLine(doc, at, { x: 0, y: 0, pointId: first }, opts)!.doc;
}

const result = (over: Partial<SolveResult> = {}): SolveResult => ({ ok: true, status: "underconstrained", dof: 1, residual: 0, points: {}, scalars: {}, entities: {}, diagnostics: [], profiles: [], unusable: [], ...over });

describe("ids", () => {
  it("generates p, l, c, a, k ids without clashes", () => {
    const doc = rectangle();
    expect(doc.points.map((p) => p.id)).toEqual(["p1", "p2", "p3", "p4"]);
    expect(doc.entities.map((e) => e.id)).toEqual(["l1", "l2", "l3", "l4"]);
    expect(nextId("l", doc)).toBe("l5");
    expect(nextId("k", doc)).toBe("k5"); // four auto constraints exist
    const circle = addCircle(doc, { x: 10, y: 10 }, { x: 13, y: 10 }, opts)!;
    expect(circle.id).toBe("c1");
    const arc = addArc(circle.doc, { x: 0, y: 0 }, { x: 5, y: 0 }, { x: 0, y: 7 }, opts)!;
    expect(arc.id).toBe("a1");
    const all = [...arc.doc.points.map((p) => p.id), ...arc.doc.entities.map((e) => e.id), ...arc.doc.constraints.map((c) => c.id)];
    expect(new Set(all).size).toBe(all.length);
    for (const id of all) expect(id).toMatch(/^[a-z][a-z0-9_]{0,30}$/);
  });
});

describe("drawing", () => {
  it("adds horizontal/vertical constraints to near-aligned lines and aligns the seed", () => {
    const doc = rectangle(40, 20);
    expect(doc.constraints.map((c) => c.kind)).toEqual(["horizontal", "vertical", "horizontal", "vertical"]);
    const slanted = addLine(emptyDoc(), ensurePoint(emptyDoc(), { x: 0, y: 0 }).id, { x: 10, y: 0.3 }, opts);
    expect(slanted).toBeNull(); // the start point is not in the document yet
    const start = ensurePoint(emptyDoc(), { x: 0, y: 0 });
    const made = addLine(start.doc, start.id, { x: 10, y: 0.3 }, opts)!;
    expect(made.doc.points[1].y).toBe(0);
    expect(made.doc.constraints[0].kind).toBe("horizontal");
    const off = addLine(start.doc, start.id, { x: 10, y: 5 }, opts)!;
    expect(off.doc.constraints).toHaveLength(0);
    const manual = addLine(start.doc, start.id, { x: 10, y: 0.3 }, { auto: false, construction: true })!;
    expect(manual.doc.constraints).toHaveLength(0);
    expect(manual.doc.entities[0].construction).toBe(true);
  });

  it("reuses an existing point and refuses a zero length line", () => {
    const doc = rectangle();
    expect(doc.points).toHaveLength(4);
    const same = addLine(doc, "p1", { x: 0, y: 0, pointId: "p1" }, opts);
    expect(same).toBeNull();
  });

  it("makes a circle with a radius seed and an arc whose end lies on the circle", () => {
    const circle = addCircle(emptyDoc(), { x: 1, y: 2 }, { x: 4, y: 6 }, opts)!;
    expect(circle.doc.entities[0]).toMatchObject({ kind: "circle", center: "p1", radius: 5 });
    expect(addCircle(emptyDoc(), { x: 1, y: 2 }, { x: 1, y: 2 }, opts)).toBeNull();
    const arc = addArc(emptyDoc(), { x: 0, y: 0 }, { x: 5, y: 0 }, { x: 0, y: 20 }, opts)!;
    const end = arc.doc.points.find((p) => p.id === "p3")!;
    expect(end.x).toBeCloseTo(0);
    expect(end.y).toBeCloseTo(5);
  });

  it("deletes entities with their constraints and orphan points", () => {
    const doc = rectangle();
    const without = removeEntity(doc, "l1");
    expect(without.entities.map((e) => e.id)).toEqual(["l2", "l3", "l4"]);
    expect(without.constraints.some((c) => c.targets.includes("l1"))).toBe(false);
    expect(without.points).toHaveLength(4); // still held by the other lines
    const gone = removePoint(doc, "p1");
    expect(gone.entities.map((e) => e.id)).toEqual(["l2", "l3"]);
    expect(gone.points.map((p) => p.id)).not.toContain("p1");
  });
});

describe("rectangle", () => {
  it("closes four lines on the first corner, each kept horizontal or vertical", () => {
    const made = addRectangle(emptyDoc(), { x: 0, y: 0 }, { x: 30, y: 20 }, { auto: false, construction: false })!;
    expect(made.lineIds).toHaveLength(4);
    expect(made.doc.points).toHaveLength(4);
    const kinds = made.doc.constraints.map((c) => c.kind).sort();
    expect(kinds).toEqual(["horizontal", "horizontal", "vertical", "vertical"]);
    const first = made.doc.entities.find((e) => e.id === made.lineIds[0])!;
    const last = made.doc.entities.find((e) => e.id === made.lineIds[3])!;
    expect(last.end).toBe(first.start);
    expect(made.width).toBe(made.lineIds[0]);
    expect(made.height).toBe(made.lineIds[1]);
  });

  it("joins the far corner to an existing point it snapped onto instead of making a new one there", () => {
    const start = ensurePoint(emptyDoc(), { x: 40, y: 25 });
    const made = addRectangle(start.doc, { x: 0, y: 0 }, { x: 39.98, y: 25.01, pointId: start.id }, { auto: false, construction: false })!;
    expect(made.doc.points).toHaveLength(4); // the existing point and three new corners, no duplicate on top of it
    const far = made.doc.entities.find((e) => e.id === made.lineIds[1])!;
    expect(far.end).toBe(start.id);
    expect(made.doc.points.find((p) => p.id === start.id)).toMatchObject({ x: 40, y: 25 });
  });

  it("refuses corners that span no area", () => {
    expect(addRectangle(emptyDoc(), { x: 0, y: 0 }, { x: 0, y: 5 }, opts)).toBeNull();
    expect(addRectangle(emptyDoc(), { x: 0, y: 0 }, { x: 5, y: 0 }, opts)).toBeNull();
  });
});

describe("applicableConstraints", () => {
  const doc = (() => {
    let d = rectangle();
    d = addCircle(d, { x: 10, y: 10 }, { x: 12, y: 10 }, opts)!.doc;
    d = addCircle(d, { x: 30, y: 10 }, { x: 32, y: 10 }, opts)!.doc;
    return d;
  })();
  it("offers nothing for an empty selection or an unknown id", () => {
    expect(applicableConstraints([], doc)).toEqual([]);
    expect(applicableConstraints(["nope"], doc)).toEqual([]);
  });
  it("one line", () => expect(applicableConstraints(["l1"], doc)).toEqual(["horizontal", "vertical", "length"]));
  it("two lines", () => expect(applicableConstraints(["l1", "l2"], doc)).toEqual(["coincident", "parallel", "perpendicular", "collinear", "equal_length", "line_distance", "angle"]));
  it("a point and a line", () => expect(applicableConstraints(["p3", "l1"], doc)).toEqual(["point_on", "midpoint", "fix"]));
  it("two points", () =>
    expect(applicableConstraints(["p1", "p3"], doc)).toEqual(["points_horizontal", "points_vertical", "coincident", "fix", "distance", "distance_x", "distance_y"]));
  it("a circle", () => expect(applicableConstraints(["c1"], doc)).toEqual(["radius", "diameter"]));
  it("two circles", () => expect(applicableConstraints(["c1", "c2"], doc)).toEqual(["tangent", "concentric", "equal_radius"]));
  it("a line and a circle", () => expect(applicableConstraints(["l1", "c1"], doc)).toEqual(["tangent"]));
  it("fix for any point", () => expect(applicableConstraints(["p2"], doc)).toEqual(["fix"]));
  it("symmetric needs two points and a line", () => expect(applicableConstraints(["p1", "p3", "l2"], doc)).toEqual(["symmetric", "fix"]));
  it("orders targets as the server wants them", () => {
    expect(constraintTargets("point_on", ["l1", "p3"], doc)).toEqual([["p3", "l1"]]);
    expect(constraintTargets("tangent", ["c1", "l1"], doc)).toEqual([["l1", "c1"]]);
    expect(constraintTargets("symmetric", ["l2", "p1", "p3"], doc)).toEqual([["p1", "p3", "l2"]]);
    expect(constraintTargets("fix", ["p1", "p2"], doc)).toEqual([["p1"], ["p2"]]);
    expect(constraintTargets("radius", ["l1"], doc)).toEqual([]);
  });
});

describe("measure", () => {
  const doc = rectangle(40, 20);
  it("measures from the solved geometry when there is one, else from the seeds", () => {
    expect(measure("length", ["l1"], doc, null)).toBeCloseTo(40);
    const solved = result({ points: { p1: [0, 0], p2: [50, 0], p3: [50, 20], p4: [0, 20] } });
    expect(measure("length", ["l1"], doc, solved)).toBeCloseTo(50);
    expect(measure("distance", ["p1", "p3"], doc, null)).toBeCloseTo(Math.hypot(40, 20));
    expect(measure("distance_x", ["p1", "p2"], doc, null)).toBe(40);
    expect(measure("distance_y", ["p2", "p1"], doc, null)).toBeCloseTo(0);
    expect(measure("angle", ["l1", "l2"], doc, null)).toBeCloseTo(90);
    expect(measure("line_distance", ["l1", "l3"], doc, null)).toBeCloseTo(20);
  });
  it("measures a circle", () => {
    const d = addCircle(emptyDoc(), { x: 0, y: 0 }, { x: 3, y: 0 }, opts)!.doc;
    expect(measure("radius", ["c1"], d, null)).toBe(3);
    expect(measure("diameter", ["c1"], d, null)).toBe(6);
    expect(measure("radius", ["c1"], d, result({ entities: { c1: { radius: 4 } } }))).toBe(4);
  });
  it("parses dimension text", () => {
    expect(parseDimension(" 12.5 ", "length")).toBe(12.5);
    expect(parseDimension("45°", "angle")).toBe(45);
    expect(parseDimension("-3", "length")).toBeNull();
    expect(parseDimension("-3", "distance_x")).toBe(-3);
    expect(parseDimension("abc", "length")).toBeNull();
  });
});

describe("snapping and view", () => {
  const points = new Map<string, [number, number]>([["p1", [10, 10]]]);
  it("snaps to a nearby point before the grid", () => {
    expect(snap([10.3, 9.8], points, { grid: 5, tol: 1 })).toMatchObject({ pointId: "p1", x: 10, y: 10, kind: "point" });
  });
  it("snaps to the grid, or stays free", () => {
    expect(snap([12.4, 7.6], points, { grid: 5, tol: 0.5 })).toMatchObject({ x: 10, y: 10, kind: "grid" });
    expect(snap([12.4, 7.6], points, { grid: null, tol: 0.5 })).toMatchObject({ x: 12.4, y: 7.6, kind: "free" });
  });
  it("skips given points", () => {
    expect(snap([10, 10], points, { grid: null, tol: 1, skip: new Set(["p1"]) }).kind).toBe("free");
  });
  it("round-trips world and screen and zooms about the cursor", () => {
    const view = { scale: 4, ox: 100, oy: 200 };
    const [sx, sy] = worldToScreen(view, 3, 5);
    expect(screenToWorld(view, sx, sy)).toEqual([3, 5]);
    const zoomed = zoomAt(view, 250, 120, 2);
    const before = screenToWorld(view, 250, 120);
    const after = screenToWorld(zoomed, 250, 120);
    expect(after[0]).toBeCloseTo(before[0]);
    expect(after[1]).toBeCloseTo(before[1]);
    expect(zoomed.scale).toBe(8);
  });
  it("picks a readable grid step", () => {
    expect(gridStep(10)).toBe(2);
    expect(gridStep(1)).toBe(20);
    expect(gridStep(100)).toBe(0.2);
  });
});

describe("hit testing", () => {
  const doc = addCircle(rectangle(), { x: 10, y: 10 }, { x: 13, y: 10 }, opts)!.doc;
  it("finds points before entities, and entities near their curves", () => {
    expect(hitTest(doc, null, [0.2, 0.1], 1)).toEqual({ kind: "point", id: "p1" });
    expect(hitTest(doc, null, [20, 0.4], 1)).toEqual({ kind: "entity", id: "l1" });
    expect(hitTest(doc, null, [13.2, 10], 1)).toEqual({ kind: "entity", id: "c1" });
    expect(hitTest(doc, null, [20, 5], 1)).toBeNull();
  });
});

// What the SDK's inspect_sketch_rsketchprofiles answers for the documents below: the loops are the SDK's, never the frontend's.
const loopProfile = (index: number, entity_ids: string[]) => ({ index, id: entity_ids[0], kind: "edge_loop", closed: true, entity_ids, reversed: entity_ids.map(() => false) });
const circleProfile = (index: number, id: string) => ({ index, id, kind: "circle", closed: true, entity_ids: [id], reversed: [] as boolean[] });
const withCircle = () => addCircle(rectangle(), { x: 20, y: 10 }, { x: 23, y: 10 }, opts)!.doc;
const solved = [circleProfile(0, "c1"), loopProfile(1, ["l1", "l2", "l3", "l4"])];

describe("loops", () => {
  it("are the SDK's closed profiles, drawn from the solved geometry", () => {
    const loops = findLoops(withCircle(), result({ profiles: solved }));
    expect(loops).toHaveLength(2);
    const rect = loops.find((l) => l.entities.length === 4)!;
    expect(rect.index).toBe(1);
    expect(rect.area).toBeCloseTo(800);
    expect(rect.centroid[0]).toBeCloseTo(20);
    expect(rect.centroid[1]).toBeCloseTo(10);
    const circle = loops.find((l) => l.key === "c1")!;
    expect(circle.index).toBe(0);
    expect(circle.area).toBeCloseTo(Math.PI * 9);
  });
  it("are none until the SDK has answered, and none for what it does not offer (open chains, branched edges)", () => {
    expect(findLoops(withCircle(), null)).toHaveLength(0);
    const chain = { ...loopProfile(0, ["l1", "l2", "l3"]), kind: "edge_chain", closed: false };
    expect(findLoops(removeEntity(rectangle(), "l4"), result({ profiles: [chain] }))).toHaveLength(0);
  });
  it("ignore a profile of entities the document no longer has (a result older than the document)", () => {
    expect(findLoops(removeEntity(rectangle(), "l4"), result({ profiles: [loopProfile(0, ["l1", "l2", "l3", "l4"])] }))).toHaveLength(0);
  });
  it("walk arcs and reversed edges as the profile says: a D shape", () => {
    let doc = emptyDoc();
    const c = ensurePoint(doc, { x: 0, y: 0 });
    doc = c.doc;
    doc = addArc(doc, { x: 0, y: 0, pointId: c.id }, { x: 0, y: -5 }, { x: 0, y: 5 }, opts)!.doc;
    doc = addLine(doc, "p3", { x: 0, y: -5, pointId: "p2" }, opts)!.doc;
    const [loop] = findLoops(doc, result({ profiles: [loopProfile(0, ["a1", "l1"])] }));
    expect(loop.area).toBeGreaterThan(30);
    expect(loop.area).toBeLessThan(40); // about half of pi * 25 = 39.3 (24 chord samples)
    expect(loop.centroid[0]).toBeGreaterThan(0);
    const wrong = findLoops(doc, result({ profiles: [{ ...loopProfile(0, ["a1", "l1"]), reversed: [true, true] }] }));
    expect(wrong[0].area).toBeCloseTo(loop.area); // the same face walked the other way round
  });
});

describe("faces", () => {
  // a rectangle with a circle in it (the circle is the rectangle's hole), and a second, separate circle beside it
  const nested = () => addCircle(withCircle(), { x: 80, y: 10 }, { x: 83, y: 10 }, opts)!.doc;
  const profiles = [circleProfile(0, "c1"), circleProfile(1, "c2"), loopProfile(2, ["l1", "l2", "l3", "l4"])];
  const withFaces = (faces: SketchDoc["faces"]) => ({ ...nested(), faces });
  it("are the document's faces drawn from the solved loops: an outer loop and the loops directly inside it", () => {
    const doc = withFaces([
      { id: "c2", name: "face1", holes: [] },
      { id: "l1", name: "face2", holes: ["c1"] },
    ]);
    const faces = faceRegions(doc, result({ profiles }));
    expect(faces.map((f) => [f.ref.name, f.outer.id, f.holes.map((h) => h.id)])).toEqual([
      ["face1", "c2", []],
      ["face2", "l1", ["c1"]],
    ]);
    expect(faces[1].outer.area).toBeCloseTo(800); // the rectangle itself; the hole is its own loop
    expect(faces.map((f) => faceLabel(f.ref))).toEqual(["1", "2"]);
  });
  it("leave out a face whose outer loop the solve no longer lists, and are none for a wire sketch or before a solve", () => {
    const doc = withFaces([{ id: "gone", name: "face1", holes: [] }, { id: "c2", name: "face2", holes: ["vanished"] }]);
    expect(faceRegions(doc, result({ profiles })).map((f) => [f.ref.name, f.holes.length])).toEqual([["face2", 0]]);
    expect(faceRegions(doc, null)).toEqual([]);
    expect(faceRegions({ ...doc, output: "wire" }, result({ profiles }))).toEqual([]);
  });
  it("write the number where the face is: under the top edge, and clear of a hole there", () => {
    const outer: [number, number][] = [[0, 0], [100, 0], [100, 100], [0, 100]];
    const open = faceLabelSpot(outer, []);
    expect(open.x).toBeCloseTo(50);
    expect(open.y).toBeLessThan(25);
    const hole: [number, number][] = [[30, 5], [70, 5], [70, 40], [30, 40]];
    const clear = faceLabelSpot(outer, [hole]);
    const inside = (p: { x: number; y: number }, poly: [number, number][]) => p.x > poly[0][0] && p.x < poly[1][0] && p.y > poly[0][1] && p.y < poly[2][1];
    expect(inside(clear, hole)).toBe(false); // the hole is where the top spot would be: the number goes beside it, still near the top
    expect(inside(clear, [[0, 0], [100, 0], [100, 100], [0, 100]])).toBe(true);
    const none = faceLabelSpot([[0, 0], [4, 0], [4, 4], [0, 4]], []);
    expect(none.x).toBeGreaterThanOrEqual(0);
    expect(none.x).toBeLessThanOrEqual(4);
  });
});

describe("document round trip", () => {
  it("survives JSON and fills in defaults", () => {
    const doc = addConstraint(rectangle(), { kind: "length", targets: ["l1"], value: 40, driving: true });
    expect(normalizeDoc(JSON.parse(JSON.stringify(docToJson(doc))))).toEqual(doc);
    expect(normalizeDoc(null)).toEqual(emptyDoc());
    expect(normalizeDoc({ plane: "XZ", profile: 2, inner: [0, "x"], points: [{ id: "a", x: 1, y: 2 }] })).toMatchObject({ plane: "XZ", faces: [], face_next: 1, fully_constrained: false }); // no chosen profile any more
    expect(normalizeDoc({ plane: "QQ" }).plane).toBe("XY");
  });
  it("sends a wire document with its loops and no faces, a face document with its faces and no loops", () => {
    const wire = normalizeDoc({ output: "wire", profile: 3, inner: [1], faces: [{ id: "k0", name: "face1", holes: [] }], loops: [{ id: "k0", name: "loop2" }, { id: "k1", name: "first" }, { id: 7 }], points: [{ id: "a", x: 0, y: 0 }] });
    expect(wire.loops).toEqual([{ id: "k0", name: "loop2" }]); // only well-formed loops
    expect(wire.loop_next).toBe(3); // above the highest number in use
    const sent = docToJson(wire) as unknown as Record<string, unknown>;
    expect("profile" in sent || "inner" in sent || "faces" in sent || "face_next" in sent).toBe(false);
    expect(sent.loops).toEqual([{ id: "k0", name: "loop2" }]);
    const face = docToJson({ ...normalizeDoc({ faces: [{ id: "k0", name: "face3", holes: ["k1", 4] }, { id: "k2", name: "second", holes: [] }] }), loops: [{ id: "k0", name: "loop1" }], loop_next: 2 }) as unknown as Record<string, unknown>;
    expect(face.faces).toEqual([{ id: "k0", name: "face3", holes: ["k1"] }]); // only well-formed faces, holes by profile id
    expect(face.face_next).toBe(4); // above the highest number in use
    expect("loops" in face || "loop_next" in face || "profile" in face || "inner" in face).toBe(false);
    expect(normalizeDoc(face)).toEqual(normalizeDoc({ faces: face.faces }));
    expect(normalizeDoc(sent)).toEqual(wire);
  });
  it("writes solved coordinates and circle radii back into the seeds", () => {
    const doc = addCircle(rectangle(), { x: 20, y: 10 }, { x: 23, y: 10 }, opts)!.doc;
    const next = applySolved(doc, result({ points: { p2: [41.00001, 0] }, entities: { c1: { radius: 4.25 } } }));
    expect(next.points.find((p) => p.id === "p2")!.x).toBe(41);
    expect(next.entities.find((e) => e.id === "c1")!.radius).toBe(4.25);
    expect(next.points.find((p) => p.id === "p1")).toEqual(doc.points.find((p) => p.id === "p1"));
  });
});

describe("drag: the temporary fix", () => {
  const doc = rectangle();
  it("moves the dragged points and holds each with a temporary fix, never touching the original", () => {
    const eff = dragDoc(doc, { p3: [45, 22] });
    expect(eff.points.find((p) => p.id === "p3")).toMatchObject({ x: 45, y: 22 });
    const temp = eff.constraints.filter((c) => c.kind === "fix");
    expect(temp).toEqual([{ id: "tmp1", kind: "fix", targets: ["p3"] }]);
    expect(doc.constraints.some((c) => c.kind === "fix")).toBe(false);
    expect(stripTemp(eff).constraints).toEqual(doc.constraints);
    const ids = eff.constraints.map((c) => c.id);
    expect(new Set(ids).size).toBe(ids.length);
  });
  it("one temporary fix per point of a dragged line", () => {
    expect(dragPoints(doc, "l1")).toEqual(["p1", "p2"]);
    expect(dragPoints(doc, "p4")).toEqual(["p4"]);
    expect(dragPoints(doc, "zzz")).toEqual([]);
    const eff = dragDoc(doc, { p1: [1, 1], p2: [41, 1] });
    expect(eff.constraints.filter((c) => c.id.startsWith("tmp")).map((c) => c.id)).toEqual(["tmp1", "tmp2"]);
  });
  it("knows which points are fixed (they are not dragged)", () => {
    const fixed = addConstraint(doc, { kind: "fix", targets: ["p1"] });
    expect(isFixed(fixed, "p1")).toBe(true);
    expect(isFixed(fixed, "p2")).toBe(false);
  });
  it("drops only temporary constraints a person did not add", () => {
    const eff = dragDoc(addConstraint(doc, { kind: "fix", targets: ["p1"] }), { p3: [1, 1] });
    expect(stripTemp(eff).constraints.some((c) => c.kind === "fix" && c.targets[0] === "p1")).toBe(true);
    expect(stripTemp(eff).constraints.some((c) => c.id === "tmp1")).toBe(false);
  });
});

describe("LatestSolver", () => {
  it("keeps one request in flight and answers only the latest of those that queue up", async () => {
    const calls: number[] = [];
    let release: (() => void) | null = null;
    const solver = new LatestSolver(async (doc) => {
      calls.push(doc.face_next ?? 0);
      await new Promise<void>((resolve) => {
        release = resolve;
      });
      return result({ dof: doc.face_next ?? 0 });
    });
    const first = solver.request({ ...emptyDoc(), face_next: 1 });
    const second = solver.request({ ...emptyDoc(), face_next: 2 });
    const third = solver.request({ ...emptyDoc(), face_next: 3 });
    expect(calls).toEqual([1]);
    release!();
    expect((await first)!.dof).toBe(1);
    expect(await second).toBeNull();
    await Promise.resolve();
    await new Promise((r) => setTimeout(r, 0));
    release!();
    expect((await third)!.dof).toBe(3);
    expect(calls).toEqual([1, 3]);
  });
  it("turns a failing fetch into null", async () => {
    const solver = new LatestSolver(async () => {
      throw new Error("down");
    });
    expect(await solver.request(emptyDoc())).toBeNull();
  });
});
