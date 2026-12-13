import type { CSSProperties } from "react";

import { cx } from "@/components/ui";
import type { StatusBucket } from "@/types/api";

import { int } from "./format";

type SegKey = Exclude<keyof StatusBucket, "total">;
interface SegDef {
  key: SegKey;
  label: string;
  color: string;
  predicted?: boolean;
}

export const SEGMENTS: SegDef[] = [
  { key: "human_ok", label: "human OK", color: "var(--ok)" },
  { key: "human_bad", label: "human BAD", color: "var(--bad)" },
  { key: "human_unsure", label: "human unsure", color: "var(--unsure)" },
  { key: "human_conflict", label: "human conflict", color: "var(--accent)" },
  { key: "predicted_ok", label: "predicted OK", color: "var(--ok)", predicted: true },
  { key: "predicted_bad", label: "predicted BAD", color: "var(--bad)", predicted: true },
  { key: "uncertain", label: "uncertain", color: "var(--border-strong)" },
  { key: "unannotated", label: "unannotated", color: "var(--surface-3)" },
];

function segStyle(s: SegDef): CSSProperties {
  if (s.predicted) {
    return {
      backgroundColor: `color-mix(in srgb, ${s.color} 40%, var(--surface))`,
      backgroundImage: "repeating-linear-gradient(135deg, transparent 0 3px, var(--surface) 3px 5px)",
    };
  }
  return { backgroundColor: s.color };
}

export function StatusLegend() {
  return (
    <div className="flex flex-wrap gap-x-3 gap-y-1 text-[11.5px] text-muted">
      {SEGMENTS.map((s) => (
        <span key={s.key} className="inline-flex items-center gap-1.5">
          <span className="inline-block h-2.5 w-4 rounded-sm border border-line" style={segStyle(s)} />
          {s.label}
        </span>
      ))}
    </div>
  );
}

export function StatusBar({ bucket }: { bucket: StatusBucket }) {
  const title = SEGMENTS.map((s) => `${s.label}: ${int(bucket[s.key])}`).join("\n") + `\ntotal: ${int(bucket.total)}`;
  return (
    <div className="flex h-3.5 w-full overflow-hidden rounded-sm bg-surface-2" title={title} role="img" aria-label={title.replace(/\n/g, ", ")}>
      {bucket.total > 0 &&
        SEGMENTS.map((s) => {
          const v = bucket[s.key];
          if (!v) return null;
          return <div key={s.key} style={{ ...segStyle(s), width: `${(v / bucket.total) * 100}%` }} />;
        })}
    </div>
  );
}

export function StatusRows({ rows }: { rows: { key: string; label: string; bucket: StatusBucket }[] }) {
  if (rows.length === 0) return <div className="py-2 text-[12px] text-faint">No data in scope.</div>;
  return (
    <div className="space-y-1">
      {rows.map((r) => (
        <div key={r.key} className="grid grid-cols-[minmax(80px,200px)_1fr_auto] items-center gap-2 text-[12px]">
          <div className="truncate" title={r.label}>
            {r.label}
          </div>
          <StatusBar bucket={r.bucket} />
          <div className="tabular w-14 text-right font-mono text-[11px] text-muted" title="answers in this row">
            {int(r.bucket.total)}
          </div>
        </div>
      ))}
    </div>
  );
}

/** Vertical bars from counts. Bars scale to the largest count; heights carry no other information. */
export function MiniBars({ counts, labels, className, tone = "bg-ink", height = 64 }: { counts: number[]; labels: string[]; className?: string; tone?: string; height?: number }) {
  const max = Math.max(1, ...counts);
  return (
    <div className={cx("flex items-end gap-0.5", className)} style={{ height }}>
      {counts.map((c, i) => (
        <div key={i} className="flex h-full min-w-0 flex-1 items-end" title={`${labels[i] ?? ""}: ${int(c)}`}>
          <div className={cx("w-full rounded-t-sm", tone)} style={{ height: `${(c / max) * 100}%`, minHeight: c > 0 ? 1 : 0 }} />
        </div>
      ))}
    </div>
  );
}
