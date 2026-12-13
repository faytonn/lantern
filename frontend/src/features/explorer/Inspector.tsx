// Right-hand panel: selected answers, annotation controls, and the detail of one focused answer.
import { useQuery } from "@tanstack/react-query";
import { ArrowLeft, MessageSquare, Sparkles, Trash2, Undo2, X } from "lucide-react";
import { useMemo, useState } from "react";

import { Badge, Button, EmptyState, Kbd, LabelChip, LoadingBlock, Textarea, Tooltip, cx } from "@/components/ui";
import { QuestionText, plainQuestion } from "@/components/QuestionText";
import { api } from "@/services/api";
import type { AnswerDetail, Label, Neighbour, ProjectionPoints, Question } from "@/types/api";

import { selectionBreakdown, type PointRecord } from "./model";

const MAX_LIST = 300;

interface Props {
  pid: string;
  points: ProjectionPoints;
  records: PointRecord[];
  questions: Question[];
  selected: Set<number>;
  focused: number | null;
  canAnnotate: boolean;
  busy: boolean;
  embeddingModel: string;
  onFocus: (index: number | null) => void;
  onDeselect: (index: number) => void;
  onAnnotate: (label: Label | null, comment: string | null) => void;
  onAcceptPredictions: () => void;
  onUndo: () => void;
  onSelectAnswerIds: (ids: string[]) => void;
}

