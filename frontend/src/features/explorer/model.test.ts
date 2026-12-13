import { describe, expect, it } from "vitest";

import { applySelection, buildRecords, pointsInPolygon, pointsInRect, textMatches, visibleMask, emptyFilters } from "./model";
import type { AnnotationState, Predictions, ProjectionPoints } from "@/types/api";

const points: ProjectionPoints = {
  projection_set_id: "p",
  answer_ids: ["a", "b", "c", "d"],
  x: [0, 1, 2, 3],
  y: [0, 1, 2, 3],
  cluster: [0, 0, 1, null],
  question_index: [0, 0, 0, 0],
  question_ids: ["q"],
  language: ["en", "en", "cs", "en"],
  source_type: ["human", "llm", "human", "human"],
  source_model: [null, "m", null, null],
  text: ["Burning fossil fuels", "CO2 traps heat", "ozonová díra", "I like pizza"],
  is_duplicate: [false, false, false, true],
  placed_later: [false, false, false, false],
  dataset_index: [0, 0, 1, 1],
  datasets: [{ id: "i1", name: "survey" }, { id: null, name: "Entered manually" }],
};

const state: AnnotationState = {
  answer_ids: ["a", "b", "c", "d"],
  consensus_label: ["OK", null, null, null],
  consensus_status: ["single", "none", "conflict", "none"],
  my_label: ["OK", null, "BAD", null],
  annotator_count: [1, 0, 2, 0],
  annotators: [["u"], [], ["u", "v"], []],
};

const predictions: Predictions = {
  evaluation_run_id: "r",
  created_at: null,
  answer_ids: ["a", "b", "c", "d"],
  predicted_label: [null, "OK", null, null],
  confidence: [0.9, 0.85, 0.4, 0.55],
  validation_status: ["human_verified", "predicted", "human_conflict", "uncertain"],
  is_conflicting: [false, false, false, true],
};

describe("buildRecords", () => {
  it("prefers human labels, separates predictions and conflicts", () => {
    const r = buildRecords(points, state, [predictions]);
    expect(r.map((x) => x.status)).toEqual(["ok", "pred_ok", "conflict", "uncertain"]);
    expect(r[1].predicted).toBe("OK");
    expect(r[0].predicted).toBeNull();
    expect(r[3].conflictPrediction).toBe(true);
  });
});

describe("filters and search", () => {
  it("filters by language, status and duplicates", () => {
    const r = buildRecords(points, state, [predictions]);
    const f = emptyFilters();
    f.languages.add("en");
    f.hideDuplicates = true;
    expect(Array.from(visibleMask(points, r, f))).toEqual([1, 1, 0, 0]);
    const g = emptyFilters();
    g.statuses.add("pred_ok");
    expect(Array.from(visibleMask(points, r, g))).toEqual([0, 1, 0, 0]);
  });
  it("filters by dataset", () => {
    const r = buildRecords(points, state, [predictions]);
    const f = emptyFilters();
    f.datasets.add(1);
    expect(Array.from(visibleMask(points, r, f))).toEqual([0, 0, 1, 1]);
  });
  it("matches every search term case-insensitively", () => {
    expect(Array.from(textMatches(points, "fossil BURNING")!)).toEqual([1, 0, 0, 0]);
    expect(textMatches(points, "  ")).toBeNull();
  });
});

describe("geometry and selection", () => {
  const sx = new Float32Array([10, 50, 90, 200]);
  const sy = new Float32Array([10, 50, 90, 200]);
  const all = new Uint8Array([1, 1, 1, 1]);
  it("lasso returns points inside the polygon only", () => {
    const tri: [number, number][] = [[0, 0], [100, 0], [100, 40]];
    expect(pointsInPolygon(sx, sy, tri, all)).toEqual([]); // every point lies above the hypotenuse y = 0.4x
    const square: [number, number][] = [[0, 0], [100, 0], [100, 100], [0, 100]];
    expect(pointsInPolygon(sx, sy, square, all)).toEqual([0, 1, 2]);
    expect(pointsInPolygon(sx, sy, square, new Uint8Array([1, 0, 1, 1]))).toEqual([0, 2]);
  });
  it("rectangle works in any drag direction", () => {
    expect(pointsInRect(sx, sy, 100, 100, 0, 0, all)).toEqual([0, 1, 2]);
  });
  it("selection ops", () => {
    const s = applySelection(new Set([1, 2]), [2, 3], "add");
    expect([...s].sort()).toEqual([1, 2, 3]);
    expect([...applySelection(s, [1], "subtract")].sort()).toEqual([2, 3]);
    expect([...applySelection(s, [9], "replace")]).toEqual([9]);
  });
});
