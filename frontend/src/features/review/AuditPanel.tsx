// Random audit: label a uniformly random sample of answers to get an honest accuracy estimate.
// Leave-one-out on hand-picked labels (often whole clusters) is optimistic; a random sample is not.
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Shuffle } from "lucide-react";
import { useEffect, useMemo, useRef, useState } from "react";

import { Badge, Button, EmptyState, ErrorState, Input, Kbd, LabelChip, LoadingBlock, ProgressBar, cx } from "@/components/ui";
import { useToast } from "@/components/ui/toast";
import { useAnnotate } from "@/hooks/queries";
import { api, errorMessage } from "@/services/api";
import type { HoldoutReport, Label } from "@/types/api";

interface AuditItem {
  answer_id: string;
  text: string;
  language: string;
  source_type: string;
  source_model: string | null;
  consensus_label: Label | null;
  my_label: Label | null;
}
export interface AuditReport extends HoldoutReport {
  sample_size: number;
  population: number;
  labelled: number;
  accuracy_ci95: [number, number] | null;
  accuracy_all_ci95: [number, number] | null;
  method: string;
}
interface AuditState {
  sample: { id: string; size: number; population: number; seed: number; created_at: string } | null;
  items: AuditItem[];
  labelled: number;
  report: AuditReport | null;
}

const pct = (v: number | null | undefined) => (v === null || v === undefined ? "—" : `${(v * 100).toFixed(1)}%`);
const ci = (c: [number, number] | null | undefined) => (c ? `${pct(c[0])} – ${pct(c[1])}` : "—");

export function AuditPanel({ pid, questionId, canAnnotate }: { pid: string; questionId: string; canAnnotate: boolean }) {
  const qc = useQueryClient();
  const toast = useToast();
  const key = ["project", pid, "review", "audit", questionId];
  const state = useQuery({ queryKey: key, queryFn: () => api.get<AuditState>(`/projects/${pid}/questions/${questionId}/audit-samples/latest`) });
  const [size, setSize] = useState("30");
  const draw = useMutation({
    mutationFn: () => api.post<AuditState>(`/projects/${pid}/questions/${questionId}/audit-samples`, { size: Number(size) }),
    onSuccess: (data) => {
      qc.setQueryData(key, data);
      toast({ message: `Drew ${data.sample?.size} random answers out of ${data.sample?.population} unlabelled`, tone: "info" });
    },
    onError: (e) => toast({ message: errorMessage(e), tone: "error" }),
  });
  const annotate = useAnnotate(pid);
  const items = state.data?.items ?? [];
  const firstOpen = useMemo(() => items.findIndex((i) => !i.consensus_label && !i.my_label), [items]);
  const [cursor, setCursor] = useState(0);
  useEffect(() => setCursor(Math.max(0, firstOpen)), [state.data?.sample?.id]); // eslint-disable-line react-hooks/exhaustive-deps
  const current = items[cursor];

  const label = (l: Label) => {
    if (!current || !canAnnotate) return;
    annotate.mutate(
      { answer_ids: [current.answer_id], label: l },
      {
        onSuccess: () => {
          qc.setQueryData<AuditState>(key, (s) => s && { ...s, items: s.items.map((i) => (i.answer_id === current.answer_id ? { ...i, my_label: l, consensus_label: l } : i)) });
          setCursor((c) => Math.min(items.length - 1, c + 1));
          // the evaluation re-runs after each label; refresh the estimate shortly after
          setTimeout(() => qc.invalidateQueries({ queryKey: key }), 2500);
        },
        onError: (e) => toast({ message: errorMessage(e), tone: "error" }),
      },
    );
  };
  const labelRef = useRef(label);
  labelRef.current = label;
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const t = e.target as HTMLElement | null;
      if (t && (t.tagName === "INPUT" || t.tagName === "TEXTAREA" || t.tagName === "SELECT")) return;
      if (e.ctrlKey || e.metaKey || e.altKey) return;
      const k = e.key.toLowerCase();
      if (k === "1" || k === "o") labelRef.current("OK");
      else if (k === "2" || k === "b") labelRef.current("BAD");
      else if (k === "3" || k === "u") labelRef.current("UNSURE");
      else if (k === "arrowright" || k === "s") setCursor((c) => Math.min(items.length - 1, c + 1));
      else if (k === "arrowleft") setCursor((c) => Math.max(0, c - 1));
      else return;
      e.preventDefault();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [items.length]);

  if (state.isLoading) return <LoadingBlock label="Loading audit sample" />;
  if (state.error) return <ErrorState error={state.error} retry={state.refetch} />;

  const report = state.data?.report;
  const sample = state.data?.sample;
  const labelled = state.data?.labelled ?? 0;

  return (
    <div className="grid min-h-0 flex-1 grid-cols-[340px_1fr]">
      <aside className="scroll-thin flex min-h-0 flex-col overflow-y-auto border-r border-line bg-surface">
        <div className="space-y-3 border-b-2 border-ink p-4">
          <div className="label">Random audit sample</div>
          {sample ? (
            <>
              <div className="flex items-baseline gap-2">
                <span className="tabular font-mono text-[26px] leading-none font-semibold">{labelled}</span>
                <span className="font-mono text-[12px] text-muted">/ {sample.size} labelled</span>
              </div>
              <ProgressBar value={labelled / sample.size} tone="ok" />
              <div className="text-[11.5px] text-muted">
                Drawn {new Date(sample.created_at).toLocaleString()} from {sample.population} answers that had no human label. Seed {sample.seed}.
              </div>
            </>
          ) : (
            <p className="text-[12.5px] text-muted">No sample yet. Draw one to measure how accurate the predictions really are on answers nobody picked.</p>
          )}
          {canAnnotate && (
            <div className="flex items-center gap-2">
              <label className="flex items-center gap-2">
                <span className="label">Size</span>
                <Input type="number" min={5} max={500} value={size} onChange={(e) => setSize(e.target.value)} className="h-7 w-20" />
              </label>
              <Button size="sm" variant={sample ? "secondary" : "primary"} icon={<Shuffle className="size-3.5" />} loading={draw.isPending} onClick={() => draw.mutate()}>
                {sample ? "Draw new" : "Draw sample"}
              </Button>
            </div>
          )}
        </div>
        <ol className="divide-y divide-line">
          {items.map((it, i) => (
            <li key={it.answer_id}>
              <button onClick={() => setCursor(i)} className={cx("flex w-full gap-3 px-4 py-2 text-left", i === cursor ? "bg-ink text-on-ink [&_*]:text-on-ink" : "hover:bg-surface-2")}>
                <span className="tabular w-7 shrink-0 font-mono text-[10.5px] text-muted">{String(i + 1).padStart(3, "0")}</span>
                <span className="line-clamp-2 flex-1 text-[12.5px]">{it.text}</span>
                <LabelChip label={it.consensus_label} />
              </button>
            </li>
          ))}
        </ol>
      </aside>

      <div className="scroll-thin min-h-0 overflow-y-auto p-6">
        <div className="mx-auto max-w-3xl space-y-6">
          <EstimateBlock report={report} labelled={labelled} />
          {!sample ? (
            <EmptyState title="Draw a random sample to start" />
          ) : current ? (
            <section className="border border-line border-t-2 border-t-ink">
              <div className="flex items-center justify-between border-b border-line px-4 py-2">
                <span className="label">
                  Audit answer {cursor + 1} of {items.length}
                </span>
                <span className="font-mono text-[11px] text-muted">
                  {current.language} · {current.source_type}
                  {current.source_model ? ` · ${current.source_model}` : ""}
                </span>
              </div>
              <p className="px-4 py-5 text-[19px] leading-snug">{current.text}</p>
              <div className="grid grid-cols-3 gap-2 border-t border-line p-4">
                <Button variant="ok" size="md" disabled={!canAnnotate} onClick={() => label("OK")}>
                  1 · OK
                </Button>
                <Button variant="bad" size="md" disabled={!canAnnotate} onClick={() => label("BAD")}>
                  2 · BAD
                </Button>
                <Button variant="unsure" size="md" disabled={!canAnnotate} onClick={() => label("UNSURE")}>
                  3 · Unsure
                </Button>
              </div>
              <div className="flex flex-wrap gap-4 border-t border-line px-4 py-2 font-mono text-[10.5px] text-muted">
                <span>
                  <Kbd>←</Kbd> previous
                </span>
                <span>
                  <Kbd>S</Kbd> skip
                </span>
                <span className="ml-auto">current label: {current.consensus_label ?? "none"}</span>
              </div>
            </section>
          ) : null}
        </div>
      </div>
    </div>
  );
}