export function Inspector(props: Props) {
  const { points, records, selected, focused } = props;
  const [comment, setComment] = useState("");
  const [showComment, setShowComment] = useState(false);
  const indices = useMemo(() => [...selected], [selected]);
  const breakdown = useMemo(() => selectionBreakdown(indices, records), [indices, records]);
  const questionText = (i: number) => {
    const q = props.questions.find((x) => x.id === points.question_ids[points.question_index[i]]);
    return q ? plainQuestion(q) : undefined;
  };

  if (focused !== null) {
    return <AnswerDetailView {...props} index={focused} onBack={() => props.onFocus(null)} />;
  }

  const scopeQuestions = points.question_ids.map((id) => props.questions.find((q) => q.id === id)).filter(Boolean) as Question[];
  const predictedCount = breakdown.pred_ok + breakdown.pred_bad;

  return (
    <div className="flex h-full flex-col">
      <div className="border-b border-line px-4 py-3.5">
        {scopeQuestions.length === 1 ? (
          <>
            <div className="label">
              Question · {scopeQuestions[0].language} · {points.answer_ids.length.toLocaleString()} answers
            </div>
            <QuestionText question={scopeQuestions[0]} className="mt-1.5 text-[22px] leading-[1.15] font-bold tracking-[-0.02em]" />
            {scopeQuestions[0].reference_answer && <div className="mt-1.5 text-[12px] text-muted">Reference: {scopeQuestions[0].reference_answer}</div>}
          </>
        ) : (
          <>
            <div className="label">{scopeQuestions.length} related questions</div>
            {scopeQuestions.map((q) => (
              <div key={q.id} className="mt-0.5 truncate text-[12.5px]">
                <span className="font-mono text-[11px] text-faint">{q.language}</span> {plainQuestion(q)}
              </div>
            ))}
          </>
        )}
      </div>

      {indices.length === 0 ? (
        <EmptyState title="Nothing selected" className="flex-1">
          <p>Lasso a group of points, drag a rectangle, click a point or a cluster. Similar answers sit close together, so one selection can cover hundreds of them.</p>
          <div className="mt-3 grid grid-cols-[auto_1fr] gap-x-3 gap-y-1 text-left text-[12px]">
            <Kbd>L</Kbd> <span>lasso</span>
            <Kbd>R</Kbd> <span>rectangle</span>
            <Kbd>V</Kbd> <span>pan (or hold space)</span>
            <Kbd>Shift</Kbd> <span>add to selection · Alt removes</span>
            <Kbd>1 2 3</Kbd> <span>mark OK · BAD · UNSURE</span>
            <Kbd>?</Kbd> <span>all shortcuts</span>
          </div>
        </EmptyState>
      ) : (
        <>
          <div className="space-y-3 border-b-2 border-ink px-4 py-3.5">
            <div className="grid grid-cols-4">
              <SelStat value={indices.length} label="Selected" accent />
              <SelStat value={breakdown.ok + breakdown.bad + breakdown.unsure} label="Human" />
              <SelStat value={predictedCount} label="Predicted" />
              <SelStat value={breakdown.none + breakdown.uncertain + breakdown.conflict} label="Unlabelled" />
            </div>
            {(breakdown.bad > 0 || breakdown.conflict > 0 || breakdown.unsure > 0) && (
              <div className="flex flex-wrap gap-1">
                {breakdown.ok > 0 && <Badge tone="ok">{breakdown.ok} OK</Badge>}
                {breakdown.bad > 0 && <Badge tone="bad">{breakdown.bad} BAD</Badge>}
                {breakdown.unsure > 0 && <Badge tone="unsure">{breakdown.unsure} unsure</Badge>}
                {breakdown.conflict > 0 && <Badge tone="bad">{breakdown.conflict} conflict</Badge>}
              </div>
            )}
            <div className="grid grid-cols-3 gap-2">
              <Button variant="ok" size="md" disabled={!props.canAnnotate} loading={props.busy} onClick={() => props.onAnnotate("OK", comment || null)} title="Mark as OK (1)">
                1 · OK
              </Button>
              <Button variant="bad" size="md" disabled={!props.canAnnotate} onClick={() => props.onAnnotate("BAD", comment || null)} title="Mark as BAD (2)">
                2 · BAD
              </Button>
              <Button variant="unsure" size="md" disabled={!props.canAnnotate} onClick={() => props.onAnnotate("UNSURE", comment || null)} title="Mark as UNSURE (3)">
                3 · Unsure
              </Button>
            </div>
            <div className="flex flex-wrap gap-1.5">
              <Button size="xs" variant="ghost" icon={<MessageSquare className="size-3" />} onClick={() => setShowComment((s) => !s)}>
                Comment
              </Button>
              <Button size="xs" variant="ghost" icon={<Trash2 className="size-3" />} disabled={!props.canAnnotate} onClick={() => props.onAnnotate(null, null)} title="Remove your annotation (0)">
                Remove mine
              </Button>
              <Button size="xs" variant="ghost" icon={<Undo2 className="size-3" />} disabled={!props.canAnnotate} onClick={props.onUndo} title="Undo your last operation (Ctrl+Z)">
                Undo
              </Button>
              {predictedCount > 0 && (
                <Tooltip content="Record the confident machine predictions in this selection as your own annotations. They stay marked as accepted predictions and are excluded from holdout metrics.">
                  <Button size="xs" variant="ghost" icon={<Sparkles className="size-3" />} disabled={!props.canAnnotate} onClick={props.onAcceptPredictions}>
                    Accept {predictedCount} predictions
                  </Button>
                </Tooltip>
              )}
            </div>
            {showComment && <Textarea placeholder="Optional comment saved with the next label" value={comment} onChange={(e) => setComment(e.target.value)} maxLength={5000} />}
            {!props.canAnnotate && <div className="text-[11.5px] text-faint">You have viewer access to this project.</div>}
          </div>

          <ul className="scroll-thin min-h-0 flex-1 divide-y divide-line overflow-y-auto">
            {indices.slice(0, MAX_LIST).map((i, row) => {
              const r = records[i];
              return (
                <li key={i} className="group flex cursor-pointer gap-3 px-4 py-2.5 hover:bg-surface-2" onClick={() => props.onFocus(i)}>
                  <span className="tabular w-7 shrink-0 pt-px font-mono text-[10.5px] text-muted">{String(row + 1).padStart(3, "0")}</span>
                  <div className="min-w-0 flex-1">
                    <div className="line-clamp-3 text-[12.5px] leading-snug">{points.text[i]}</div>
                    <div className="mt-1 flex flex-wrap items-center gap-1 text-[11px] text-faint">
                      {r?.consensus ? <LabelChip label={r.consensus} /> : r?.predicted ? <LabelChip label={r.predicted} predicted /> : r?.status === "conflict" ? <Badge tone="bad">conflict</Badge> : null}
                      {r?.confidence !== null && r?.confidence !== undefined && !r.consensus && <span className="tabular">conf {r.confidence.toFixed(2)}</span>}
                      <span>{points.language[i]}</span>·<span>{points.source_type[i]}</span>
                      {points.source_model[i] && <span className="truncate">· {points.source_model[i]}</span>}
                      {points.question_ids.length > 1 && <span className="truncate">· {questionText(i)?.slice(0, 30)}</span>}
                    </div>
                  </div>
                  <button className="invisible self-start text-faint group-hover:visible hover:text-fg" aria-label="Remove from selection" onClick={(e) => { e.stopPropagation(); props.onDeselect(i); }}>
                    <X className="size-3.5" />
                  </button>
                </li>
              );
            })}
            {indices.length > MAX_LIST && <li className="px-3 py-2 text-[12px] text-faint">Showing {MAX_LIST} of {indices.length.toLocaleString()} selected answers. Labels apply to all of them.</li>}
          </ul>
        </>
      )}
    </div>
  );
}

