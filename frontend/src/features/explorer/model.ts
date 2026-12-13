// Pure helpers for the explorer: per-point status, colours, filters, geometry. Unit-tested in model.test.ts.
import { polygonContains, schemeTableau10 } from "d3";

import type { AnnotationState, Label, Predictions, ProjectionPoints } from "@/types/api";

export type PointStatus = "ok" | "bad" | "unsure" | "conflict" | "pred_ok" | "pred_bad" | "uncertain" | "none";
export type ColorBy = "status" | "cluster" | "dataset" | "source" | "language" | "model" | "confidence" | "annotators" | "question";

export const COLOR_BY_LABEL: Record<ColorBy, string> = {
  status: "Annotation status",
  cluster: "Semantic cluster",
  dataset: "Dataset (import)",
  source: "Answer source",
  language: "Language",
  model: "LLM model",
  confidence: "Prediction confidence",
  annotators: "Annotators",
  question: "Question",
};

export interface PointRecord {
  status: PointStatus;
  consensus: Label | null;
  mine: Label | null;
  predicted: Label | null;
  confidence: number | null;
  annotators: number;
  conflictPrediction: boolean;
}

/** Combine annotation state and predictions into one record per projection point (same index order). */
/** With `state.user_label` present (viewing one annotator), that person's labels replace the consensus. */
export function buildRecords(points: ProjectionPoints, state?: AnnotationState, predictions?: Predictions[]): PointRecord[] {
  const single = !!state?.user_label;
  const stateIdx = new Map<string, number>();
  state?.answer_ids.forEach((id, i) => stateIdx.set(id, i));
  const pred = new Map<string, { label: Label | null; conf: number; status: string; conflict: boolean }>();
  for (const p of predictions ?? []) {
    p.answer_ids.forEach((id, i) => pred.set(id, { label: p.predicted_label[i], conf: p.confidence[i], status: p.validation_status[i], conflict: p.is_conflicting[i] }));
  }
  return points.answer_ids.map((id) => {
    const si = stateIdx.get(id);
    const consensus = si !== undefined ? (single ? state!.user_label![si] : state!.consensus_label[si]) : null;
    const cstatus = si !== undefined && !single ? state!.consensus_status[si] : "none";
    const p = pred.get(id);
    let status: PointStatus = "none";
    if (cstatus === "conflict") status = "conflict";
    else if (consensus === "OK") status = "ok";
    else if (consensus === "BAD") status = "bad";
    else if (consensus === "UNSURE") status = "unsure";
    else if (p?.status === "predicted" && p.label === "OK") status = "pred_ok";
    else if (p?.status === "predicted" && p.label === "BAD") status = "pred_bad";
    else if (p?.status === "uncertain") status = "uncertain";
    return {
      status,
      consensus,
      mine: si !== undefined ? state!.my_label[si] : null,
      predicted: p?.status === "predicted" ? p.label : null,
      confidence: p && (p.status === "predicted" || p.status === "uncertain") ? p.conf : null,
      annotators: si !== undefined ? state!.annotator_count[si] : 0,
      conflictPrediction: !!p?.conflict,
    };
  });
}

export interface Palette {
  ok: string;
  bad: string;
  unsure: string;
  unlabelled: string;
  selected: string;
  canvas: string;
  grid: string;
  ink: string;
  text: string;
  faint: string;
}

export function readPalette(): Palette {
  const css = getComputedStyle(document.documentElement);
  const v = (name: string) => css.getPropertyValue(name).trim() || "#888";
  return {
    ok: v("--ok"),
    bad: v("--bad"),
    unsure: v("--unsure"),
    unlabelled: v("--unlabelled"),
    selected: v("--selected"),
    canvas: v("--canvas"),
    grid: v("--grid"),
    ink: v("--ink"),
    text: v("--text"),
    faint: v("--text-faint"),
  };
}

const CATEGORICAL = [...schemeTableau10, "#8dd3c7", "#bebada", "#fb8072", "#80b1d3", "#fdb462", "#b3de69", "#fccde5", "#bc80bd"];

export function categoryColor(index: number): string {
  return CATEGORICAL[((index % CATEGORICAL.length) + CATEGORICAL.length) % CATEGORICAL.length];
}

/** Fill colour and whether the point is drawn as a machine prediction (hollow ring + light fill). */
export interface PointStyle {
  fill: string;
  ring: string | null;
  predicted: boolean;
}

export function statusStyle(status: PointStatus, pal: Palette): PointStyle {
  switch (status) {
    case "ok":
      return { fill: pal.ok, ring: null, predicted: false };
    case "bad":
      return { fill: pal.bad, ring: null, predicted: false };
    case "unsure":
      return { fill: pal.unsure, ring: null, predicted: false };
    case "conflict":
      return { fill: pal.unsure, ring: pal.bad, predicted: false };
    case "pred_ok":
      return { fill: pal.ok, ring: pal.ok, predicted: true };
    case "pred_bad":
      return { fill: pal.bad, ring: pal.bad, predicted: true };
    case "uncertain":
      return { fill: pal.unlabelled, ring: pal.unsure, predicted: true };
    default:
      return { fill: pal.unlabelled, ring: null, predicted: false };
  }
}

