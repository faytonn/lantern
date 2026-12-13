import { useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef } from "react";

import { keys, useJobs } from "@/hooks/queries";
import type { Job, JobType } from "@/types/api";

const AFFECTS: Record<JobType, string[]> = {
  import: ["questions", "dataset-stats", "imports", "answers", "groups", "relations"],
  embedding: ["embeddings"],
  projection: ["projections"],
  clustering: ["projections", "clusters"],
  evaluation: ["predictions", "overview", "review", "runs", "answers", "answer-detail"],
};

/** Polls jobs and refreshes whatever a finished job changed. Returns active jobs for the status bar. */
export function useJobWatcher(pid: string): { active: Job[]; recent: Job[] } {
  const qc = useQueryClient();
  const jobs = useJobs(pid);
  const seen = useRef<Map<string, string>>(new Map());

  useEffect(() => {
    for (const job of jobs.data ?? []) {
      const before = seen.current.get(job.id);
      if (before && before !== job.status && (job.status === "completed" || job.status === "failed")) {
        for (const k of AFFECTS[job.job_type]) qc.invalidateQueries({ queryKey: ["project", pid, k] });
        qc.invalidateQueries({ queryKey: keys.project(pid) });
      }
      seen.current.set(job.id, job.status);
    }
  }, [jobs.data, pid, qc]);

  const all = jobs.data ?? [];
  return { active: all.filter((j) => j.status === "pending" || j.status === "running"), recent: all };
}
