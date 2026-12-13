import { useQuery } from "@tanstack/react-query";
import { ChevronDown, ChevronRight } from "lucide-react";
import { Fragment, useState } from "react";

import { Badge, EmptyState, ErrorState, LoadingBlock, ProgressBar } from "@/components/ui";
import { keys, useJobs } from "@/hooks/queries";
import { api } from "@/services/api";
import type { DatasetImport, JobStatus } from "@/types/api";

import { fmtDate, td, th } from "./shared";

const TONE: Record<JobStatus, "neutral" | "accent" | "ok" | "bad" | "unsure"> = {
  pending: "neutral",
  running: "accent",
  completed: "ok",
  failed: "bad",
  cancelled: "unsure",
};

export function ImportHistory({ pid }: { pid: string }) {
  const imports = useQuery({
    queryKey: keys.imports(pid),
    queryFn: () => api.get<DatasetImport[]>(`/projects/${pid}/imports`),
    refetchInterval: (q) => (q.state.data?.some((i) => i.status === "pending" || i.status === "running") ? 1500 : false),
  });
  const jobs = useJobs(pid);
  const [open, setOpen] = useState<string | null>(null);

  if (imports.isLoading) return <LoadingBlock label="Loading import history" />;
  if (imports.isError) return <ErrorState error={imports.error} retry={() => imports.refetch()} />;
  const rows = imports.data ?? [];
  if (!rows.length) return <EmptyState title="No imports yet">Use "Import data" to load questions and answers from a file.</EmptyState>;

  return (
    <div className="scroll-thin overflow-x-auto">
      <table className="w-full text-[12.5px]">
        <thead>
          <tr className="border-b border-line">
            <th className={th} />
            <th className={th}>File</th>
            <th className={th}>Format</th>
            <th className={th}>Status</th>
            <th className={th}>Created</th>
            <th className={`${th} text-right`}>Answers</th>
            <th className={`${th} text-right`}>Duplicates</th>
            <th className={`${th} text-right`}>Skipped</th>
            <th className={`${th} text-right`}>Errors</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((r) => {
            const live = r.status === "pending" || r.status === "running";
            const job = live && r.job_id ? jobs.data?.find((j) => j.id === r.job_id) : undefined;
            const skipped = (r.stats.answers_skipped_existing ?? 0) + (r.stats.answers_skipped_invalid ?? 0) + (r.stats.duplicates_skipped ?? 0);
            const expandable = r.errors.length > 0;
            return (
              <Fragment key={r.id}>
                <tr className="border-b border-line/60">
                  <td className={td}>
                    {expandable && (
                      <button aria-label="Toggle errors" onClick={() => setOpen(open === r.id ? null : r.id)} className="text-muted hover:text-fg">
                        {open === r.id ? <ChevronDown className="size-3.5" /> : <ChevronRight className="size-3.5" />}
                      </button>
                    )}
                  </td>
                  <td className={`${td} max-w-64 truncate`} title={r.filename}>
                    {r.filename}
                  </td>
                  <td className={td}>{r.file_format}</td>
                  <td className={td}>
                    <div className="flex min-w-28 flex-col gap-1">
                      <Badge tone={TONE[r.status]} className="w-fit">
                        {r.status}
                      </Badge>
                      {live && <ProgressBar value={job?.progress ?? 0} />}
                      {live && job?.message && <span className="truncate text-[11px] text-faint">{job.message}</span>}
                    </div>
                  </td>
                  <td className={`${td} tabular whitespace-nowrap`}>{fmtDate(r.created_at)}</td>
                  <td className={`${td} tabular text-right font-mono`}>{r.stats.answers_created ?? 0}</td>
                  <td className={`${td} tabular text-right font-mono`}>{r.stats.duplicates_found ?? 0}</td>
                  <td className={`${td} tabular text-right font-mono`}>{skipped}</td>
                  <td className={`${td} tabular text-right font-mono ${r.errors.length ? "text-bad" : ""}`}>{r.errors.length}</td>
                </tr>
                {open === r.id && (
                  <tr className="border-b border-line/60 bg-surface-2">
                    <td />
                    <td colSpan={8} className="px-2 py-1.5">
                      <ul className="max-h-40 overflow-y-auto text-[12px]">
                        {r.errors.map((er, i) => (
                          <li key={i} className="text-bad">
                            {er.row !== undefined && <span className="mr-1 font-mono text-faint">row {er.row}</span>}
                            {er.message}
                          </li>
                        ))}
                      </ul>
                    </td>
                  </tr>
                )}
              </Fragment>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}
