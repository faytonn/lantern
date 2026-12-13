import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Trash2 } from "lucide-react";
import { useEffect, useState } from "react";
import { useNavigate, useOutletContext } from "react-router";

import { Badge, Button, Checkbox, Dialog, EmptyState, ErrorState, Field, IconButton, Input, LoadingBlock, Section, Select, Textarea } from "@/components/ui";
import { useToast } from "@/components/ui/toast";
import { keys, useMembers } from "@/hooks/queries";
import { api, errorMessage } from "@/services/api";
import type { Member, Project, ProjectRole, UserBrief } from "@/types/api";

export default function SettingsPage() {
  const project = useOutletContext<Project>();
  const isOwner = project.my_role === "owner";
  return (
    <div className="scroll-thin h-full overflow-y-auto">
      <div className="mx-auto max-w-3xl space-y-3 px-5 py-4">
        <h1 className="text-[26px] leading-tight font-bold tracking-[-0.02em]">Project settings</h1>
        {!isOwner && <p className="text-[12px] text-muted">You are {project.my_role === "viewer" ? "a viewer" : "an annotator"} in this project. Only owners can change settings.</p>}
        <Details project={project} isOwner={isOwner} />
        <AnnotationSettings project={project} isOwner={isOwner} />
        <Members project={project} isOwner={isOwner} />
        {isOwner && <Danger project={project} />}
      </div>
    </div>
  );
}

function useInvalidate(pid: string) {
  const qc = useQueryClient();
  return () => {
    qc.invalidateQueries({ queryKey: keys.project(pid) });
    qc.invalidateQueries({ queryKey: keys.projects });
  };
}

function Details({ project, isOwner }: { project: Project; isOwner: boolean }) {
  const [name, setName] = useState(project.name);
  const [description, setDescription] = useState(project.description ?? "");
  const toast = useToast();
  const invalidate = useInvalidate(project.id);
  useEffect(() => {
    setName(project.name);
    setDescription(project.description ?? "");
  }, [project.name, project.description]);
  const save = useMutation({
    mutationFn: () => api.patch(`/projects/${project.id}`, { name: name.trim(), description }),
    onSuccess: () => {
      invalidate();
      toast({ message: "Project details saved", tone: "ok" });
    },
    onError: (e) => toast({ message: errorMessage(e), tone: "error" }),
  });
  const dirty = name.trim() !== project.name || description !== (project.description ?? "");
  return (
    <Section title="Project details">
      <div className="space-y-3">
        <Field label="Name">
          <Input value={name} onChange={(e) => setName(e.target.value)} maxLength={200} disabled={!isOwner} />
        </Field>
        <Field label="Description">
          <Textarea value={description} onChange={(e) => setDescription(e.target.value)} maxLength={5000} disabled={!isOwner} />
        </Field>
        {isOwner && (
          <Button variant="primary" disabled={!dirty || !name.trim()} loading={save.isPending} onClick={() => save.mutate()}>
            Save details
          </Button>
        )}
      </div>
    </Section>
  );
}

function AnnotationSettings({ project, isOwner }: { project: Project; isOwner: boolean }) {
  const toast = useToast();
  const invalidate = useInvalidate(project.id);
  const value = project.settings?.auto_evaluate !== false;
  const save = useMutation({
    mutationFn: (v: boolean) => api.patch(`/projects/${project.id}`, { settings: { auto_evaluate: v } }),
    onSuccess: invalidate,
    onError: (e) => toast({ message: errorMessage(e), tone: "error" }),
  });
  return (
    <Section title="Annotation settings">
      <Checkbox checked={value} onChange={(v) => isOwner && save.mutate(v)} label="Recalculate predictions automatically after every annotation" className={!isOwner || save.isPending ? "pointer-events-none opacity-60" : ""} />
      <p className="mt-1.5 text-[12px] text-faint">When off, predictions only change when someone runs an evaluation manually.</p>
    </Section>
  );
}

const ROLE_HELP: [ProjectRole, string][] = [
  ["owner", "everything, including members and deleting the project"],
  ["annotator", "label answers, import data, run jobs"],
  ["viewer", "read only"],
];

