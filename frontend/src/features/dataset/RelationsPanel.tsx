import { plainQuestion } from "@/components/QuestionText";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { ArrowRight, Plus, Trash2 } from "lucide-react";
import { useMemo, useState } from "react";

import { Badge, Button, Dialog, EmptyState, ErrorState, Field, IconButton, LoadingBlock, Section, Select } from "@/components/ui";
import { useToast } from "@/components/ui/toast";
import { useQuestionGroups, useQuestions, useRelations } from "@/hooks/queries";
import { api, errorMessage } from "@/services/api";
import type { Project, RelationType } from "@/types/api";

import { invalidateData, td, th } from "./shared";

const TYPES: { value: RelationType; label: string; hint: string }[] = [
  { value: "TRANSLATION", label: "Translation", hint: "Same question in another language" },
  { value: "INSPIRED", label: "Inspired", hint: "Related question derived from the source" },
  { value: "INDEPENDENT", label: "Independent", hint: "Explicitly unrelated" },
];
const typeTone = { TRANSLATION: "accent", INSPIRED: "unsure", INDEPENDENT: "neutral" } as const;

const short = (s: string | undefined, n = 70) => (!s ? "(deleted question)" : s.length > n ? `${s.slice(0, n)}…` : s);

export function RelationsPanel({ project }: { project: Project }) {
  const pid = project.id;
  const canWrite = project.my_role !== "viewer";
  const qc = useQueryClient();
  const toast = useToast();
  const questions = useQuestions(pid);
  const relations = useRelations(pid);
  const groups = useQuestionGroups(pid);
  const [adding, setAdding] = useState(false);

  const byId = useMemo(() => new Map((questions.data ?? []).map((q) => [q.id, q])), [questions.data]);

  const del = useMutation({
    mutationFn: (id: string) => api.delete(`/projects/${pid}/question-relations/${id}`),
    onSuccess: () => {
      invalidateData(qc, pid);
      toast({ tone: "ok", message: "Relation deleted" });
    },
    onError: (e) => toast({ tone: "error", message: errorMessage(e) }),
  });

  const multi = (groups.data ?? []).filter((g) => g.question_ids.length > 1);

  return (
    <Section
      title={`Question relationships${relations.data ? ` (${relations.data.length})` : ""}`}
      actions={
        canWrite && (
          <Button size="xs" icon={<Plus className="size-3" />} onClick={() => setAdding(true)} disabled={(questions.data?.length ?? 0) < 2}>
            Add relation
          </Button>
        )
      }
      bodyClassName="p-0"
    >
      {relations.isLoading ? (
        <LoadingBlock label="Loading relations" />
      ) : relations.isError ? (
        <ErrorState error={relations.error} retry={() => relations.refetch()} />
      ) : !relations.data?.length ? (
        <EmptyState title="No relations" className="py-6">
          Link translated or derived questions so they can be analysed together. Imports create relations automatically when the file declares them.
        </EmptyState>
      ) : (
        <div className="scroll-thin max-h-72 overflow-auto">
          <table className="w-full text-[12.5px]">
            <thead className="sticky top-0 bg-surface">
              <tr className="border-b border-line">
                <th className={th}>Source</th>
                <th className={th} />
                <th className={th}>Target</th>
                <th className={th}>Type</th>
                <th className={th} />
              </tr>
            </thead>
            <tbody>
              {relations.data.map((r) => (
                <tr key={r.id} className="border-b border-line/60">
                  <td className={`${td} max-w-sm`} title={qtext(byId.get(r.source_question_id))}>
                    {short(qtext(byId.get(r.source_question_id)))}
                  </td>
                  <td className={`${td} text-faint`}>
                    <ArrowRight className="size-3.5" />
                  </td>
                  <td className={`${td} max-w-sm`} title={qtext(byId.get(r.target_question_id))}>
                    {short(qtext(byId.get(r.target_question_id)))}
                  </td>
                  <td className={td}>
                    <Badge tone={typeTone[r.relation_type]}>{r.relation_type.toLowerCase()}</Badge>
                  </td>
                  <td className={`${td} text-right`}>
                    {canWrite && (
                      <IconButton label="Delete relation" onClick={() => del.mutate(r.id)} disabled={del.isPending}>
                        <Trash2 className="size-3.5" />
                      </IconButton>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      <div className="border-t border-line px-3 py-2">
        <div className="mb-1 text-[12px] font-medium text-muted">Groups</div>
        {groups.isLoading ? (
          <div className="text-[12px] text-faint">Loading groups…</div>
        ) : groups.isError ? (
          <div className="text-[12px] text-bad">{errorMessage(groups.error)}</div>
        ) : !multi.length ? (
          <div className="text-[12px] text-faint">No translation or inspired groups.</div>
        ) : (
          <ul className="flex flex-col gap-1">
            {multi.map((g, i) => (
              <li key={i} className="flex flex-wrap items-center gap-1.5 text-[12px]">
                <span className="tabular font-mono text-muted">{g.question_ids.length} questions</span>
                {g.languages.map((l) => (
                  <Badge key={l}>{l}</Badge>
                ))}
                {g.relation_types.map((t) => (
                  <Badge key={t} tone={typeTone[t]}>
                    {t.toLowerCase()}
                  </Badge>
                ))}
                <span className="min-w-0 truncate text-faint" title={g.question_ids.map((id) => qtext(byId.get(id))).join("\n")}>
                  {short(qtext(byId.get(g.question_ids[0] ?? "")), 60)}
                </span>
              </li>
            ))}
          </ul>
        )}
      </div>

      {adding && <AddRelationDialog pid={pid} onClose={() => setAdding(false)} />}
    </Section>
  );
}

function AddRelationDialog({ pid, onClose }: { pid: string; onClose: () => void }) {
  const qc = useQueryClient();
  const toast = useToast();
  const questions = useQuestions(pid).data ?? [];
  const [source, setSource] = useState(questions[0]?.id ?? "");
  const [target, setTarget] = useState(questions[1]?.id ?? "");
  const [type, setType] = useState<RelationType>("TRANSLATION");

  const save = useMutation({
    mutationFn: () => api.post(`/projects/${pid}/question-relations`, { source_question_id: source, target_question_id: target, relation_type: type }),
    onSuccess: () => {
      invalidateData(qc, pid);
      toast({ tone: "ok", message: "Relation added" });
      onClose();
    },
    onError: (e) => toast({ tone: "error", message: errorMessage(e) }),
  });

  const opts = questions.map((q) => (
    <option key={q.id} value={q.id}>
      [{q.language}] {short(plainQuestion(q), 80)}
    </option>
  ));

  return (
    <Dialog
      open
      onOpenChange={(o) => !o && onClose()}
      title="Add relation"
      footer={
        <>
          <Button onClick={onClose}>Cancel</Button>
          <Button variant="primary" loading={save.isPending} disabled={!source || !target || source === target} onClick={() => save.mutate()}>
            Add
          </Button>
        </>
      }
    >
      <div className="flex flex-col gap-3">
        <Field label="Source question">
          <Select value={source} onChange={(e) => setSource(e.target.value)}>
            {opts}
          </Select>
        </Field>
        <Field label="Target question" error={source && source === target ? "Pick two different questions" : null}>
          <Select value={target} onChange={(e) => setTarget(e.target.value)}>
            {opts}
          </Select>
        </Field>
        <Field label="Type" hint={TYPES.find((t) => t.value === type)?.hint}>
          <Select value={type} onChange={(e) => setType(e.target.value as RelationType)}>
            {TYPES.map((t) => (
              <option key={t.value} value={t.value}>
                {t.label}
              </option>
            ))}
          </Select>
        </Field>
      </div>
    </Dialog>
  );
}

function qtext(q: Parameters<typeof plainQuestion>[0] | undefined): string {
  return q ? plainQuestion(q) : "";
}
