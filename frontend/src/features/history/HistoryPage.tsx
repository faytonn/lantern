import { plainQuestion } from "@/components/QuestionText";
import { useQuery } from "@tanstack/react-query";
import { Download } from "lucide-react";
import { useState } from "react";
import { useOutletContext } from "react-router";

import { Badge, Button, cx, EmptyState, ErrorState, Field, LabelChip, LoadingBlock, Section, Select, Tabs } from "@/components/ui";
import { useToast } from "@/components/ui/toast";
import { useEvaluationRuns, useMembers, useQuestions } from "@/hooks/queries";
import { api, errorMessage } from "@/services/api";
import type { AnnotationEvent, AuditEntry, EvaluationRun, Page, Project, Question } from "@/types/api";

type Tab = "history" | "runs" | "audit" | "exports";
const PAGE_SIZE = 50;

export default function HistoryPage() {
  const project = useOutletContext<Project>();
  const [tab, setTab] = useState<Tab>("history");
  return (
    <div className="scroll-thin h-full overflow-y-auto">
      <div className="mx-auto max-w-6xl space-y-3 px-5 py-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h1 className="text-[26px] leading-tight font-bold tracking-[-0.02em]">History and exports</h1>
          <Tabs
            value={tab}
            onChange={setTab}
            items={[
              { value: "history", label: "Annotation history" },
              { value: "runs", label: "Evaluation runs" },
              { value: "audit", label: "Audit log" },
              { value: "exports", label: "Exports" },
            ]}
          />
        </div>
        {tab === "history" && <AnnotationHistory pid={project.id} />}
        {tab === "runs" && <Runs pid={project.id} />}
        {tab === "audit" && <Audit pid={project.id} />}
        {tab === "exports" && <Exports pid={project.id} />}
      </div>
    </div>
  );
}

const TH = "px-3 py-2 font-medium";
const THEAD = "border-b border-line bg-surface-2 text-left text-[11px] tracking-wide text-faint uppercase";
const fmt = (s: string) => new Date(s).toLocaleString();

function Pager({ page, total, size, onPage }: { page: number; total: number; size: number; onPage: (p: number) => void }) {
  const from = total === 0 ? 0 : (page - 1) * size + 1;
  const to = Math.min(total, page * size);
  return (
    <div className="flex items-center justify-between border-t border-line px-3 py-1.5 text-[12px] text-muted">
      <span className="tabular">
        {from}–{to} of {total.toLocaleString()}
      </span>
      <div className="flex gap-1.5">
        <Button size="xs" disabled={page <= 1} onClick={() => onPage(page - 1)}>
          Previous
        </Button>
        <Button size="xs" disabled={to >= total} onClick={() => onPage(page + 1)}>
          Next
        </Button>
      </div>
    </div>
  );
}

