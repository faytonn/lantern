import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Download, Play } from "lucide-react";
import { useEffect, useRef, useState } from "react";

import { Badge, Button, Dialog, EmptyState, ErrorState, Field, Input, LabelChip, LoadingBlock, Section, Select, cx } from "@/components/ui";
import { useToast } from "@/components/ui/toast";
import { keys, useEmbeddingModels } from "@/hooks/queries";
import { api, errorMessage } from "@/services/api";
import type { EvaluationRun, Job, Page, ValidationStatus } from "@/types/api";

import { reasonText } from "../explorer/Inspector";
import { int, num, pct, when } from "./format";

interface Defaults {
  algorithm: string;
  parameters: Record<string, number | string>;
}
interface ResultRow {
  answer_id: string;
  text: string;
  predicted_label: "OK" | "BAD" | null;
  confidence: number;
  support_ok: number;
  support_bad: number;
  is_conflicting: boolean;
  reason: string;
  validation_status: ValidationStatus;
}

const ACTIVE = new Set(["pending", "running"]);

export function paramSummary(p: Record<string, number | string>): string {
  const bits: string[] = [];
  if (p.k !== undefined) bits.push(`k=${p.k}`);
  if (p.similarity_threshold !== undefined) bits.push(`sim≥${p.similarity_threshold}`);
  if (p.confidence_threshold !== undefined) bits.push(`conf≥${p.confidence_threshold}`);
  if (p.min_examples !== undefined) bits.push(`min=${p.min_examples}`);
  if (p.holdout !== undefined) bits.push(`holdout ${p.holdout}`);
  return bits.join(" · ") || "—";
}

