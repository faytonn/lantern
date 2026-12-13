// Scores of answer-generating systems (LLMs or other models), with how much of each score rests on human labels.
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Upload } from "lucide-react";
import { useState } from "react";
import { useOutletContext } from "react-router";

import { plainQuestion } from "@/components/QuestionText";
import { Badge, Button, Checkbox, Dialog, EmptyState, ErrorState, Field, Input, LoadingBlock, Section, Select, Tooltip } from "@/components/ui";
import { useToast } from "@/components/ui/toast";
import { keys, useDatasetStats, useQuestions } from "@/hooks/queries";
import { api, errorMessage } from "@/services/api";
import type { DatasetImport, Project, SystemScore, SystemScores } from "@/types/api";

const pct = (v: number | null | undefined) => (v === null || v === undefined ? "—" : `${(v * 100).toFixed(1)}%`);

export default function SystemsPage() {
  const project = useOutletContext<Project>();
  const pid = project.id;
  const questions = useQuestions(pid);
  const stats = useDatasetStats(pid);
  const [questionId, setQuestionId] = useState("");
  const [language, setLanguage] = useState("");
  const [submitOpen, setSubmitOpen] = useState(false);
  const scores = useQuery({
    queryKey: ["project", pid, "overview", "systems", questionId, language],
    queryFn: () => api.get<SystemScores>(`/projects/${pid}/systems`, { question_ids: questionId ? [questionId] : undefined, language: language || undefined }),
  });

  return (
    <div className="scroll-thin h-full overflow-y-auto">
      <div className="mx-auto max-w-6xl space-y-4 px-5 py-5">
        <div className="flex flex-wrap items-end justify-between gap-3">
          <div>
            <h1 className="text-[26px] leading-tight font-bold tracking-[-0.02em]">System scores</h1>
            <p className="mt-0.5 max-w-3xl text-[12.5px] text-muted">
              Every answer-generating system (an LLM or any model whose answers you imported) gets a score and a validation level. Answers a human already judged count directly; the others are estimated from their similarity to judged answers. Scores update whenever annotators label more answers.
            </p>
          </div>
          {project.my_role !== "viewer" && (
            <Button variant="primary" icon={<Upload className="size-3.5" />} onClick={() => setSubmitOpen(true)}>
              Submit system output
            </Button>
          )}
        </div>

        <div className="flex flex-wrap gap-2">
          <Select value={questionId} onChange={(e) => setQuestionId(e.target.value)} className="w-80" aria-label="Question">
            <option value="">All questions</option>
            {(questions.data ?? []).map((q) => (
              <option key={q.id} value={q.id}>
                [{q.language}] {plainQuestion(q).slice(0, 80)}
              </option>
            ))}
          </Select>
          <Select value={language} onChange={(e) => setLanguage(e.target.value)} className="w-40" aria-label="Language">
            <option value="">All languages</option>
            {Object.keys(stats.data?.by_language ?? {}).map((l) => (
              <option key={l} value={l}>
                {l}
              </option>
            ))}
          </Select>
        </div>

        <Section title="Leaderboard" bodyClassName="p-0">
          {scores.isLoading ? (
            <LoadingBlock />
          ) : scores.error ? (
            <ErrorState error={scores.error} retry={scores.refetch} />
          ) : !scores.data?.systems.length ? (
            <EmptyState title="No answers in this scope" />
          ) : (
            <table className="w-full text-[12.5px]">
              <thead className="border-b border-line bg-surface-2 text-left text-[11px] tracking-wide text-faint uppercase">
                <tr>
                  <th className="px-3 py-2 font-medium">System</th>
                  <th className="px-3 py-2 text-right font-medium">Answers</th>
                  <th className="px-3 py-2 text-right font-medium">
                    <Tooltip content={scores.data.definitions.score}>
                      <span className="cursor-help">Score</span>
                    </Tooltip>
                  </th>
                  <th className="px-3 py-2 font-medium">
                    <Tooltip content={scores.data.definitions.bounds}>
                      <span className="cursor-help">Range if unscored were BAD … OK</span>
                    </Tooltip>
                  </th>
                  <th className="w-64 px-3 py-2 font-medium">
                    <Tooltip content={scores.data.definitions.validation_level}>
                      <span className="cursor-help">Validation level</span>
                    </Tooltip>
                  </th>
                  <th className="px-3 py-2 text-right font-medium">Validated · estimated · unscored</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-line">
                {scores.data.systems.map((s) => (
                  <SystemRow key={s.system} s={s} />
                ))}
              </tbody>
            </table>
          )}
        </Section>
        <p className="text-[11.5px] leading-relaxed text-faint">
          Score = (human OK + predicted OK) ÷ (validated + estimated answers). Validation level = answers with a human OK/BAD consensus ÷ all of the system's answers. Unscored answers are those marked unsure, with conflicting annotators, or whose prediction was uncertain; the range shows the score over all answers if every unscored answer turned out BAD or OK. Similarity-based estimates are a heuristic: check the holdout accuracy on the Evaluation page.
        </p>
      </div>
      {submitOpen && <SubmitDialog pid={pid} onClose={() => setSubmitOpen(false)} />}
    </div>
  );
}

