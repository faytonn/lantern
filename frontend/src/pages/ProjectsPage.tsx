import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Database, FlaskConical, Plus, Users } from "lucide-react";
import { useState } from "react";
import { Link, useNavigate } from "react-router";

import { TopBar } from "@/components/AppShell";
import { Badge, Button, Dialog, EmptyState, ErrorState, Field, Input, LoadingBlock, ProgressBar, Textarea } from "@/components/ui";
import { useToast } from "@/components/ui/toast";
import { keys, useProjects } from "@/hooks/queries";
import { api, errorMessage } from "@/services/api";
import type { Project } from "@/types/api";

export default function ProjectsPage() {
  const projects = useProjects();
  const [open, setOpen] = useState(false);
  const qc = useQueryClient();
  const toast = useToast();
  const navigate = useNavigate();

  const demo = useMutation({
    mutationFn: () => api.post<Project>("/projects/demo"),
    onSuccess: (p) => {
      qc.invalidateQueries({ queryKey: keys.projects });
      toast({ message: "Demo project created. Importing, embedding and projecting 5,500 synthetic answers…", tone: "info" });
      navigate(`/p/${p.id}/explore`);
    },
    onError: (e) => toast({ message: errorMessage(e), tone: "error" }),
  });

  const list = projects.data ?? [];
  const totals = list.reduce((acc, p) => ({ answers: acc.answers + p.answer_count, annotated: acc.annotated + p.annotated_count }), { answers: 0, annotated: 0 });

  return (
    <div className="flex h-full flex-col">
      <TopBar />
      <main className="scroll-thin min-h-0 flex-1 overflow-y-auto">
        <div className="mx-auto max-w-5xl px-5 py-6">
          <div className="mb-5 flex flex-wrap items-end justify-between gap-3">
            <div>
              <h1 className="text-[26px] leading-tight font-bold tracking-[-0.02em]">Research projects</h1>
              {list.length > 0 && (
                <p className="mt-0.5 text-[12.5px] text-muted tabular">
                  {list.length} project{list.length === 1 ? "" : "s"} · {totals.answers.toLocaleString()} answers · {totals.annotated.toLocaleString()} with at least one human label
                </p>
              )}
            </div>
            <div className="flex gap-2">
              <Button icon={<FlaskConical className="size-3.5" />} loading={demo.isPending} onClick={() => demo.mutate()}>
                Load demo dataset
              </Button>
              <Button variant="primary" icon={<Plus className="size-3.5" />} onClick={() => setOpen(true)}>
                New project
              </Button>
            </div>
          </div>

          {projects.isLoading ? (
            <LoadingBlock />
          ) : projects.error ? (
            <ErrorState error={projects.error} retry={projects.refetch} />
          ) : list.length === 0 ? (
            <div className="rounded-lg border border-dashed border-line-strong bg-surface">
              <EmptyState
                title="No projects yet"
                icon={<Database className="size-6" />}
                action={
                  <div className="flex gap-2">
                    <Button variant="primary" loading={demo.isPending} onClick={() => demo.mutate()}>
                      Try the synthetic demo
                    </Button>
                    <Button onClick={() => setOpen(true)}>Start an empty project</Button>
                  </div>
                }
              >
                A project holds open questions, their answers (human or LLM-written), embeddings, projections and everyone's annotations. The demo creates one with 10 questions and 5,500 synthetic answers in four languages.
              </EmptyState>
            </div>
          ) : (
            <div className="overflow-hidden rounded-lg border border-line bg-surface">
              <table className="w-full text-[12.5px]">
                <thead className="border-b border-line bg-surface-2 text-left text-[11px] tracking-wide text-faint uppercase">
                  <tr>
                    <th className="px-3 py-2 font-medium">Project</th>
                    <th className="px-3 py-2 font-medium">Role</th>
                    <th className="px-3 py-2 text-right font-medium">Questions</th>
                    <th className="px-3 py-2 text-right font-medium">Answers</th>
                    <th className="w-48 px-3 py-2 font-medium">Human annotation coverage</th>
                    <th className="px-3 py-2 text-right font-medium">Last annotation</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-line">
                  {list.map((p) => {
                    const cov = p.answer_count ? p.annotated_count / p.answer_count : 0;
                    return (
                      <tr key={p.id} className="hover:bg-surface-2">
                        <td className="px-3 py-2.5">
                          <Link to={`/p/${p.id}/explore`} className="font-medium hover:text-accent">
                            {p.name}
                          </Link>
                          {p.settings?.synthetic ? <Badge tone="unsure" className="ml-2">synthetic</Badge> : null}
                          {p.description && <div className="mt-0.5 line-clamp-1 max-w-md text-[12px] text-muted">{p.description}</div>}
                        </td>
                        <td className="px-3 py-2.5">
                          <span className="inline-flex items-center gap-1 whitespace-nowrap font-mono text-[11.5px] text-muted">
                            <Users className="size-3" /> {p.my_role} · {p.member_count}
                          </span>
                        </td>
                        <td className="tabular px-3 py-2.5 text-right">{p.question_count}</td>
                        <td className="tabular px-3 py-2.5 text-right">{p.answer_count.toLocaleString()}</td>
                        <td className="px-3 py-2.5">
                          <div className="flex items-center gap-2">
                            <ProgressBar value={cov} tone="ok" />
                            <span className="tabular w-20 shrink-0 text-right text-[11.5px] text-muted">
                              {p.annotated_count}/{p.answer_count}
                            </span>
                          </div>
                        </td>
                        <td className="tabular px-3 py-2.5 text-right text-muted">{p.last_activity_at ? new Date(p.last_activity_at).toLocaleDateString() : "—"}</td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}
        </div>
      </main>
      <NewProjectDialog open={open} onOpenChange={setOpen} />
    </div>
  );
}

function NewProjectDialog({ open, onOpenChange }: { open: boolean; onOpenChange: (o: boolean) => void }) {
  const qc = useQueryClient();
  const navigate = useNavigate();
  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  const create = useMutation({
    mutationFn: () => api.post<Project>("/projects", { name, description: description || null }),
    onSuccess: (p) => {
      qc.invalidateQueries({ queryKey: keys.projects });
      onOpenChange(false);
      navigate(`/p/${p.id}/data`);
    },
  });
  return (
    <Dialog
      open={open}
      onOpenChange={onOpenChange}
      title="New research project"
      footer={
        <>
          <Button onClick={() => onOpenChange(false)}>Cancel</Button>
          <Button variant="primary" disabled={!name.trim()} loading={create.isPending} onClick={() => create.mutate()}>
            Create and import data
          </Button>
        </>
      }
    >
      <div className="space-y-3">
        <Field label="Name">
          <Input autoFocus value={name} onChange={(e) => setName(e.target.value)} maxLength={200} placeholder="e.g. Physics exam 2026, open questions" />
        </Field>
        <Field label="Description (optional)">
          <Textarea value={description} onChange={(e) => setDescription(e.target.value)} maxLength={5000} />
        </Field>
        {create.error && <div className="text-[12px] text-bad">{errorMessage(create.error)}</div>}
      </div>
    </Dialog>
  );
}
