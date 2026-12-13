import { plainQuestion, QuestionText } from "@/components/QuestionText";
import { useQuery } from "@tanstack/react-query";
import { Check, CircleHelp, SkipForward, Undo2, X, ArrowLeft } from "lucide-react";
import { useEffect, useMemo, useRef, useState } from "react";
import { useOutletContext } from "react-router";

import { Badge, Button, EmptyState, ErrorState, Kbd, LabelChip, LoadingBlock, Select, Tabs, Textarea, cx } from "@/components/ui";
import { useToast } from "@/components/ui/toast";
import { useAnnotate, useQuestions, useReviewQueue, useUndo } from "@/hooks/queries";
import { api, errorMessage } from "@/services/api";
import type { AnswerDetail, Label, Project, ReviewItem } from "@/types/api";

import { reasonText } from "../explorer/Inspector";
import { AuditPanel } from "./AuditPanel";

const DASH = "—";
const f2 = (v: number | null | undefined) => (v === null || v === undefined ? DASH : v.toFixed(2));

export default function ReviewPage() {
  const project = useOutletContext<Project>();
  const pid = project.id;
  const canAnnotate = project.my_role !== "viewer";
  const toast = useToast();
  const questions = useQuestions(pid);
  const [qid, setQid] = useState("");
  const [mode, setMode] = useState<"active" | "audit">("active");
  const modeRef = useRef(mode);
  modeRef.current = mode;
  const questionId = qid || questions.data?.[0]?.id;
  const queue = useReviewQueue(pid, questionId);
  const annotate = useAnnotate(pid);
  const undo = useUndo(pid);

  const [done, setDone] = useState<Set<string>>(new Set());
  const [history, setHistory] = useState<string[]>([]);
  const [reviewed, setReviewed] = useState(0);
  const [sel, setSel] = useState<string | null>(null);
  const [comment, setComment] = useState("");

  const changeQuestion = (id: string) => {
    setQid(id);
    setDone(new Set());
    setHistory([]);
    setReviewed(0);
    setSel(null);
    setComment("");
  };

  const visible = useMemo(() => (queue.data?.items ?? []).filter((i) => !done.has(i.answer_id)), [queue.data, done]);
  const index = Math.max(0, visible.findIndex((i) => i.answer_id === sel));
  const current: ReviewItem | undefined = visible[index];

  const detail = useQuery({
    queryKey: ["project", pid, "answer-detail", current?.answer_id],
    queryFn: () => api.get<AnswerDetail>(`/projects/${pid}/answers/${current?.answer_id}/detail`),
    enabled: !!current,
  });

  const go = (delta: number) => {
    if (visible.length === 0) return;
    setSel(visible[(index + delta + visible.length) % visible.length]?.answer_id ?? null);
    setComment("");
  };

  const label = (l: Label) => {
    if (!current || !canAnnotate || annotate.isPending) return;
    const id = current.answer_id;
    const next = visible[index + 1] ?? visible[index - 1];
    setDone((d) => new Set(d).add(id));
    setHistory((h) => [...h, id]);
    setReviewed((n) => n + 1);
    setSel(next?.answer_id ?? null);
    const text = comment.trim();
    setComment("");
    annotate.mutate(
      { answer_ids: [id], label: l, comment: text || null },
      {
        onError: (e) => {
          setDone((d) => {
            const n = new Set(d);
            n.delete(id);
            return n;
          });
          setHistory((h) => h.filter((x) => x !== id));
          setReviewed((n) => Math.max(0, n - 1));
          setSel(id);
          toast({ message: errorMessage(e), tone: "error" });
        },
      },
    );
  };

  const doUndo = () => {
    if (!canAnnotate || undo.isPending || history.length === 0) return;
    const id = history[history.length - 1];
    undo.mutate(undefined, {
      onSuccess: () => {
        setDone((d) => {
          const n = new Set(d);
          if (id) n.delete(id);
          return n;
        });
        setHistory((h) => h.slice(0, -1));
        setReviewed((n) => Math.max(0, n - 1));
        if (id) setSel(id);
        toast({ message: "Undid last label", tone: "info" });
      },
      onError: (e) => toast({ message: errorMessage(e), tone: "error" }),
    });
  };

  // One stable key listener that always calls the newest handlers.
  const latest = useRef({ label, go, doUndo });
  latest.current = { label, go, doUndo };
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const t = e.target as HTMLElement | null;
      if (t && (t.tagName === "INPUT" || t.tagName === "TEXTAREA" || t.tagName === "SELECT" || t.isContentEditable)) return;
      if (e.altKey || e.metaKey) return;
      if (modeRef.current !== "active") return; // the audit panel has its own keys
      const h = latest.current;
      if (e.ctrlKey) {
        if (e.key.toLowerCase() === "z") {
          e.preventDefault();
          h.doUndo();
        }
        return;
      }
      const k = e.key.toLowerCase();
      if (k === "1" || k === "o") h.label("OK");
      else if (k === "2" || k === "b") h.label("BAD");
      else if (k === "3" || k === "u") h.label("UNSURE");
      else if (k === "s" || k === "arrowright") h.go(1);
      else if (k === "arrowleft") h.go(-1);
      else return;
      e.preventDefault();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  const weights = queue.data?.weights ?? {};
  const q = detail.data?.question;

  return (
    <div className="flex h-full flex-col">
      <div className="space-y-1 border-b border-line bg-surface px-4 py-2.5">
        <div className="flex flex-wrap items-center gap-3">
          <h1 className="text-[26px] leading-tight font-bold tracking-[-0.02em]">Review queue</h1>
          <Select className="w-96" value={questionId ?? ""} onChange={(e) => changeQuestion(e.target.value)} aria-label="Question">
            {questions.data?.map((x) => (
              <option key={x.id} value={x.id}>
                {plainQuestion(x).slice(0, 70)} ({x.language})
              </option>
            ))}
          </Select>
          <Tabs
            value={mode}
            onChange={setMode}
            items={[
              { value: "active", label: "Active learning" },
              { value: "audit", label: "Random audit" },
            ]}
          />
          <span className="tabular ml-auto text-[12px] text-muted">
            {reviewed} reviewed this session · candidates remaining {queue.data ? queue.data.candidates : DASH}
          </span>
        </div>
        <div className={cx("text-[12px] text-muted", mode === "audit" && "hidden")}>
          Ranked by uncertainty, neighbour conflict, outlier status and how many similar unlabelled answers a label would inform
          {Object.keys(weights).length > 0 && (
            <span className="text-faint"> (weights: {Object.entries(weights).map(([k, v]) => `${k} ${v}`).join(" · ")})</span>
          )}
          .
        </div>
      </div>

      {mode === "audit" && questionId ? (
        <AuditPanel pid={pid} questionId={questionId} canAnnotate={canAnnotate} />
      ) : questions.isLoading || (queue.isLoading && !!questionId) ? (
        <LoadingBlock label="Loading queue" />
      ) : questions.isError ? (
        <ErrorState error={questions.error} retry={() => questions.refetch()} />
      ) : !questionId ? (
        <EmptyState title="No questions in this project" />
      ) : queue.isError ? (
        <ErrorState error={queue.error} retry={() => queue.refetch()} />
      ) : (
        <div className="grid min-h-0 flex-1 grid-cols-[340px_1fr]">
          <aside className="scroll-thin min-h-0 overflow-y-auto border-r border-line bg-surface">
            {queue.data && queue.data.evaluation_run_id === null && queue.data.items.length > 0 && (
              <div className="border-b border-line bg-surface-2 px-3 py-2 text-[11.5px] text-muted">No evaluation run exists yet, so every answer shows as "no prediction". Label a few answers in the Explorer first, then a run will rank this queue properly.</div>
            )}
            {visible.length === 0 ? (
              <EmptyState title={done.size > 0 ? "Queue cleared" : "Nothing to review"}>
                {done.size > 0 ? "You labelled everything in this view. Remaining candidates load as the queue refreshes." : "Every answer in this question is labelled. If you expected candidates, label a few answers in the Explorer first so an evaluation run exists."}
              </EmptyState>
            ) : (
              <ul className="divide-y divide-line">
                {visible.map((it, i) => (
                  <li key={it.answer_id}>
                    <button onClick={() => { setSel(it.answer_id); setComment(""); }} className={cx("block w-full px-3 py-2 text-left hover:bg-surface-2", i === index && "bg-accent-soft")}>
                      <div className="mb-1 flex items-center gap-2">
                        <div className="h-1.5 flex-1 overflow-hidden bg-surface-3" title={`priority ${it.priority.toFixed(3)}`}>
                          <div className="h-full bg-ink" style={{ width: `${Math.min(1, it.priority) * 100}%` }} />
                        </div>
                        <span className="tabular font-mono text-[10.5px] text-muted">{f2(it.priority)}</span>
                      </div>
                      <div className="line-clamp-2 text-[12.5px] leading-snug">{it.text}</div>
                      <div className="mt-1 flex flex-wrap items-center gap-1">
                        {it.predicted_label && <LabelChip label={it.predicted_label} predicted />}
                        {it.confidence !== null && <span className="tabular font-mono text-[10.5px] text-muted">conf {f2(it.confidence)}</span>}
                        {it.reasons.map((r) => (
                          <Badge key={r}>{r}</Badge>
                        ))}
                      </div>
                    </button>
                  </li>
                ))}
              </ul>
            )}
          </aside>

          <main className="scroll-thin min-h-0 overflow-y-auto p-4">
            {!current ? (
              <EmptyState title={done.size > 0 ? "All caught up" : "Queue is empty"}>
                {done.size > 0
                  ? "No more candidates in this view."
                  : queue.data?.evaluation_run_id === null
                    ? "No unlabelled candidates, and no evaluation run exists yet. Label a few answers in the Explorer first."
                    : "All answers for this question are labelled."}
              </EmptyState>
            ) : (
              <div className="mx-auto max-w-3xl space-y-4">
                {q && (
                  <div className="rounded-md border border-line bg-surface px-3 py-2">
                    <div className="text-[11px] font-medium tracking-wide text-faint uppercase">Question · {q.language}</div>
                    <QuestionText question={q} className="text-[13px] font-medium" />
                    {q.reference_answer && <div className="mt-1 text-[12px] text-muted">Reference: {q.reference_answer}</div>}
                  </div>
                )}

                <div className="rounded-lg border border-line bg-surface p-4">
                  <div className="mb-1 flex items-center gap-2 text-[11.5px] text-faint">
                    <span>Answer {index + 1} of {visible.length} in view</span>
                    {detail.data && <span>· {detail.data.answer.language} · {detail.data.answer.source_type}{detail.data.answer.source_model ? ` · ${detail.data.answer.source_model}` : ""}</span>}
                    {current.cluster_id !== null && <span>· cluster {current.cluster_id}</span>}
                  </div>
                  <p className="text-[16px] leading-relaxed whitespace-pre-wrap">{current.text}</p>
                </div>

                <div className="grid grid-cols-2 gap-x-6 gap-y-1.5 sm:grid-cols-4">
                  <Signal name="uncertainty" value={current.signals.uncertainty} hint="1 − confidence of the prediction (1 when none)" />
                  <Signal name="conflict" value={current.signals.conflict} hint="labelled neighbours disagree" />
                  <Signal name="outlier" value={current.signals.outlier} hint="density clustering marked it as noise" />
                  <Signal name="density" value={current.signals.density} hint={`${current.similar_unlabelled} similar unlabelled answers (normalised to the densest)`} />
                </div>
                <div className="text-[11.5px] text-faint">Informs {current.similar_unlabelled} similar unlabelled answers · priority {f2(current.priority)}</div>

                <div className="space-y-2">
                  <div className="grid grid-cols-3 gap-2">
                    <Button variant="ok" size="md" disabled={!canAnnotate} onClick={() => label("OK")} icon={<Check className="size-4" />}>
                      OK <Kbd>1</Kbd>
                    </Button>
                    <Button variant="bad" size="md" disabled={!canAnnotate} onClick={() => label("BAD")} icon={<X className="size-4" />}>
                      BAD <Kbd>2</Kbd>
                    </Button>
                    <Button variant="unsure" size="md" disabled={!canAnnotate} onClick={() => label("UNSURE")} icon={<CircleHelp className="size-4" />}>
                      Unsure <Kbd>3</Kbd>
                    </Button>
                  </div>
                  <Textarea placeholder="Optional comment saved with the label" value={comment} onChange={(e) => setComment(e.target.value)} maxLength={5000} className="min-h-12" disabled={!canAnnotate} />
                  <div className="flex items-center gap-2">
                    <Button size="sm" onClick={() => go(-1)} icon={<ArrowLeft className="size-3.5" />} disabled={visible.length < 2}>
                      Previous <Kbd>←</Kbd>
                    </Button>
                    <Button size="sm" onClick={() => go(1)} icon={<SkipForward className="size-3.5" />} disabled={visible.length < 2}>
                      Skip <Kbd>S</Kbd>
                    </Button>
                    <Button size="sm" variant="ghost" onClick={doUndo} icon={<Undo2 className="size-3.5" />} disabled={!canAnnotate || history.length === 0} loading={undo.isPending}>
                      Undo <Kbd>Ctrl+Z</Kbd>
                    </Button>
                    {!canAnnotate && <span className="text-[11.5px] text-faint">Viewer access: labelling disabled.</span>}
                  </div>
                </div>

                <section className="rounded-md border border-line bg-surface px-3 py-2">
                  <div className="mb-1.5 text-[12px] font-medium">Machine prediction</div>
                  {detail.isLoading ? (
                    <LoadingBlock className="py-3" />
                  ) : detail.isError ? (
                    <ErrorState error={detail.error} retry={() => detail.refetch()} />
                  ) : !detail.data?.prediction ? (
                    <div className="text-[12px] text-faint">No prediction for this answer yet.</div>
                  ) : (
                    <Prediction p={detail.data.prediction} />
                  )}
                </section>
              </div>
            )}
          </main>
        </div>
      )}
    </div>
  );
}