function AnswerDetailView(props: Props & { index: number; onBack: () => void }) {
  const { pid, points, index } = props;
  const answerId = points.answer_ids[index];
  const detail = useQuery({
    queryKey: ["project", pid, "answer-detail", answerId],
    queryFn: () => api.get<AnswerDetail>(`/projects/${pid}/answers/${answerId}/detail`),
  });
  const similar = useQuery({
    queryKey: ["project", pid, "similar", answerId, props.embeddingModel],
    queryFn: () => api.get<Neighbour[]>(`/projects/${pid}/answers/${answerId}/similar`, { k: 8, model: props.embeddingModel }),
  });
  const d = detail.data;
  const visibleMeta = d ? Object.entries(d.answer.metadata).filter(([k]) => !k.startsWith("_")) : [];

  return (
    <div className="flex h-full flex-col">
      <div className="flex items-center gap-2 border-b border-line px-2 py-1.5">
        <Button variant="ghost" size="xs" icon={<ArrowLeft className="size-3.5" />} onClick={props.onBack}>
          {props.selected.size ? `Selection (${props.selected.size})` : "Back"}
        </Button>
        <span className="ml-auto font-mono text-[11px] text-faint">{d?.answer.external_id ?? answerId.slice(0, 8)}</span>
      </div>
      <div className="scroll-thin min-h-0 flex-1 space-y-4 overflow-y-auto px-3 py-3">
        <div>
          <div className="text-[14px] leading-snug">{points.text[index]}</div>
          <div className="mt-1.5 flex flex-wrap gap-1">
            <Badge>{points.language[index]}</Badge>
            <Badge>{points.source_type[index]}</Badge>
            {points.source_model[index] && <Badge>{points.source_model[index]}</Badge>}
            {points.cluster[index] !== null && <Badge tone="accent">{points.cluster[index] === -1 ? "outlier" : `cluster ${points.cluster[index]}`}</Badge>}
            {points.is_duplicate[index] && <Badge tone="unsure">duplicate</Badge>}
          </div>
        </div>

        <div className="grid grid-cols-3 gap-1.5">
          <Button variant="ok" disabled={!props.canAnnotate} onClick={() => props.onAnnotate("OK", null)}>OK</Button>
          <Button variant="bad" disabled={!props.canAnnotate} onClick={() => props.onAnnotate("BAD", null)}>BAD</Button>
          <Button variant="unsure" disabled={!props.canAnnotate} onClick={() => props.onAnnotate("UNSURE", null)}>Unsure</Button>
        </div>

        {detail.isLoading ? (
          <LoadingBlock />
        ) : d ? (
          <>
            <DetailSection title="Human annotations" aside={<ConsensusBadge status={d.consensus.status} />}>
              {d.annotations.length === 0 ? (
                <div className="text-[12px] text-faint">Not annotated yet.</div>
              ) : (
                <ul className="space-y-1.5">
                  {d.annotations.map((a) => (
                    <li key={a.annotator_id} className="flex items-start gap-2 text-[12.5px]">
                      <LabelChip label={a.label} />
                      <div className="min-w-0">
                        <span className="font-medium">{a.username}</span>
                        {a.origin === "accepted_prediction" && <span className="text-faint"> · accepted prediction</span>}
                        {a.comment && <div className="text-muted">“{a.comment}”</div>}
                      </div>
                    </li>
                  ))}
                </ul>
              )}
            </DetailSection>

            <DetailSection title="Machine prediction" aside={d.prediction ? <span className="text-[11px] text-faint">weighted kNN</span> : null}>
              {!d.prediction ? (
                <div className="text-[12px] text-faint">No evaluation run yet. Label a few answers; predictions update automatically.</div>
              ) : (
                <div className="space-y-2 text-[12.5px]">
                  <div className="flex items-center gap-2">
                    {d.prediction.predicted_label ? <LabelChip label={d.prediction.predicted_label} predicted /> : <Badge tone="unsure">uncertain</Badge>}
                    <span className="tabular">confidence {d.prediction.confidence.toFixed(2)}</span>
                    <span className="text-faint">· {reasonText(d.prediction.reason)}</span>
                  </div>
                  <SupportBar ok={d.prediction.support_ok} bad={d.prediction.support_bad} />
                  {d.prediction.neighbours.length > 0 && (
                    <div>
                      <div className="mb-1 text-[11px] text-faint">Labelled neighbours that voted (cosine similarity in embedding space)</div>
                      <ul className="space-y-1">
                        {d.prediction.neighbours.slice(0, 6).map((n) => (
                          <li key={n.answer_id} className="flex gap-2 text-[12px]">
                            <span className="tabular w-9 shrink-0 font-mono text-[11px] text-muted">{n.similarity.toFixed(2)}</span>
                            <LabelChip label={n.label} />
                            <span className="line-clamp-2 text-muted">{n.text}</span>
                          </li>
                        ))}
                      </ul>
                    </div>
                  )}
                </div>
              )}
            </DetailSection>

            <DetailSection title="Most similar answers" aside={<span className="text-[11px] text-faint">same question</span>}>
              {similar.isLoading ? (
                <LoadingBlock label="Searching" className="py-3" />
              ) : (
                <ul className="space-y-1">
                  {(similar.data ?? []).map((n) => (
                    <li key={n.answer_id} className="flex gap-2 text-[12px]">
                      <span className="tabular w-9 shrink-0 font-mono text-[11px] text-muted">{n.similarity.toFixed(2)}</span>
                      <span className="line-clamp-2 flex-1 text-muted">{n.text}</span>
                      {n.consensus_label && <LabelChip label={n.consensus_label} />}
                    </li>
                  ))}
                </ul>
              )}
              {!!similar.data?.length && (
                <Button size="xs" variant="ghost" className="mt-1.5" onClick={() => props.onSelectAnswerIds([answerId, ...similar.data!.map((n) => n.answer_id)])}>
                  Select this answer and its neighbours
                </Button>
              )}
            </DetailSection>

            {visibleMeta.length > 0 && (
              <DetailSection title="Metadata">
                <dl className="grid grid-cols-[auto_1fr] gap-x-3 gap-y-0.5 text-[12px]">
                  {visibleMeta.map(([k, v]) => (
                    <div key={k} className="contents">
                      <dt className="text-faint">{k}</dt>
                      <dd className="truncate">{typeof v === "object" ? JSON.stringify(v) : String(v)}</dd>
                    </div>
                  ))}
                </dl>
              </DetailSection>
            )}

            <DetailSection title="History">
              {d.history.length === 0 ? (
                <div className="text-[12px] text-faint">No changes recorded.</div>
              ) : (
                <ol className="space-y-1 text-[12px]">
                  {d.history.map((e) => (
                    <li key={e.id} className={cx("flex items-center gap-1.5", e.undone && "opacity-50")}>
                      <span className="tabular w-[88px] shrink-0 font-mono text-[10.5px] text-faint">{new Date(e.timestamp).toLocaleString(undefined, { month: "short", day: "numeric", hour: "2-digit", minute: "2-digit" })}</span>
                      <span className="font-medium">{e.username}</span>
                      <span className="text-faint">{e.action}</span>
                      <LabelChip label={e.previous_label} />
                      <span className="text-faint">→</span>
                      <LabelChip label={e.new_label} />
                      {e.undone && <span className="text-faint">(undone)</span>}
                    </li>
                  ))}
                </ol>
              )}
            </DetailSection>
          </>
        ) : null}
      </div>
    </div>
  );
}