// -------------------------------------------------------------------------------------- Annotation history
function AnnotationHistory({ pid }: { pid: string }) {
  const [group, setGroup] = useState<"batch" | "event">("batch");
  const [userId, setUserId] = useState("");
  const [questionId, setQuestionId] = useState("");
  const [page, setPage] = useState(1);
  const members = useMembers(pid);
  const questions = useQuestions(pid);

  const q = useQuery({
    queryKey: ["project", pid, "history", "list", group, userId, questionId, page],
    queryFn: () => api.get<Page<AnnotationEvent>>(`/projects/${pid}/annotations/history`, { group, user_id: userId, question_id: questionId, page, page_size: PAGE_SIZE }),
    placeholderData: (prev) => prev,
  });
  const reset = <T,>(set: (v: T) => void) => (v: T) => {
    set(v);
    setPage(1);
  };

  return (
    <Section
      title="Annotation history"
      actions={
        <Tabs
          value={group}
          onChange={reset(setGroup)}
          items={[
            { value: "batch", label: "Operations" },
            { value: "event", label: "Individual changes" },
          ]}
        />
      }
      bodyClassName="p-0"
    >
      <div className="flex flex-wrap gap-3 border-b border-line p-3">
        <Field label="User" className="w-44">
          <Select value={userId} onChange={(e) => reset(setUserId)(e.target.value)}>
            <option value="">All users</option>
            {members.data?.map((m) => (
              <option key={m.user.id} value={m.user.id}>
                {m.user.display_name || m.user.username}
              </option>
            ))}
          </Select>
        </Field>
        <Field label="Question" className="w-72 max-w-full">
          <Select value={questionId} onChange={(e) => reset(setQuestionId)(e.target.value)}>
            <option value="">All questions</option>
            {questions.data?.map((x) => (
              <option key={x.id} value={x.id}>
                {plainQuestion(x).slice(0, 80)}
              </option>
            ))}
          </Select>
        </Field>
        <p className="self-end pb-1.5 text-[12px] text-faint">
          {group === "batch" ? "One row per labelling operation (a bulk action counts once)." : "One row per answer whose label changed."}
        </p>
      </div>
      {q.isLoading ? (
        <LoadingBlock />
      ) : q.error ? (
        <ErrorState error={q.error} retry={q.refetch} />
      ) : !q.data || q.data.items.length === 0 ? (
        <EmptyState title="No annotation history">Nothing matches these filters, or no one has labelled anything yet.</EmptyState>
      ) : (
        <>
          <div className="overflow-x-auto">
            <table className="w-full text-[12.5px]">
              <thead className={THEAD}>
                <tr>
                  <th className={TH}>Time</th>
                  <th className={TH}>User</th>
                  <th className={TH}>Action</th>
                  <th className={TH}>Change</th>
                  <th className={cx(TH, "text-right")}>Answers</th>
                  <th className={TH}>Comment</th>
                  <th className={TH}>Answer text</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-line">
                {q.data.items.map((e) => (
                  <tr key={e.id} className={cx("align-top hover:bg-surface-2", e.undone && "opacity-55")}>
                    <td className="tabular px-3 py-2 whitespace-nowrap text-muted">{fmt(e.timestamp)}</td>
                    <td className="px-3 py-2">{e.username ?? "—"}</td>
                    <td className="px-3 py-2">
                      <span className="mr-1.5">{e.action}</span>
                      {e.undone && <Badge>undone</Badge>}
                    </td>
                    <td className="px-3 py-2 whitespace-nowrap">
                      <span className="inline-flex items-center gap-1.5">
                        <LabelChip label={e.previous_label} />
                        <span className="text-faint">to</span>
                        <LabelChip label={e.new_label} />
                      </span>
                    </td>
                    <td className="tabular px-3 py-2 text-right">{group === "batch" ? (e.batch_size ?? 1) : 1}</td>
                    <td className="max-w-48 px-3 py-2 text-muted">{e.comment || "—"}</td>
                    <td className="max-w-sm px-3 py-2 text-muted">
                      <div className="line-clamp-2" title={e.answer_text ?? undefined}>
                        {e.answer_text ?? "—"}
                      </div>
                      {group === "batch" && (e.batch_size ?? 1) > 1 && <div className="text-[11px] text-faint">example of {e.batch_size}</div>}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <Pager page={q.data.page} total={q.data.total} size={q.data.page_size} onPage={setPage} />
        </>
      )}
    </Section>
  );
}

// ------------------------------------------------------------------------------------------ Evaluation runs
function Runs({ pid }: { pid: string }) {
  const runs = useEvaluationRuns(pid);
  const questions = useQuestions(pid);
  const toast = useToast();
  const qtext = new Map((questions.data ?? []).map((x: Question) => [x.id, plainQuestion(x)]));
  const [busy, setBusy] = useState("");

  const dl = async (run: EvaluationRun, format: "csv" | "json") => {
    setBusy(run.id + format);
    try {
      await api.download(`/projects/${pid}/exports/evaluation`, { run_id: run.id, format });
    } catch (e) {
      toast({ message: errorMessage(e), tone: "error" });
    } finally {
      setBusy("");
    }
  };
  const pct = (v: number | null | undefined) => (v == null ? "—" : `${(v * 100).toFixed(1)}%`);

  return (
    <Section title="Evaluation runs" bodyClassName="p-0">
      {runs.isLoading ? (
        <LoadingBlock />
      ) : runs.error ? (
        <ErrorState error={runs.error} retry={runs.refetch} />
      ) : !runs.data || runs.data.length === 0 ? (
        <EmptyState title="No evaluation runs yet">Runs are created when predictions are recalculated after annotation.</EmptyState>
      ) : (
        <div className="overflow-x-auto">
          <table className="w-full text-[12.5px]">
            <thead className={THEAD}>
              <tr>
                <th className={TH}>Time</th>
                <th className={TH}>Question</th>
                <th className={TH}>Trigger</th>
                <th className={TH}>Model</th>
                <th className={TH}>Parameters</th>
                <th className={cx(TH, "text-right")}>References</th>
                <th className={cx(TH, "text-right")}>Holdout accuracy</th>
                <th className={cx(TH, "text-right")}>Holdout coverage</th>
                <th className={TH}>Export</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-line">
              {runs.data.map((r) => {
                const h = r.metrics.holdout;
                return (
                  <tr key={r.id} className="align-top hover:bg-surface-2">
                    <td className="tabular px-3 py-2 whitespace-nowrap text-muted">{fmt(r.created_at)}</td>
                    <td className="max-w-64 px-3 py-2">
                      <div className="line-clamp-2" title={qtext.get(r.question_id)}>
                        {qtext.get(r.question_id) ?? r.question_id.slice(0, 8)}
                      </div>
                    </td>
                    <td className="px-3 py-2">{r.trigger}</td>
                    <td className="px-3 py-2 font-mono text-[11.5px]" title={r.embedding_model}>
                      {r.embedding_model.split("/").pop()}
                    </td>
                    <td className="px-3 py-2">
                      <div className="flex flex-wrap gap-1">
                        {Object.entries(r.parameters).map(([k, v]) => (
                          <Badge key={k}>
                            {k}={String(v)}
                          </Badge>
                        ))}
                      </div>
                    </td>
                    <td className="tabular px-3 py-2 text-right">{r.metrics.references ?? "—"}</td>
                    <td className="tabular px-3 py-2 text-right">
                      {h ? (
                        <>
                          {pct(h.accuracy)} <span className="text-faint">of {h.covered}</span>
                        </>
                      ) : (
                        "—"
                      )}
                    </td>
                    <td className="tabular px-3 py-2 text-right">
                      {h ? (
                        <>
                          {pct(h.coverage)} <span className="text-faint">of {h.evaluated}</span>
                        </>
                      ) : (
                        "—"
                      )}
                    </td>
                    <td className="px-3 py-2">
                      <div className="flex gap-1">
                        <Button size="xs" icon={<Download className="size-3" />} loading={busy === r.id + "csv"} onClick={() => dl(r, "csv")}>
                          CSV
                        </Button>
                        <Button size="xs" icon={<Download className="size-3" />} loading={busy === r.id + "json"} onClick={() => dl(r, "json")}>
                          JSON
                        </Button>
                      </div>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
    </Section>
  );
}

// ------------------------------------------------------------------------------------------------- Audit
const AUDIT_PREFIXES = ["project", "member", "import", "embeddings", "projection", "clustering", "annotation", "evaluation", "question", "answer"];

function Audit({ pid }: { pid: string }) {
  const [action, setAction] = useState("");
  const [page, setPage] = useState(1);
  const q = useQuery({
    queryKey: ["project", pid, "history", "audit", action, page],
    queryFn: () => api.get<Page<AuditEntry>>(`/projects/${pid}/audit`, { action, page, page_size: PAGE_SIZE }),
    placeholderData: (prev) => prev,
  });
  return (
    <Section
      title="Audit log"
      actions={
        <Select
          className="h-7 w-44"
          aria-label="Filter by action"
          value={action}
          onChange={(e) => {
            setAction(e.target.value);
            setPage(1);
          }}
        >
          <option value="">All actions</option>
          {AUDIT_PREFIXES.map((p) => (
            <option key={p} value={p}>
              {p}
            </option>
          ))}
        </Select>
      }
      bodyClassName="p-0"
    >
      {q.isLoading ? (
        <LoadingBlock />
      ) : q.error ? (
        <ErrorState error={q.error} retry={q.refetch} />
      ) : !q.data || q.data.items.length === 0 ? (
        <EmptyState title="No audit entries">Nothing has been recorded for this filter.</EmptyState>
      ) : (
        <>
          <div className="overflow-x-auto">
            <table className="w-full text-[12.5px]">
              <thead className={THEAD}>
                <tr>
                  <th className={TH}>Time</th>
                  <th className={TH}>User</th>
                  <th className={TH}>Action</th>
                  <th className={TH}>Entity</th>
                  <th className={TH}>Details</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-line">
                {q.data.items.map((a) => (
                  <tr key={a.id} className="align-top hover:bg-surface-2">
                    <td className="tabular px-3 py-2 whitespace-nowrap text-muted">{fmt(a.timestamp)}</td>
                    <td className="px-3 py-2">{a.user ?? "system"}</td>
                    <td className="px-3 py-2 font-mono text-[11.5px]">{a.action}</td>
                    <td className="px-3 py-2 text-muted">
                      {a.entity_type}
                      {a.entity_id && <span className="ml-1 font-mono text-[11px] text-faint">{a.entity_id.slice(0, 8)}</span>}
                    </td>
                    <td className="px-3 py-2">
                      <div className="flex flex-wrap gap-1">
                        {Object.entries(a.metadata ?? {}).map(([k, v]) => (
                          <Badge key={k} className="max-w-72 truncate">
                            {k}={typeof v === "object" ? JSON.stringify(v) : String(v)}
                          </Badge>
                        ))}
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <Pager page={q.data.page} total={q.data.total} size={q.data.page_size} onPage={setPage} />
        </>
      )}
    </Section>
  );
}

// ----------------------------------------------------------------------------------------------- Exports
function Exports({ pid }: { pid: string }) {
  const toast = useToast();
  const questions = useQuestions(pid);
  const [qid, setQid] = useState("");
  const [busy, setBusy] = useState("");

  const run = async (id: string, path: string, query: Record<string, string>) => {
    setBusy(id);
    try {
      await api.download(`/projects/${pid}${path}`, query);
    } catch (e) {
      toast({ message: errorMessage(e), tone: "error" });
    } finally {
      setBusy("");
    }
  };

  const rows: { id: string; title: string; desc: string; path: string; formats: ("json" | "csv")[]; extra?: Record<string, string>; needsQuestion?: boolean }[] = [
    { id: "dataset", title: "Dataset", desc: "Questions, answers, question relations and consensus labels. JSON is the Lantern import format and can be re-imported; CSV has one row per answer.", path: "/exports/dataset", formats: ["json", "csv"] },
    { id: "annotations", title: "Annotations", desc: "One row per annotator and answer: label, origin (manual or accepted_prediction), comment and time.", path: "/exports/annotations", formats: ["csv", "json"] },
    { id: "evaluation", title: "Evaluation of latest run", desc: "Predictions, confidence, run parameters and metrics from the most recent run of the selected question.", path: "/exports/evaluation", formats: ["csv", "json"], needsQuestion: true },
  ];

  return (
    <Section title="Exports" bodyClassName="p-0">
      <ul className="divide-y divide-line">
        {rows.map((r) => (
          <li key={r.id} className="flex flex-wrap items-center justify-between gap-3 px-3 py-3">
            <div className="min-w-0 flex-1">
              <div className="text-[13px] font-medium">{r.title}</div>
              <div className="text-[12px] text-muted">{r.desc}</div>
              {r.needsQuestion && (
                <Select className="mt-2 max-w-md" aria-label="Question" value={qid} onChange={(e) => setQid(e.target.value)}>
                  <option value="">Select a question</option>
                  {questions.data?.map((x) => (
                    <option key={x.id} value={x.id}>
                      {plainQuestion(x).slice(0, 90)}
                    </option>
                  ))}
                </Select>
              )}
            </div>
            <div className="flex gap-1.5">
              {r.formats.map((f) => (
                <Button
                  key={f}
                  icon={<Download className="size-3.5" />}
                  disabled={r.needsQuestion && !qid}
                  loading={busy === r.id + f}
                  onClick={() => run(r.id + f, r.path, { format: f, ...(r.needsQuestion ? { question_id: qid } : {}) })}
                >
                  {f.toUpperCase()}
                </Button>
              ))}
            </div>
          </li>
        ))}
      </ul>
    </Section>
  );
}