function Signal({ name, value, hint }: { name: string; value: number; hint: string }) {
  return (
    <div title={hint}>
      <div className="flex justify-between text-[11px] text-muted">
        <span>{name}</span>
        <span className="tabular font-mono">{f2(value)}</span>
      </div>
      <div className="h-1.5 overflow-hidden bg-surface-3">
        <div className="h-full bg-ink" style={{ width: `${Math.max(0, Math.min(1, value)) * 100}%` }} />
      </div>
    </div>
  );
}

function Prediction({ p }: { p: NonNullable<AnswerDetail["prediction"]> }) {
  const total = p.support_ok + p.support_bad;
  return (
    <div className="space-y-2 text-[12px]">
      <div className="flex flex-wrap items-center gap-2">
        <LabelChip label={p.predicted_label} predicted />
        <span className="tabular font-mono">conf {f2(p.confidence)}</span>
        <span className="text-muted">· {reasonText(p.reason)}</span>
        {p.is_conflicting && <Badge tone="bad">conflicting</Badge>}
        <span className="ml-auto text-faint">{p.embedding_model}</span>
      </div>
      <div>
        <div className="mb-0.5 flex justify-between text-[11px] text-muted">
          <span>vote weight OK <span className="tabular font-mono">{f2(p.support_ok)}</span></span>
          <span>BAD <span className="tabular font-mono">{f2(p.support_bad)}</span></span>
        </div>
        <div className="flex h-1.5 overflow-hidden bg-surface-3">
          {total > 0 && (
            <>
              <div className="bg-ok" style={{ width: `${(p.support_ok / total) * 100}%` }} />
              <div className="bg-bad" style={{ width: `${(p.support_bad / total) * 100}%` }} />
            </>
          )}
        </div>
      </div>
      {p.neighbours.length > 0 && (
        <div>
          <div className="mb-1 text-[11px] text-faint">Labelled neighbours that voted (cosine similarity)</div>
          <ul className="space-y-1">
            {p.neighbours.slice(0, 8).map((n) => (
              <li key={n.answer_id} className="flex gap-2">
                <span className="tabular w-9 shrink-0 font-mono text-[11px] text-muted">{f2(n.similarity)}</span>
                <LabelChip label={n.label} />
                <span className="line-clamp-2 text-muted">{n.text}</span>
              </li>
            ))}
          </ul>
        </div>
      )}
    </div>
  );
}