function SystemRow({ s }: { s: SystemScore }) {
  const n = s.total || 1;
  return (
    <tr className="hover:bg-surface-2">
      <td className="px-3 py-2.5 font-medium">{s.system}</td>
      <td className="tabular px-3 py-2.5 text-right">{s.total.toLocaleString()}</td>
      <td className="tabular px-3 py-2.5 text-right font-mono text-[14px] font-medium">{pct(s.score)}</td>
      <td className="tabular px-3 py-2.5 font-mono text-[11.5px] text-muted">
        {pct(s.score_lower)} … {pct(s.score_upper)}
      </td>
      <td className="px-3 py-2.5">
        <div className="flex items-center gap-2">
          <div className="flex h-2 flex-1 overflow-hidden bg-surface-3" title={`human-validated ${s.validated} · estimated ${s.estimated} · unscored ${s.unscored}`}>
            <div className="bg-ink" style={{ width: `${(s.validated / n) * 100}%` }} />
            <div className="bg-ink/30" style={{ width: `${(s.estimated / n) * 100}%` }} />
          </div>
          <span className="tabular w-14 text-right font-mono text-[11.5px]">{pct(s.validation_level)}</span>
        </div>
      </td>
      <td className="tabular px-3 py-2.5 text-right text-muted">
        {s.validated} · {s.estimated} · {s.unscored}
        {s.human_conflict > 0 && <Badge tone="bad" className="ml-2">{s.human_conflict} conflicts</Badge>}
      </td>
    </tr>
  );
}

function SubmitDialog({ pid, onClose }: { pid: string; onClose: () => void }) {
  const qc = useQueryClient();
  const toast = useToast();
  const [file, setFile] = useState<File | null>(null);
  const [system, setSystem] = useState("");
  const [pipeline, setPipeline] = useState(true);
  const submit = useMutation({
    mutationFn: () => {
      const form = new FormData();
      form.append("file", file!);
      form.append("options", JSON.stringify({ system_name: system.trim(), auto_pipeline: pipeline, duplicate_strategy: "keep" }));
      return api.upload<DatasetImport>(`/projects/${pid}/imports`, form);
    },
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: keys.imports(pid) });
      qc.invalidateQueries({ queryKey: keys.jobs(pid) });
      toast({ message: `Importing answers of ${system}. Scores appear once they are embedded and predicted.`, tone: "info" });
      onClose();
    },
    onError: (e) => toast({ message: errorMessage(e), tone: "error" }),
  });
  return (
    <Dialog
      open
      onOpenChange={(o) => !o && onClose()}
      title="Submit system output"
      description="Upload one system's answers to questions in this project. Questions are matched by id or identical text; new questions are created."
      footer={
        <>
          <Button onClick={onClose}>Cancel</Button>
          <Button variant="primary" disabled={!file || !system.trim()} loading={submit.isPending} onClick={() => submit.mutate()}>
            Import and score
          </Button>
        </>
      }
    >
      <div className="space-y-3">
        <Field label="System name" hint="Shown on the leaderboard; stored as the answers' model">
          <Input value={system} onChange={(e) => setSystem(e.target.value)} maxLength={255} placeholder="e.g. my-rag-pipeline-v2" />
        </Field>
        <Field label="Answers file" hint="Same formats as dataset import: Lantern JSON, CSV/TSV or HTML">
          <input type="file" accept=".json,.csv,.tsv,.html,.htm" onChange={(e) => setFile(e.target.files?.[0] ?? null)} className="text-[12.5px]" />
        </Field>
        <Checkbox checked={pipeline} onChange={setPipeline} label="Embed and project the new answers right away" />
        <p className="text-[11.5px] text-faint">Duplicates are kept, so identical answers from different systems are all scored.</p>
      </div>
    </Dialog>
  );
}
