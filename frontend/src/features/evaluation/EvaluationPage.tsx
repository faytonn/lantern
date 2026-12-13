import { plainQuestion } from "@/components/QuestionText";
import { useMemo, useState } from "react";
import { useOutletContext } from "react-router";

import { Badge, EmptyState, ErrorState, LoadingBlock, Metric, Section, Select, Tabs, cx } from "@/components/ui";
import { useEvaluationRuns, useOverview, useQuestions } from "@/hooks/queries";
import type { HoldoutReport, Overview, Project } from "@/types/api";

import { MiniBars, StatusLegend, StatusRows } from "./charts";
import { DASH, int, kappaBand, num, pct } from "./format";
import { RunsSection } from "./RunsSection";

const short = (s: string, n = 60) => (s.length > n ? `${s.slice(0, n - 1)}…` : s);

export default function EvaluationPage() {
  const project = useOutletContext<Project>();
  const pid = project.id;
  const questions = useQuestions(pid);
  const [scope, setScope] = useState("");
  const [runQid, setRunQid] = useState("");
  const qids = useMemo(() => (scope ? [scope] : []), [scope]);
  const overview = useOverview(pid, qids);

  const effectiveQid = scope || runQid || questions.data?.[0]?.id;
  const effectiveQuestion = questions.data?.find((q) => q.id === effectiveQid);
  const runs = useEvaluationRuns(pid, effectiveQid);
  const latestRun = runs.data?.find((r) => r.status === "completed" && r.metrics.holdout);

  return (
    <div className="scroll-thin h-full overflow-y-auto">
      <div className="mx-auto max-w-6xl space-y-3 p-4">
        <div className="flex flex-wrap items-center gap-3">
          <h1 className="text-[26px] leading-tight font-bold tracking-[-0.02em]">Evaluation</h1>
          <Select className="w-80" value={scope} onChange={(e) => setScope(e.target.value)} aria-label="Scope">
            <option value="">Whole project</option>
            {questions.data?.map((q) => (
              <option key={q.id} value={q.id}>
                {short(plainQuestion(q))} ({q.language})
              </option>
            ))}
          </Select>
          <span className="text-[12px] text-muted">{scope ? "Statistics for one question." : `Statistics pooled over all ${questions.data?.length ?? DASH} questions.`}</span>
        </div>

        {overview.isLoading ? (
          <LoadingBlock label="Computing statistics" />
        ) : overview.isError ? (
          <ErrorState error={overview.error} retry={() => overview.refetch()} />
        ) : overview.data ? (
          <>
            <Totals o={overview.data} />
            <StatusSection o={overview.data} />
            <QualitySection o={overview.data} latestRun={latestRun?.metrics.holdout ?? null} questionLabel={effectiveQuestion ? short(effectiveQuestion.text, 50) : DASH} />
            <ConfidenceSection o={overview.data} />
            <AgreementSection o={overview.data} />
            <EffortSection o={overview.data} />
          </>
        ) : null}

        <div className="flex items-center gap-2">
          {!scope && (
            <>
              <span className="text-[12px] text-muted">Question for runs and holdout detail</span>
              <Select className="w-80" value={effectiveQid ?? ""} onChange={(e) => setRunQid(e.target.value)} aria-label="Question">
                {questions.data?.map((q) => (
                  <option key={q.id} value={q.id}>
                    {short(plainQuestion(q))} ({q.language})
                  </option>
                ))}
              </Select>
            </>
          )}
        </div>
        <RunsSection pid={pid} questionId={effectiveQid} questionLabel={effectiveQuestion ? short(effectiveQuestion.text, 50) : DASH} canRun={project.my_role !== "viewer"} />
      </div>
    </div>
  );
}