function DetailSection({ title, aside, children }: { title: string; aside?: React.ReactNode; children: React.ReactNode }) {
  return (
    <section>
      <div className="mb-1.5 flex items-center justify-between">
        <h3 className="text-[11px] font-semibold tracking-wide text-faint uppercase">{title}</h3>
        {aside}
      </div>
      {children}
    </section>
  );
}

function ConsensusBadge({ status }: { status: string }) {
  if (status === "conflict") return <Badge tone="bad">annotators disagree</Badge>;
  if (status === "agreement") return <Badge tone="ok">agreement</Badge>;
  return null;
}

function SupportBar({ ok, bad }: { ok: number; bad: number }) {
  const total = ok + bad || 1;
  return (
    <div>
      <div className="flex h-1.5 overflow-hidden bg-surface-3">
        <div className="bg-ok" style={{ width: `${(ok / total) * 100}%` }} />
        <div className="bg-bad" style={{ width: `${(bad / total) * 100}%` }} />
      </div>
      <div className="mt-0.5 flex justify-between text-[10.5px] text-faint tabular">
        <span>OK weight {ok.toFixed(2)}</span>
        <span>BAD weight {bad.toFixed(2)}</span>
      </div>
    </div>
  );
}

export function reasonText(reason: string): string {
  return (
    {
      confident: "neighbours agree",
      low_confidence: "below the confidence threshold",
      conflicting: "labelled neighbours disagree",
      no_similar_reference: "no labelled answer is similar enough",
      insufficient_references: "too few labelled answers yet",
      human_unsure: "a human marked it unsure",
    }[reason] ?? reason
  );
}

function SelStat({ value, label, accent }: { value: number; label: string; accent?: boolean }) {
  return (
    <div>
      <div className={cx("tabular font-mono text-[26px] leading-none font-semibold", accent && "text-accent")}>{value.toLocaleString()}</div>
      <div className="label mt-1.5">{label}</div>
    </div>
  );
}
