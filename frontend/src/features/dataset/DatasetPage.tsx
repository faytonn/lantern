import { Upload } from "lucide-react";
import { useState } from "react";
import { useOutletContext } from "react-router";

import { Button, ErrorState, LoadingBlock, Metric, Section } from "@/components/ui";
import { useDatasetStats } from "@/hooks/queries";
import type { Project } from "@/types/api";

import { AnswerBrowser } from "./AnswerBrowser";
import { EmbeddingsPanel } from "./EmbeddingsPanel";
import { ImportDialog } from "./ImportDialog";
import { ImportHistory } from "./ImportHistory";
import { QuestionsPanel } from "./QuestionsPanel";
import { RelationsPanel } from "./RelationsPanel";
import { BarRows, fmtNum } from "./shared";

export default function DatasetPage() {
  const project = useOutletContext<Project>();
  const pid = project.id;
  const canWrite = project.my_role !== "viewer";
  const stats = useDatasetStats(pid);
  const [importing, setImporting] = useState(false);

  const s = stats.data;
  const dupShare = s && s.answers ? ((s.duplicates / s.answers) * 100).toFixed(1) : null;

  return (
    <div className="h-full overflow-y-auto">
      <div className="mx-auto flex max-w-[1200px] flex-col gap-3 p-4">
        <div className="flex items-center justify-between gap-2">
          <h1 className="text-[26px] leading-tight font-bold tracking-[-0.02em]">Dataset</h1>
          {canWrite && (
            <Button variant="primary" icon={<Upload className="size-3.5" />} onClick={() => setImporting(true)}>
              Import data
            </Button>
          )}
        </div>

        <Section title="Statistics">
          {stats.isLoading ? (
            <LoadingBlock label="Loading statistics" />
          ) : stats.isError ? (
            <ErrorState error={stats.error} retry={() => stats.refetch()} />
          ) : s ? (
            <div className="grid grid-cols-2 gap-x-6 gap-y-4 md:grid-cols-4 xl:grid-cols-6">
              <Metric label="Questions" value={fmtNum(s.questions)} />
              <Metric label="Answers" value={fmtNum(s.answers)} sub={`in ${fmtNum(s.questions)} questions`} />
              <Metric label="Duplicates" value={fmtNum(s.duplicates)} sub={dupShare ? `${dupShare}% of answers` : undefined} tone={s.duplicates ? "unsure" : undefined} />
              <Metric label="Mean length" value={fmtNum(s.answer_length.mean)} sub="characters per answer" />
              <Metric label="Min length" value={fmtNum(s.answer_length.min)} sub="characters" />
              <Metric label="Max length" value={fmtNum(s.answer_length.max)} sub="characters" />
              <div className="col-span-2">
                <div className="mb-1 text-[11.5px] text-muted">By language</div>
                <BarRows data={s.by_language} />
              </div>
              <div className="col-span-2">
                <div className="mb-1 text-[11.5px] text-muted">By source</div>
                <BarRows data={s.by_source} />
              </div>
              <div className="col-span-2">
                <div className="mb-1 text-[11.5px] text-muted">By LLM model</div>
                <BarRows data={s.by_model} empty="no model names recorded" />
              </div>
            </div>
          ) : null}
        </Section>

        <Section title="Import history" bodyClassName="p-0">
          <ImportHistory pid={pid} />
        </Section>

        <Section title="Embeddings">
          <EmbeddingsPanel pid={pid} canWrite={canWrite} />
        </Section>

        <QuestionsPanel project={project} />
        <RelationsPanel project={project} />
        <AnswerBrowser project={project} />
      </div>

      {canWrite && <ImportDialog pid={pid} open={importing} onOpenChange={setImporting} />}
    </div>
  );
}