function EstimateBlock({ report, labelled }: { report: AuditReport | null | undefined; labelled: number }) {
  return (
    <section className="border border-line border-t-2 border-t-ink">
      <div className="flex items-center justify-between border-b border-line px-4 py-2">
        <span className="label !text-fg">Honest accuracy estimate</span>
        <Badge>random sample · whole sample hidden from the model</Badge>
      </div>
      {!report || report.evaluated === 0 ? (
        <p className="px-4 py-4 text-[12.5px] text-muted">
          {labelled === 0
            ? "Label the sampled answers. After each label the evaluation re-runs and this estimate updates."
            : "Waiting for the evaluation to finish…"}
        </p>
      ) : (
        <div className="grid grid-cols-3 gap-4 px-4 py-4">
          <div>
            <div className="tabular font-mono text-[26px] leading-8 font-semibold">{pct(report.accuracy_all)}</div>
            <div className="label">Accuracy, uncertain = wrong</div>
            <div className="mt-1 font-mono text-[11px] text-muted">95% CI {ci(report.accuracy_all_ci95)}</div>
            <div className="text-[11px] text-muted">over {report.evaluated} labelled audit answers</div>
          </div>
          <div>
            <div className="tabular font-mono text-[26px] leading-8 font-semibold">{pct(report.accuracy)}</div>
            <div className="label">Accuracy when it commits</div>
            <div className="mt-1 font-mono text-[11px] text-muted">95% CI {ci(report.accuracy_ci95)}</div>
            <div className="text-[11px] text-muted">over {report.covered} answers it predicted</div>
          </div>
          <div>
            <div className="tabular font-mono text-[26px] leading-8 font-semibold">{pct(report.coverage)}</div>
            <div className="label">Coverage</div>
            <div className="mt-1 text-[11px] text-muted">
              {report.covered} predicted / {report.evaluated} audited; {report.uncertain} left uncertain
            </div>
          </div>
          <p className="col-span-3 text-[11.5px] text-muted">
            Unlike leave-one-out on labels you chose yourself (often whole clusters, the easy cases), these answers were picked at random from the unlabelled ones, so this is what to
            expect on the rest of the data. Wide interval? Label more of the sample.
          </p>
        </div>
      )}
    </section>
  );
}