// ------------------------------------------------------------------------------------------------ 2 totals
function Totals({ o }: { o: Overview }) {
  const t = o.totals;
  const d = o.denominators;
  return (
    <Section title="Totals" actions={<span className="text-[11.5px] text-faint">{d.answers}</span>}>
      <div className="grid grid-cols-2 gap-x-6 gap-y-3 sm:grid-cols-4 lg:grid-cols-7">
        <Metric label="Total answers" value={int(t.total)} sub={d.answers} hint={d.answers} />
        <Metric label="Human-annotated" value={int(t.human_annotated)} sub={`${pct(t.human_coverage)} of ${int(t.total)}`} hint="Answers with a human label (includes unsure and conflicts)" />
        <Metric label="Predicted" value={int(t.predicted)} sub={`${int(t.predicted_ok)} OK · ${int(t.predicted_bad)} BAD`} tone="accent" hint="Confident machine predictions on unlabelled answers" />
        <Metric label="Uncertain" value={int(t.uncertain)} sub="prediction withheld" hint="Unlabelled answers where the model did not commit to a label" />
        <Metric label="Unannotated" value={int(t.unannotated)} sub="no label, no prediction" />
        <Metric label="Coverage" value={pct(t.coverage)} sub={`human + predicted over ${int(t.total)}`} hint={d.coverage} />
        <Metric label="Conflicts" value={int(t.human_conflict)} sub="annotators disagree" tone={t.human_conflict > 0 ? "bad" : undefined} />
      </div>
    </Section>
  );
}

