import { Loader2 } from "lucide-react";
import { NavLink, Outlet, useParams } from "react-router";

import { TopBar } from "@/components/AppShell";
import { Badge, ErrorState, LoadingBlock, Tooltip, cx } from "@/components/ui";
import { useProject } from "@/hooks/queries";
import { useJobWatcher } from "@/hooks/useJobWatcher";
import type { Job } from "@/types/api";

const NAV = [
  { to: "explore", label: "Explorer" },
  { to: "data", label: "Dataset" },
  { to: "review", label: "Review queue" },
  { to: "evaluation", label: "Evaluation" },
  { to: "systems", label: "Systems" },
  { to: "history", label: "History & exports" },
  { to: "settings", label: "Settings" },
];

const JOB_LABEL: Record<Job["job_type"], string> = {
  import: "Importing",
  embedding: "Embedding",
  projection: "Projecting",
  clustering: "Clustering",
  evaluation: "Updating predictions",
};

export function ActiveJobs({ jobs }: { jobs: Job[] }) {
  if (!jobs.length) return null;
  const running = jobs.find((j) => j.status === "running") ?? jobs[0];
  return (
    <Tooltip content={<div className="space-y-1">{jobs.map((j) => <div key={j.id}>{JOB_LABEL[j.job_type]}: {j.message ?? j.status}</div>)}</div>}>
      <div className="flex items-center gap-2.5 font-mono text-[11px]">
        <span className="label">Job</span>
        <Loader2 className="size-3 animate-spin" />
        <span className="max-w-48 truncate">{JOB_LABEL[running.job_type].toLowerCase()}</span>
        <span className="h-1 w-20 bg-surface-3"><span className="block h-1 bg-ink transition-[width]" style={{ width: `${Math.round(running.progress * 100)}%` }} /></span>
        <span className="tabular w-8">{Math.round(running.progress * 100)}%</span>
        {jobs.length > 1 && <Badge>+{jobs.length - 1}</Badge>}
      </div>
    </Tooltip>
  );
}

export default function ProjectLayout() {
  const { pid = "" } = useParams();
  const project = useProject(pid);
  const { active } = useJobWatcher(pid);

  return (
    <div className="flex h-full flex-col">
      <TopBar right={<ActiveJobs jobs={active} />}>
        <div className="flex min-w-0 flex-col justify-center border-r border-line px-4">
          <span className="label">{project.data?.settings?.synthetic ? "Project · synthetic data" : "Project"}</span>
          <span className="max-w-56 truncate text-[13px] font-semibold">{project.data?.name ?? "…"}</span>
        </div>
        <nav className="flex items-stretch overflow-x-auto" aria-label="Project sections">
          {NAV.map((n) => (
            <NavLink
              key={n.to}
              to={n.to}
              className={({ isActive }) => cx("flex items-center px-4 text-[13px] font-semibold whitespace-nowrap transition-colors", isActive ? "bg-ink text-on-ink" : "text-fg hover:bg-surface-2")}
            >
              {n.label}
            </NavLink>
          ))}
        </nav>
      </TopBar>
      <main className="min-h-0 flex-1">
        {project.isLoading ? <LoadingBlock /> : project.error ? <ErrorState error={project.error} retry={project.refetch} /> : <Outlet context={project.data} />}
      </main>
    </div>
  );
}