export function RunsSection({ pid, questionId, questionLabel, canRun }: { pid: string; questionId: string | undefined; questionLabel: string; canRun: boolean }) {
  const qc = useQueryClient();
  const [dialog, setDialog] = useState(false);
  const [selectedRun, setSelectedRun] = useState<string | null>(null);

  const runs = useQuery({
    queryKey: keys.runs(pid, questionId),
    queryFn: () => api.get<EvaluationRun[]>(`/projects/${pid}/evaluations`, { question_id: questionId, limit: 100 }),
    enabled: !!questionId,
    refetchInterval: (q) => (q.state.data?.some((r) => ACTIVE.has(r.status)) ? 1500 : false),
  });

  // When a running evaluation finishes, refresh the dashboard numbers that depend on it.
  const wasActive = useRef(false);
  const active = runs.data?.some((r) => ACTIVE.has(r.status)) ?? false;
  useEffect(() => {
    if (wasActive.current && !active) {
      qc.invalidateQueries({ queryKey: ["project", pid, "overview"] });
      qc.invalidateQueries({ queryKey: ["project", pid, "review"] });
    }
    wasActive.current = active;
  }, [active, qc, pid]);

  const detail = runs.data?.find((r) => r.id === selectedRun) ?? null;

  return (
    <Section
      title={`Evaluation runs · ${questionLabel}`}
      actions={
        <Button size="xs" variant="primary" icon={<Play className="size-3" />} disabled={!canRun || !questionId} onClick={() => setDialog(true)} title={canRun ? "Start a kNN evaluation run" : "Viewers cannot start runs"}>
          Run evaluation
        </Button>
      }
      bodyClassName="p-0"
    >
      {!questionId ? (
        <EmptyState title="No question selected" />
      ) : runs.isLoading ? (
        <LoadingBlock />
      ) : runs.isError ? (
        <ErrorState error={runs.error} retry={() => runs.refetch()} />
      ) : !runs.data?.length ? (
        <EmptyState title="No evaluation runs for this question yet">Runs start automatically after annotating, or start one manually. A run needs some OK/BAD labelled answers and embeddings.</EmptyState>
      ) : (
        <div className="overflow-x-auto">
          <table className="w-full text-[12px]">
            <thead className="text-left text-[11px] text-faint">
              <tr className="border-b border-line">
                {["Created", "Trigger", "Status", "Parameters", "Refs OK / BAD", "Holdout accuracy", "Holdout coverage"].map((h) => (
                  <th key={h} className="px-3 py-1.5 font-medium whitespace-nowrap">
                    {h}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {runs.data.map((r) => {
                const h = r.metrics.holdout;
                return (
                  <tr key={r.id} onClick={() => setSelectedRun(r.id === selectedRun ? null : r.id)} className={cx("cursor-pointer border-b border-line hover:bg-surface-2", r.id === selectedRun && "bg-accent-soft")}>
                    <td className="px-3 py-1.5 whitespace-nowrap">{when(r.created_at)}</td>
                    <td className="px-3 py-1.5">{r.trigger}</td>
                    <td className="px-3 py-1.5">
                      <Badge tone={r.status === "completed" ? "ok" : r.status === "failed" ? "bad" : "neutral"}>{r.status}</Badge>
                    </td>
                    <td className="px-3 py-1.5 font-mono text-[11px] text-muted" title={JSON.stringify(r.parameters)}>
                      {paramSummary(r.parameters)}
                    </td>
                    <td className="tabular px-3 py-1.5 font-mono">
                      {int(r.metrics.references_ok)} / {int(r.metrics.references_bad)}
                    </td>
                    <td className="tabular px-3 py-1.5 font-mono" title={h ? `over ${h.covered} covered of ${h.evaluated} held out` : undefined}>
                      {num(h?.accuracy)}
                      {h && <span className="text-faint"> /{int(h.covered)}</span>}
                    </td>
                    <td className="tabular px-3 py-1.5 font-mono" title={h ? `${h.covered} covered of ${h.evaluated} held out` : undefined}>
                      {pct(h?.coverage)}
                      {h && <span className="text-faint"> /{int(h.evaluated)}</span>}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
      {detail && <RunDetail pid={pid} run={detail} />}
      {questionId && <RunDialog open={dialog} onOpenChange={setDialog} pid={pid} questionId={questionId} onStarted={() => qc.invalidateQueries({ queryKey: ["project", pid, "runs"] })} />}
    </Section>
  );
}

function RunDetail({ pid, run }: { pid: string; run: EvaluationRun }) {
  const toast = useToast();
  const [status, setStatus] = useState("");
  const [page, setPage] = useState(1);
  const m = run.metrics;
  const results = useQuery({
    queryKey: ["project", pid, "runs", "results", run.id, status, page],
    queryFn: () => api.get<Page<ResultRow>>(`/projects/${pid}/evaluations/${run.id}/results`, { validation_status: status, page, page_size: 25 }),
  });
  const exportRun = (format: "csv" | "json") => api.download(`/projects/${pid}/exports/evaluation`, { run_id: run.id, format }).catch((e) => toast({ message: errorMessage(e), tone: "error" }));
  const pages = results.data ? Math.max(1, Math.ceil(results.data.total / results.data.page_size)) : 1;

  return (
    <div className="border-t border-line p-3">
      <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
        <div className="text-[12.5px] font-medium">
          Run {when(run.created_at)} <span className="font-normal text-muted">· {run.embedding_model} · {run.algorithm}</span>
        </div>
        <div className="flex gap-1.5">
          <Button size="xs" icon={<Download className="size-3" />} onClick={() => exportRun("csv")}>
            CSV
          </Button>
          <Button size="xs" icon={<Download className="size-3" />} onClick={() => exportRun("json")}>
            JSON
          </Button>
        </div>
      </div>
      <div className="mb-2 grid grid-cols-2 gap-x-4 gap-y-0.5 text-[12px] sm:grid-cols-4">
        <KV k="answers in question" v={int(m.answers_total)} />
        <KV k="embedded" v={`${int(m.answers_embedded)} of ${int(m.answers_total)}`} />
        <KV k="references (OK/BAD)" v={`${int(m.references)} (${int(m.references_ok)}/${int(m.references_bad)})`} />
        <KV k="predicted OK / BAD" v={`${int(m.predicted_ok)} / ${int(m.predicted_bad)}`} />
        <KV k="excluded from holdout" v={int(m.excluded_from_holdout)} />
        {m.status_counts && Object.entries(m.status_counts).map(([k, v]) => <KV key={k} k={k.replace(/_/g, " ")} v={int(v)} />)}
      </div>
      <div className="mb-1.5 flex items-center gap-2">
        <span className="text-[12px] text-muted">Per-answer results</span>
        <Select
          className="h-7 w-44"
          value={status}
          onChange={(e) => {
            setStatus(e.target.value);
            setPage(1);
          }}
        >
          <option value="">all statuses</option>
          {["human_verified", "human_conflict", "predicted", "uncertain", "unannotated"].map((s) => (
            <option key={s} value={s}>
              {s.replace(/_/g, " ")}
            </option>
          ))}
        </Select>
        <span className="tabular ml-auto text-[11.5px] text-faint">{results.data ? `${int(results.data.total)} results` : ""}</span>
      </div>
      {results.isLoading ? (
        <LoadingBlock />
      ) : results.isError ? (
        <ErrorState error={results.error} retry={() => results.refetch()} />
      ) : !results.data?.items.length ? (
        <EmptyState title="No results for this filter" />
      ) : (
        <>
          <ul className="divide-y divide-line rounded-md border border-line">
            {results.data.items.map((r) => (
              <li key={r.answer_id} className="flex gap-2 px-2.5 py-1.5 text-[12px]">
                <div className="w-24 shrink-0">
                  <LabelChip label={r.predicted_label} predicted />
                  <div className="tabular mt-0.5 font-mono text-[11px] text-muted">conf {num(r.confidence)}</div>
                </div>
                <div className="min-w-0 flex-1">
                  <div className="line-clamp-2">{r.text}</div>
                  <div className="mt-0.5 text-[11px] text-faint">
                    {r.validation_status.replace(/_/g, " ")} · {reasonText(r.reason)} · votes OK {num(r.support_ok)} / BAD {num(r.support_bad)}
                    {r.is_conflicting && " · conflicting"}
                  </div>
                </div>
              </li>
            ))}
          </ul>
          <div className="mt-2 flex items-center justify-end gap-2 text-[12px] text-muted">
            <Button size="xs" disabled={page <= 1} onClick={() => setPage(page - 1)}>
              Prev
            </Button>
            <span className="tabular">
              {page} / {pages}
            </span>
            <Button size="xs" disabled={page >= pages} onClick={() => setPage(page + 1)}>
              Next
            </Button>
          </div>
        </>
      )}
    </div>
  );
}

function KV({ k, v }: { k: string; v: string }) {
  return (
    <div className="flex justify-between gap-2 border-b border-line/60 py-0.5">
      <span className="text-muted">{k}</span>
      <span className="tabular font-mono">{v}</span>
    </div>
  );
}

const PARAM_HINTS: { key: string; label: string; hint: string; step?: string }[] = [
  { key: "k", label: "k", hint: "Neighbours that vote (1-200)." },
  { key: "similarity_threshold", label: "Similarity threshold", hint: "Minimum cosine similarity for a neighbour to vote (0-1).", step: "0.05" },
  { key: "confidence_threshold", label: "Confidence threshold", hint: "Below it the prediction is reported as uncertain (0-1).", step: "0.05" },
  { key: "min_examples", label: "Min examples", hint: "Fewest labelled neighbours needed before predicting." },
  { key: "conflict_share", label: "Conflict share", hint: "Minority vote share that marks a neighbourhood as conflicting (0-1).", step: "0.05" },
  { key: "weight_power", label: "Weight power", hint: "Exponent applied to similarity when weighting votes.", step: "0.5" },
  { key: "prior", label: "Prior", hint: "Smoothing added to each class vote.", step: "0.5" },
  { key: "seed", label: "Seed", hint: "Random seed for the holdout split." },
];

function RunDialog({ open, onOpenChange, pid, questionId, onStarted }: { open: boolean; onOpenChange: (o: boolean) => void; pid: string; questionId: string; onStarted: () => void }) {
  const toast = useToast();
  const defaults = useQuery({ queryKey: ["evaluation-defaults"], queryFn: () => api.get<Defaults>("/evaluation/defaults"), staleTime: Infinity });
  const models = useEmbeddingModels();
  const [values, setValues] = useState<Record<string, string>>({});
  const [model, setModel] = useState("");
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (open && defaults.data) {
      setValues(Object.fromEntries(Object.entries(defaults.data.parameters).map(([k, v]) => [k, String(v)])));
      setError(null);
    }
  }, [open, defaults.data]);

  const start = useMutation({
    mutationFn: () => {
      const parameters: Record<string, number | string> = {};
      for (const [k, v] of Object.entries(values)) {
        if (k === "holdout") parameters[k] = v.trim() === "loo" ? "loo" : Number(v);
        else parameters[k] = Number(v);
      }
      return api.post<Job>(`/projects/${pid}/evaluations`, { question_id: questionId, embedding_model: model || undefined, parameters });
    },
    onSuccess: () => {
      toast({ message: "Evaluation started", tone: "ok" });
      onStarted();
      onOpenChange(false);
    },
    onError: (e) => setError(errorMessage(e)),
  });

  return (
    <Dialog
      open={open}
      onOpenChange={onOpenChange}
      title="Run evaluation"
      description="kNN over labelled answers, scored by holdout. Defaults come from the server."
      width="max-w-xl"
      footer={
        <>
          <Button onClick={() => onOpenChange(false)}>Cancel</Button>
          <Button variant="primary" loading={start.isPending} disabled={!defaults.data} onClick={() => start.mutate()}>
            Start run
          </Button>
        </>
      }
    >
      {defaults.isLoading ? (
        <LoadingBlock />
      ) : defaults.isError ? (
        <ErrorState error={defaults.error} retry={() => defaults.refetch()} />
      ) : (
        <div className="grid grid-cols-2 gap-3">
          {PARAM_HINTS.map((p) => (
            <Field key={p.key} label={p.label} hint={p.hint}>
              <Input type="number" step={p.step ?? "1"} value={values[p.key] ?? ""} onChange={(e) => setValues({ ...values, [p.key]: e.target.value })} />
            </Field>
          ))}
          <Field label="Holdout" hint={'"loo" = leave-one-out over manual labels, or a fraction (0-1) for a seeded split.'}>
            <Input value={values.holdout ?? ""} onChange={(e) => setValues({ ...values, holdout: e.target.value })} />
          </Field>
          <Field label="Embedding model" hint="Blank keeps this question's latest model or the default.">
            <Select value={model} onChange={(e) => setModel(e.target.value)}>
              <option value="">(latest / default)</option>
              {models.data?.map((m) => (
                <option key={m.name} value={m.name}>
                  {m.name}
                </option>
              ))}
            </Select>
          </Field>
          {error && <div className="col-span-2 text-[12px] text-bad">{error}</div>}
        </div>
      )}
    </Dialog>
  );
}