function Members({ project, isOwner }: { project: Project; isOwner: boolean }) {
  const pid = project.id;
  const members = useMembers(pid);
  const qc = useQueryClient();
  const toast = useToast();
  const refresh = () => {
    qc.invalidateQueries({ queryKey: keys.members(pid) });
    qc.invalidateQueries({ queryKey: keys.project(pid) });
    qc.invalidateQueries({ queryKey: keys.projects });
  };
  const onError = (e: unknown) => toast({ message: errorMessage(e), tone: "error" });
  const setRole = useMutation({
    mutationFn: (v: { id: string; role: ProjectRole }) => api.patch(`/projects/${pid}/members/${v.id}`, { role: v.role }),
    onSuccess: refresh,
    onError,
  });
  const remove = useMutation({
    mutationFn: (id: string) => api.delete(`/projects/${pid}/members/${id}`),
    onSuccess: refresh,
    onError,
  });

  return (
    <Section title="Members" bodyClassName="p-0">
      <ul className="space-y-0.5 border-b border-line px-3 py-2 text-[12px] text-muted">
        {ROLE_HELP.map(([r, d]) => (
          <li key={r}>
            <span className="font-medium text-fg">{r}</span>: {d}
          </li>
        ))}
      </ul>
      {members.isLoading ? (
        <LoadingBlock />
      ) : members.error ? (
        <ErrorState error={members.error} retry={members.refetch} />
      ) : !members.data || members.data.length === 0 ? (
        <EmptyState title="No members" />
      ) : (
        <table className="w-full text-[12.5px]">
          <thead className="border-b border-line bg-surface-2 text-left text-[11px] tracking-wide text-faint uppercase">
            <tr>
              <th className="px-3 py-2 font-medium">User</th>
              <th className="px-3 py-2 font-medium">Role</th>
              <th className="px-3 py-2 font-medium">Added</th>
              <th className="w-10" />
            </tr>
          </thead>
          <tbody className="divide-y divide-line">
            {members.data.map((m: Member) => (
              <tr key={m.user.id}>
                <td className="px-3 py-2">
                  {m.user.display_name || m.user.username} <span className="text-faint">@{m.user.username}</span>
                </td>
                <td className="px-3 py-2">
                  {isOwner ? (
                    <Select className="h-7 w-32" aria-label={`Role of ${m.user.username}`} value={m.role} disabled={setRole.isPending} onChange={(e) => setRole.mutate({ id: m.user.id, role: e.target.value as ProjectRole })}>
                      {ROLE_HELP.map(([r]) => (
                        <option key={r} value={r}>
                          {r}
                        </option>
                      ))}
                    </Select>
                  ) : (
                    <Badge>{m.role}</Badge>
                  )}
                </td>
                <td className="tabular px-3 py-2 text-muted">{new Date(m.created_at).toLocaleDateString()}</td>
                <td className="px-2">
                  {isOwner && (
                    <IconButton label="Remove member" disabled={remove.isPending} onClick={() => remove.mutate(m.user.id)}>
                      <Trash2 className="size-3.5" />
                    </IconButton>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      {isOwner && <AddMember pid={pid} onAdded={refresh} />}
    </Section>
  );
}

function AddMember({ pid, onAdded }: { pid: string; onAdded: () => void }) {
  const [login, setLogin] = useState("");
  const [debounced, setDebounced] = useState("");
  const [role, setRole] = useState<ProjectRole>("annotator");
  const toast = useToast();
  useEffect(() => {
    const t = setTimeout(() => setDebounced(login.trim()), 250);
    return () => clearTimeout(t);
  }, [login]);
  const suggestions = useQuery({
    queryKey: ["users-search", debounced],
    queryFn: () => api.get<UserBrief[]>("/users/search", { q: debounced }),
    enabled: debounced.length >= 2,
  });
  const add = useMutation({
    mutationFn: () => api.post(`/projects/${pid}/members`, { login: login.trim(), role }),
    onSuccess: () => {
      setLogin("");
      onAdded();
      toast({ message: "Member added", tone: "ok" });
    },
    onError: (e) => toast({ message: errorMessage(e), tone: "error" }),
  });
  const listId = `member-suggestions-${pid}`;
  return (
    <form
      className="flex flex-wrap items-end gap-2 border-t border-line p-3"
      onSubmit={(e) => {
        e.preventDefault();
        if (login.trim()) add.mutate();
      }}
    >
      <Field label="Add member by username or email" className="w-72 max-w-full">
        <Input value={login} onChange={(e) => setLogin(e.target.value)} list={listId} autoComplete="off" placeholder="username or email" />
        <datalist id={listId}>
          {(suggestions.data ?? []).map((u) => (
            <option key={u.id} value={u.username}>
              {u.display_name ?? u.username}
            </option>
          ))}
        </datalist>
      </Field>
      <Field label="Role" className="w-32">
        <Select value={role} onChange={(e) => setRole(e.target.value as ProjectRole)}>
          {ROLE_HELP.map(([r]) => (
            <option key={r} value={r}>
              {r}
            </option>
          ))}
        </Select>
      </Field>
      <Button type="submit" variant="primary" disabled={!login.trim()} loading={add.isPending}>
        Add
      </Button>
    </form>
  );
}

function Danger({ project }: { project: Project }) {
  const [open, setOpen] = useState(false);
  const [typed, setTyped] = useState("");
  const qc = useQueryClient();
  const navigate = useNavigate();
  const toast = useToast();
  const del = useMutation({
    mutationFn: () => api.delete(`/projects/${project.id}`),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["projects"] });
      qc.removeQueries({ queryKey: keys.project(project.id) });
      navigate("/");
    },
    onError: (e) => toast({ message: errorMessage(e), tone: "error" }),
  });
  return (
    <Section title="Danger zone" className="border-bad/40">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <p className="max-w-lg text-[12.5px] text-muted">Deleting a project permanently removes its questions, answers, embeddings, annotations and history. This cannot be undone.</p>
        <Button variant="danger" onClick={() => setOpen(true)}>
          Delete project
        </Button>
      </div>
      <Dialog
        open={open}
        onOpenChange={(o) => {
          setOpen(o);
          if (!o) setTyped("");
        }}
        title="Delete this project?"
        description={
          <>
            Type <span className="font-mono text-fg">{project.name}</span> to confirm.
          </>
        }
        footer={
          <>
            <Button onClick={() => setOpen(false)}>Cancel</Button>
            <Button variant="danger" disabled={typed !== project.name} loading={del.isPending} onClick={() => del.mutate()}>
              Delete permanently
            </Button>
          </>
        }
      >
        <Input autoFocus value={typed} onChange={(e) => setTyped(e.target.value)} aria-label="Project name" />
      </Dialog>
    </Section>
  );
}