/** Distinct values of a categorical attribute in first-seen order, used for legend + colour index. */
export function categories(values: (string | null)[]): string[] {
  return [...new Set(values.map((v) => v ?? "—"))];
}

export function confidenceColor(conf: number | null, pal: Palette): string {
  if (conf === null) return pal.unlabelled;
  // 0.5 (coin flip) -> amber, 1.0 -> accent-blue; perceptually ordered two-stop ramp
  const t = Math.max(0, Math.min(1, (conf - 0.5) / 0.5));
  const a = [240, 160, 32];
  const b = [76, 82, 224];
  const c = a.map((x, i) => Math.round(x + (b[i] - x) * t));
  return `rgb(${c[0]},${c[1]},${c[2]})`;
}

export interface Filters {
  languages: Set<string>; // empty = all
  sources: Set<string>;
  statuses: Set<PointStatus>;
  clusters: Set<number>;
  datasets: Set<number>; // indices into points.datasets
  hideDuplicates: boolean;
}

export const emptyFilters = (): Filters => ({ languages: new Set(), sources: new Set(), statuses: new Set(), clusters: new Set(), datasets: new Set(), hideDuplicates: false });

export function visibleMask(points: ProjectionPoints, records: PointRecord[], f: Filters): Uint8Array {
  const n = points.answer_ids.length;
  const mask = new Uint8Array(n);
  for (let i = 0; i < n; i++) {
    if (f.languages.size && !f.languages.has(points.language[i])) continue;
    if (f.sources.size && !f.sources.has(points.source_type[i])) continue;
    if (f.statuses.size && !f.statuses.has(records[i]?.status ?? "none")) continue;
    if (f.clusters.size && !f.clusters.has(points.cluster[i] ?? -1)) continue;
    if (f.datasets.size && !f.datasets.has(points.dataset_index?.[i] ?? 0)) continue;
    if (f.hideDuplicates && points.is_duplicate[i]) continue;
    mask[i] = 1;
  }
  return mask;
}

export function textMatches(points: ProjectionPoints, query: string): Uint8Array | null {
  const q = query.trim().toLowerCase();
  if (!q) return null;
  const terms = q.split(/\s+/);
  const out = new Uint8Array(points.text.length);
  points.text.forEach((t, i) => {
    const lower = t.toLowerCase();
    if (terms.every((term) => lower.includes(term))) out[i] = 1;
  });
  return out;
}

/** Indices of points whose screen position lies inside a polygon (lasso). */
export function pointsInPolygon(sx: Float32Array, sy: Float32Array, polygon: [number, number][], visible: Uint8Array): number[] {
  if (polygon.length < 3) return [];
  let minX = Infinity, minY = Infinity, maxX = -Infinity, maxY = -Infinity;
  for (const [x, y] of polygon) {
    minX = Math.min(minX, x); maxX = Math.max(maxX, x);
    minY = Math.min(minY, y); maxY = Math.max(maxY, y);
  }
  const out: number[] = [];
  for (let i = 0; i < sx.length; i++) {
    if (!visible[i]) continue;
    const x = sx[i], y = sy[i];
    if (x < minX || x > maxX || y < minY || y > maxY) continue;
    if (polygonContains(polygon, [x, y])) out.push(i);
  }
  return out;
}

export function pointsInRect(sx: Float32Array, sy: Float32Array, x0: number, y0: number, x1: number, y1: number, visible: Uint8Array): number[] {
  const [ax, bx] = x0 < x1 ? [x0, x1] : [x1, x0];
  const [ay, by] = y0 < y1 ? [y0, y1] : [y1, y0];
  const out: number[] = [];
  for (let i = 0; i < sx.length; i++) if (visible[i] && sx[i] >= ax && sx[i] <= bx && sy[i] >= ay && sy[i] <= by) out.push(i);
  return out;
}

export type SelectOp = "replace" | "add" | "subtract";

export function applySelection(current: Set<number>, indices: number[], op: SelectOp): Set<number> {
  if (op === "replace") return new Set(indices);
  const next = new Set(current);
  for (const i of indices) {
    if (op === "add") next.add(i);
    else next.delete(i);
  }
  return next;
}

export function selectionBreakdown(indices: Iterable<number>, records: PointRecord[]) {
  const counts = { ok: 0, bad: 0, unsure: 0, conflict: 0, pred_ok: 0, pred_bad: 0, uncertain: 0, none: 0 } as Record<PointStatus, number>;
  for (const i of indices) counts[records[i]?.status ?? "none"]++;
  return counts;
}
