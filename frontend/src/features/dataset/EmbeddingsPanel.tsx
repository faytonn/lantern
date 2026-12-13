import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { Button, Checkbox, EmptyState, ErrorState, LoadingBlock, ProgressBar, Select } from "@/components/ui";
import { useToast } from "@/components/ui/toast";
import { keys, useEmbeddingCoverage, useEmbeddingModels } from "@/hooks/queries";
import { api, errorMessage } from "@/services/api";
import type { Job } from "@/types/api";

import { fmtDate, td, th } from "./shared";

export function EmbeddingsPanel({ pid, canWrite }: { pid: string; canWrite: boolean }) {
  const qc = useQueryClient();
  const toast = useToast();
  const coverage = useEmbeddingCoverage(pid);
  const models = useEmbeddingModels();
  const [model, setModel] = useState("");
  const [force, setForce] = useState(false);
  const [project, setProject] = useState(true);
  const [busy, setBusy] = useState(false);

  const chosen = model || models.data?.find((m) => m.is_default)?.name || models.data?.[0]?.name || "";

  const generate = async () => {
    if (!chosen) return;
    setBusy(true);
    try {
      await api.post<Job>(`/projects/${pid}/embeddings`, { model: chosen, force, then_project: project });
      toast({ tone: "ok", message: `Embedding job queued for ${chosen}` });
      qc.invalidateQueries({ queryKey: keys.jobs(pid) });
    } catch (e) {
      toast({ tone: "error", message: errorMessage(e) });
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="flex flex-col gap-3">
      {coverage.isLoading ? (
        <LoadingBlock label="Loading embedding coverage" />
      ) : coverage.isError ? (
        <ErrorState error={coverage.error} retry={() => coverage.refetch()} />
      ) : !coverage.data?.length ? (
        <EmptyState title="No embeddings yet" className="py-5">
          Embeddings are needed for projections, clustering and predictions.
        </EmptyState>
      ) : (
        <div className="scroll-thin overflow-x-auto">
          <table className="w-full text-[12.5px]">
            <thead>
              <tr className="border-b border-line">
                <th className={th}>Model</th>
                <th className={th}>Version</th>
                <th className={`${th} text-right`}>Dims</th>
                <th className={th}>Embedded / total</th>
                <th className={th}>Last generated</th>
              </tr>
            </thead>
            <tbody>
              {coverage.data.map((c) => (
                <tr key={`${c.model_name}:${c.model_version}`} className="border-b border-line/60">
                  <td className={td}>{c.model_name}</td>
                  <td className={`${td} font-mono text-[11.5px] text-muted`}>{c.model_version}</td>
                  <td className={`${td} tabular text-right font-mono`}>{c.dimensions}</td>
                  <td className={td}>
                    <div className="flex min-w-40 items-center gap-2">
                      <ProgressBar value={c.total_answers ? c.embedded / c.total_answers : 0} tone={c.embedded >= c.total_answers ? "ok" : "accent"} className="w-24" />
                      <span className="tabular font-mono text-[11.5px]">
                        {c.embedded.toLocaleString()} / {c.total_answers.toLocaleString()}
                      </span>
                    </div>
                  </td>
                  <td className={`${td} tabular whitespace-nowrap`}>{fmtDate(c.last_generated_at)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {canWrite && (
        <div className="flex flex-wrap items-end gap-3 border-t border-line pt-3">
          <label className="flex flex-col gap-1">
            <span className="text-[12px] font-medium text-muted">Model</span>
            <Select value={chosen} onChange={(e) => setModel(e.target.value)} className="w-64" disabled={models.isLoading}>
              {(models.data ?? []).map((m) => (
                <option key={m.name} value={m.name}>
                  {m.name}
                  {m.multilingual ? " (multilingual)" : ""}
                  {m.is_default ? " - default" : ""}
                </option>
              ))}
            </Select>
          </label>
          <Checkbox checked={force} onChange={setForce} label="Regenerate existing" className="h-8" />
          <Checkbox checked={project} onChange={setProject} label="Also compute projection" className="h-8" />
          <Button variant="primary" onClick={generate} loading={busy} disabled={!chosen}>
            Generate embeddings
          </Button>
          {models.isError && <span className="text-[12px] text-bad">{errorMessage(models.error)}</span>}
        </div>
      )}
    </div>
  );
}
