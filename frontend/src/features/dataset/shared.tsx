import type { QueryClient } from "@tanstack/react-query";
import type { ReactNode } from "react";

export const th = "label px-2 py-2 text-left whitespace-nowrap";
export const td = "px-2 py-1.5 align-top";

/** Everything that depends on the set of questions / answers. */
export function invalidateData(qc: QueryClient, pid: string) {
  for (const k of ["questions", "dataset-stats", "answers", "embeddings", "groups", "relations", "imports", "overview", "annotation-state"]) {
    qc.invalidateQueries({ queryKey: ["project", pid, k] });
  }
  qc.invalidateQueries({ queryKey: ["project", pid] , exact: true });
  qc.invalidateQueries({ queryKey: ["projects"] });
}

export function fmtDate(iso: string | null | undefined): string {
  if (!iso) return "—";
  const d = new Date(iso);
  return Number.isNaN(d.getTime()) ? iso : d.toLocaleString(undefined, { dateStyle: "short", timeStyle: "short" });
}

export function fmtNum(n: number | null | undefined, digits = 0): string {
  if (n === null || n === undefined) return "—";
  return n.toLocaleString(undefined, { maximumFractionDigits: digits });
}

/** Inline horizontal bar rows: label, bar scaled to the largest value, count. */
export function BarRows({ data, limit = 6, empty = "none" }: { data: Record<string, number>; limit?: number; empty?: ReactNode }) {
  const rows = Object.entries(data).sort((a, b) => b[1] - a[1]);
  if (!rows.length) return <div className="text-[12px] text-faint">{empty}</div>;
  const max = rows[0][1] || 1;
  const total = rows.reduce((s, r) => s + r[1], 0);
  const shown = rows.slice(0, limit);
  return (
    <div className="flex flex-col gap-1">
      {shown.map(([k, v]) => (
        <div key={k} className="grid grid-cols-[minmax(0,7rem)_1fr_auto] items-center gap-2 text-[12px]" title={`${k}: ${v} of ${total}`}>
          <span className="truncate text-muted">{k}</span>
          <span className="h-1.5 bg-surface-3">
            <span className="block h-full bg-ink" style={{ width: `${(v / max) * 100}%` }} />
          </span>
          <span className="tabular font-mono text-[11.5px]">{v.toLocaleString()}</span>
        </div>
      ))}
      {rows.length > limit && <div className="text-[11px] text-faint">+{rows.length - limit} more</div>}
    </div>
  );
}