// ------------------------------------------------------------------------------------------------ 3 status
function StatusSection({ o }: { o: Overview }) {
  const groups: { title: string; rows: { key: string; label: string; bucket: Overview["totals"] }[] }[] = [
    { title: "Per question", rows: o.by_question.map((q) => ({ key: q.question_id, label: q.question, bucket: q as unknown as Overview["totals"] })) },
    { title: "Per language", rows: Object.entries(o.by_language).map(([k, b]) => ({ key: k, label: k, bucket: b as Overview["totals"] })) },
    { title: "Per source (human vs LLM)", rows: Object.entries(o.by_source).map(([k, b]) => ({ key: k, label: k, bucket: b as Overview["totals"] })) },
    { title: "Per LLM model", rows: Object.entries(o.by_model).map(([k, b]) => ({ key: k, label: k, bucket: b as Overview["totals"] })) },
  ];
  return (
    <Section title="Status breakdown" actions={<span className="text-[11.5px] text-faint">bars show share of the row's answers; predicted = hatched</span>}>
      <div className="mb-3">
        <StatusLegend />
      </div>
      <div className="space-y-4">
        {groups.map((g) => (
          <div key={g.title}>
            <div className="mb-1 text-[11.5px] font-medium text-muted">{g.title}</div>
            <StatusRows rows={g.rows} />
          </div>
        ))}
      </div>
    </Section>
  );
}

// ------------------------------------------------------------------------------------------------ 4 quality
function QualitySection({ o, latestRun, questionLabel }: { o: Overview; latestRun: HoldoutReport | null; questionLabel: string }) {
  const [tab, setTab] = useState<"pooled" | "run">("pooled");
  const pooled = o.holdout.pooled;
  const report = tab === "pooled" ? pooled : latestRun;
  return (
    <Section
      title="Prediction quality (holdout)"
      actions={
        <Tabs
          value={tab}
          onChange={setTab}
          items={[
            { value: "pooled", label: "Pooled in scope" },
            { value: "run", label: "Latest run of question" },
          ]}
        />
      }
    >
      <p className="mb-2 text-[12px] text-muted">
        {o.denominators.holdout}. Accuracy, precision, recall and F1 are computed over <em>covered</em> answers only (those where the model committed); accuracy_all counts uncertain predictions as wrong.
      </p>
      {tab === "run" && <div className="mb-2 text-[12px] text-faint">Question: {questionLabel}</div>}
      {!report ? (
        <EmptyState title={tab === "pooled" ? "No holdout metrics yet" : "No completed run with holdout metrics for this question"}>Holdout needs several human OK/BAD labels and an evaluation run.</EmptyState>
      ) : (
        <HoldoutDetail r={report} />
      )}
      <div className="mt-4">
        <div className="mb-1 text-[11.5px] font-medium text-muted">Per question (latest run of each)</div>
        <p className="mb-2 text-[11.5px] text-muted">
          Leave-one-out tests on the answers you chose to label, which are often whole clusters and the easy cases, so it runs optimistic. The <b>random audit</b> columns score
          a uniformly random sample of answers nobody had labelled (Review queue → Random audit): that is the estimate to trust.
        </p>
        {o.holdout.by_question.length === 0 ? (
          <div className="text-[12px] text-faint">No evaluated questions.</div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-[12px]">
              <thead className="text-left text-[11px] text-faint">
                <tr className="border-b border-line">
                  <th className="py-1 pr-2 font-medium">Question</th>
                  <th className="px-2 text-right font-medium" title="held-out human-labelled answers">Evaluated</th>
                  <th className="px-2 text-right font-medium" title="held-out answers where the model committed">Covered</th>
                  <th className="px-2 text-right font-medium">Coverage</th>
                  <th className="px-2 text-right font-medium" title="over covered">Accuracy</th>
                  <th className="px-2 text-right font-medium">Macro F1</th>
                  <th className="px-2 text-right font-medium" title="random audit sample: labelled / drawn">Audit n</th>
                  <th className="px-2 text-right font-medium" title="random audit: accuracy with uncertain counted wrong, 95% Wilson interval">Audit accuracy</th>
                </tr>
              </thead>
              <tbody>
                {o.holdout.by_question.map((q) => (
                  <tr key={q.evaluation_run_id} className="border-b border-line">
                    <td className="max-w-md truncate py-1 pr-2" title={q.question}>
                      {q.question}
                    </td>
                    <td className="tabular px-2 text-right font-mono">{int(q.evaluated)}</td>
                    <td className="tabular px-2 text-right font-mono">{int(q.covered)}</td>
                    <td className="tabular px-2 text-right font-mono" title={`${q.covered} of ${q.evaluated}`}>{pct(q.coverage)}</td>
                    <td className="tabular px-2 text-right font-mono" title={`over ${q.covered} covered`}>{num(q.accuracy)}</td>
                    <td className="tabular px-2 text-right font-mono">{num(q.macro_f1)}</td>
                    <td className="tabular px-2 text-right font-mono">{q.audit ? `${q.audit.labelled ?? 0}/${q.audit.sample_size}` : "—"}</td>
                    <td className="tabular px-2 text-right font-mono" title={q.audit?.accuracy_all_ci95 ? `95% CI ${pct(q.audit.accuracy_all_ci95[0])}–${pct(q.audit.accuracy_all_ci95[1])}` : undefined}>
                      {q.audit && q.audit.accuracy_all != null ? (
                        <>
                          {pct(q.audit.accuracy_all)} <span className="text-muted">[{pct(q.audit.accuracy_all_ci95?.[0] ?? null)}–{pct(q.audit.accuracy_all_ci95?.[1] ?? null)}]</span>
                        </>
                      ) : (
                        "—"
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </Section>
  );
}

function HoldoutDetail({ r }: { r: HoldoutReport }) {
  const c = r.confusion;
  const pos = c.positive === "BAD" ? "BAD" : "OK";
  const neg = pos === "OK" ? "BAD" : "OK";
  // Rows: true class. Columns: predicted class. tp/fn belong to the positive true class, fp/tn to the negative one.
  const cell = (truth: string, pred: string) => (truth === pos ? (pred === pos ? c.tp : c.fn) : pred === pos ? c.fp : c.tn);
  return (
    <div className="space-y-4">
      <div className="grid grid-cols-2 gap-x-6 gap-y-3 sm:grid-cols-3 lg:grid-cols-6">
        <Metric label="Evaluated" value={int(r.evaluated)} sub="held-out human-labelled" />
        <Metric label="Covered" value={int(r.covered)} sub={`of ${int(r.evaluated)} evaluated`} />
        <Metric label="Coverage" value={pct(r.coverage)} sub={`${int(r.covered)} / ${int(r.evaluated)}`} />
        <Metric label="Accuracy" value={num(r.accuracy)} sub={`over ${int(r.covered)} covered`} tone="accent" />
        <Metric label="Accuracy (all)" value={num(r.accuracy_all)} sub={`over ${int(r.evaluated)}, uncertain = wrong`} />
        <Metric label="Macro F1" value={num(r.macro_f1)} sub="mean of per-class F1" />
      </div>

      <div className="grid gap-4 lg:grid-cols-2">
        <div>
          <div className="mb-1 text-[11.5px] font-medium text-muted">Per class</div>
          <table className="w-full text-[12px]">
            <thead className="text-left text-[11px] text-faint">
              <tr className="border-b border-line">
                <th className="py-1 font-medium">Class</th>
                <th className="text-right font-medium">Precision</th>
                <th className="text-right font-medium">Recall</th>
                <th className="text-right font-medium">F1</th>
                <th className="text-right font-medium">Support</th>
              </tr>
            </thead>
            <tbody>
              {r.per_class ? (
                Object.entries(r.per_class).map(([k, v]) => (
                  <tr key={k} className="border-b border-line">
                    <td className="py-1 font-mono">{k}</td>
                    <td className="tabular text-right font-mono">{num(v.precision)}</td>
                    <td className="tabular text-right font-mono">{num(v.recall)}</td>
                    <td className="tabular text-right font-mono">{num(v.f1)}</td>
                    <td className="tabular text-right font-mono">{int(v.support)}</td>
                  </tr>
                ))
              ) : (
                <tr>
                  <td colSpan={5} className="py-2 text-faint">No per-class metrics.</td>
                </tr>
              )}
            </tbody>
          </table>
          <p className="mt-1.5 text-[11.5px] text-faint">
            Precision of a class: of covered answers the model predicted as that class, the share that humans labelled that class. Recall: of covered answers humans labelled that class, the share the model predicted as it. Support = covered answers truly in the class. Uncertain answers are in neither.
          </p>
        </div>

        <div>
          <div className="mb-1 text-[11.5px] font-medium text-muted">Confusion matrix (rows: human label, columns: model)</div>
          <table className="w-full text-center text-[12px]">
            <thead className="text-[11px] text-faint">
              <tr className="border-b border-line">
                <th />
                <th className="py-1 font-medium">pred {pos}</th>
                <th className="font-medium">pred {neg}</th>
                <th className="font-medium">uncertain</th>
              </tr>
            </thead>
            <tbody>
              {[pos, neg].map((truth, i) => (
                <tr key={truth} className="border-b border-line">
                  <th className="py-1.5 text-left font-mono font-medium">true {truth}</th>
                  <td className={cx("tabular font-mono", truth === pos ? "text-ok" : "text-bad")}>{int(cell(truth, pos))}</td>
                  <td className={cx("tabular font-mono", truth === pos ? "text-bad" : "text-ok")}>{int(cell(truth, neg))}</td>
                  {i === 0 && (
                    <td rowSpan={2} className="tabular border-l border-line font-mono text-muted" title="The report gives one uncertain total; it is not split by true class.">
                      {int(r.uncertain)}
                    </td>
                  )}
                </tr>
              ))}
            </tbody>
          </table>
          <p className="mt-1 text-[11.5px] text-faint">Uncertain is one total across both true classes. Method: {r.holdout_method ?? DASH}</p>
        </div>
      </div>

      <div>
        <div className="mb-1 text-[11.5px] font-medium text-muted">Calibration (confidence bin vs observed accuracy, over covered answers in the bin)</div>
        {!r.calibration?.length ? (
          <div className="text-[12px] text-faint">No calibration data.</div>
        ) : (
          <table className="w-full text-[12px]">
            <thead className="text-left text-[11px] text-faint">
              <tr className="border-b border-line">
                <th className="py-1 font-medium">Bin</th>
                <th className="text-right font-medium">Count</th>
                <th className="text-right font-medium">Mean confidence</th>
                <th className="text-right font-medium">Accuracy</th>
                <th className="w-48 pl-3 font-medium">Accuracy (bar) vs mean confidence (tick)</th>
              </tr>
            </thead>
            <tbody>
              {r.calibration.map((b) => (
                <tr key={b.bin.join("-")} className="border-b border-line">
                  <td className="tabular py-1 font-mono">{b.bin[0].toFixed(1)}–{b.bin[1].toFixed(1)}</td>
                  <td className="tabular text-right font-mono">{int(b.count)}</td>
                  <td className="tabular text-right font-mono">{num(b.mean_confidence)}</td>
                  <td className="tabular text-right font-mono">{num(b.accuracy)}</td>
                  <td className="pl-3">
                    <div className="relative h-2 rounded-sm bg-surface-2">
                      {b.accuracy !== null && <div className="absolute inset-y-0 left-0 bg-ink" style={{ width: `${b.accuracy * 100}%` }} />}
                      {b.mean_confidence !== null && <div className="absolute -inset-y-0.5 w-px bg-fg" style={{ left: `${b.mean_confidence * 100}%` }} />}
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>
    </div>
  );
}

// ------------------------------------------------------------------------------------------------ 5 confidence
function ConfidenceSection({ o }: { o: Overview }) {
  const h = o.confidence_histogram;
  const total = h.counts.reduce((a, b) => a + b, 0);
  const labels = h.counts.map((_, i) => `${(h.bins[i] ?? 0).toFixed(1)}–${(h.bins[i + 1] ?? 1).toFixed(1)}`);
  return (
    <Section title="Confidence distribution" actions={<span className="text-[11.5px] text-faint">over {h.denominator}: {int(total)}</span>}>
      {total === 0 ? (
        <EmptyState title="No committed predictions in scope" className="py-4" />
      ) : (
        <div>
          <MiniBars counts={h.counts} labels={labels} height={80} />
          <div className="mt-1 flex gap-0.5 text-center font-mono text-[10px] text-faint">
            {h.counts.map((c, i) => (
              <div key={i} className="min-w-0 flex-1">
                <div className="tabular text-muted">{int(c)}</div>
                {(h.bins[i] ?? 0).toFixed(1)}
              </div>
            ))}
          </div>
        </div>
      )}
    </Section>
  );
}

// ------------------------------------------------------------------------------------------------ 6 agreement
function AgreementSection({ o }: { o: Overview }) {
  const a = o.agreement;
  const names = new Map(a.annotators.map((x) => [x.user_id, x.username]));
  const who = (id: string) => names.get(id) ?? id;
  const k = a.fleiss.kappa;
  return (
    <Section title="Inter-annotator agreement" actions={<span className="text-[11.5px] text-faint">answers labelled by 2 or more annotators: {int(a.multi_annotated_items)}</span>}>
      {a.fleiss.items === 0 && a.pairs.length === 0 ? (
        <EmptyState title="Not enough overlapping annotations" className="py-4">
          Agreement needs at least 2 annotators who labelled the same answers. {a.note}
        </EmptyState>
      ) : (
        <div className="space-y-3">
          <div className="grid grid-cols-2 gap-x-6 gap-y-3 sm:grid-cols-5">
            <Metric label="Fleiss' kappa" value={num(k, 3)} sub={k === null ? "undefined for these ratings" : `${kappaBand(k)} (Landis & Koch)`} tone="accent" />
            <Metric label="Items" value={int(a.fleiss.items)} sub="answers with 2+ ratings" />
            <Metric label="Ratings" value={int(a.fleiss.ratings)} sub="labels across those items" />
            <Metric label="Observed agreement" value={num(a.fleiss.observed_agreement, 3)} sub={`mean over ${int(a.fleiss.items)} items`} />
            <Metric label="Expected by chance" value={num(a.fleiss.expected_agreement, 3)} sub="from label marginals" />
          </div>
          {a.note && <p className="text-[11.5px] text-faint">{a.note}</p>}
          {a.pairs.length > 0 && (
            <table className="w-full text-[12px]">
              <thead className="text-left text-[11px] text-faint">
                <tr className="border-b border-line">
                  <th className="py-1 font-medium">Annotator pair</th>
                  <th className="text-right font-medium">Shared items</th>
                  <th className="text-right font-medium">Raw agreement</th>
                  <th className="text-right font-medium">Cohen's kappa</th>
                </tr>
              </thead>
              <tbody>
                {a.pairs.map((p) => (
                  <tr key={p.annotators.join("|")} className="border-b border-line">
                    <td className="py-1">{who(p.annotators[0])} · {who(p.annotators[1])}</td>
                    <td className="tabular text-right font-mono">{int(p.shared_items)}</td>
                    <td className="tabular text-right font-mono" title={`share of ${p.shared_items} shared items with the same label`}>{pct(p.raw_agreement)}</td>
                    <td className="tabular text-right font-mono">{num(p.cohens_kappa, 3)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </div>
      )}
      <div className="mt-3 flex flex-wrap items-center gap-1.5 border-t border-line pt-2 text-[12px]">
        <span className="text-muted">Annotators:</span>
        {a.annotators.length === 0 ? <span className="text-faint">none yet</span> : a.annotators.map((x) => <Badge key={x.user_id}>{x.username} · {int(x.labels)} labels</Badge>)}
        <span className="ml-auto text-muted">Conflicting answers: <span className="tabular font-mono">{int(a.conflicts)}</span></span>
      </div>
      <p className="mt-1.5 text-[11px] text-faint">Interpretation scale (Landis &amp; Koch 1977, a convention, not a test): &lt;0 poor · 0–0.20 slight · 0.21–0.40 fair · 0.41–0.60 moderate · 0.61–0.80 substantial · 0.81–1 almost perfect.</p>
    </Section>
  );
}

// ------------------------------------------------------------------------------------------------ 7 effort
function EffortSection({ o }: { o: Overview }) {
  const a = o.activity;
  const days = a.per_day;
  return (
    <Section title="Annotation effort" actions={<span className="text-[11.5px] text-faint">for comparing cluster-based and sequential annotation</span>}>
      {a.operations === 0 ? (
        <EmptyState title="No annotation activity in scope" className="py-4" />
      ) : (
        <div className="space-y-3">
          <div className="grid grid-cols-2 gap-x-6 gap-y-3 sm:grid-cols-5">
            <Metric label="Operations" value={int(a.operations)} sub="annotation actions" />
            <Metric label="Labels set" value={int(a.labels_set)} sub="answers labelled" />
            <Metric label="Bulk operations" value={int(a.bulk_operations)} sub={`of ${int(a.operations)} operations`} />
            <Metric label="Labels from bulk" value={int(a.labels_from_bulk)} sub={`of ${int(a.labels_set)} labels`} />
            <Metric label="Answers / operation" value={num(a.mean_answers_per_operation)} sub={`mean over ${int(a.operations)} operations`} />
          </div>
          <div>
            <div className="mb-1 text-[11.5px] font-medium text-muted">Labels per day</div>
            {days.length === 0 ? (
              <div className="text-[12px] text-faint">No dated activity.</div>
            ) : (
              <>
                <MiniBars counts={days.map((d) => d.labels)} labels={days.map((d) => d.date)} height={56} />
                <div className="mt-0.5 flex justify-between font-mono text-[10px] text-faint">
                  <span>{days[0]?.date}</span>
                  <span>peak {int(Math.max(...days.map((d) => d.labels)))}/day</span>
                  <span>{days[days.length - 1]?.date}</span>
                </div>
              </>
            )}
          </div>
        </div>
      )}
    </Section>
  );
}
