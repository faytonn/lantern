import { plainQuestion } from "@/components/QuestionText";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Pencil, Plus, Trash2 } from "lucide-react";
import { useState } from "react";

import { Badge, Button, Dialog, EmptyState, ErrorState, Field, IconButton, Input, LoadingBlock, Section, Select, Textarea } from "@/components/ui";
import { useToast } from "@/components/ui/toast";
import { useQuestions } from "@/hooks/queries";
import { api, errorMessage } from "@/services/api";
import type { Project, Question } from "@/types/api";

import { invalidateData, td, th } from "./shared";

const LANG_RE = /^[a-z]{2,3}(-[A-Za-z0-9]{2,8})?$/;

export function QuestionsPanel({ project }: { project: Project }) {
  const pid = project.id;
  const canWrite = project.my_role !== "viewer";
  const isOwner = project.my_role === "owner";
  const questions = useQuestions(pid);
  const [adding, setAdding] = useState(false);
  const [editing, setEditing] = useState<Question | null>(null);
  const [deleting, setDeleting] = useState<Question | null>(null);
  const [answersFor, setAnswersFor] = useState<string | null>(null);

  const list = questions.data ?? [];

  return (
    <Section
      title={`Questions${questions.data ? ` (${list.length})` : ""}`}
      actions={
        canWrite && (
          <>
            <Button size="xs" onClick={() => setAnswersFor(list[0]?.id ?? "")} disabled={!list.length} icon={<Plus className="size-3" />}>
              Add answers
            </Button>
            <Button size="xs" variant="primary" onClick={() => setAdding(true)} icon={<Plus className="size-3" />}>
              Add question
            </Button>
          </>
        )
      }
      bodyClassName="p-0"
    >
      {questions.isLoading ? (
        <LoadingBlock label="Loading questions" />
      ) : questions.isError ? (
        <ErrorState error={questions.error} retry={() => questions.refetch()} />
      ) : !list.length ? (
        <EmptyState title="No questions yet">Import a file or add a question manually.</EmptyState>
      ) : (
        <div className="scroll-thin max-h-96 overflow-auto">
          <table className="w-full text-[12.5px]">
            <thead className="sticky top-0 bg-surface">
              <tr className="border-b border-line">
                <th className={th}>Question</th>
                <th className={th}>Lang</th>
                <th className={`${th} text-right`}>Answers</th>
                <th className={`${th} text-right`}>Annotated</th>
                <th className={th}>Languages present</th>
                <th className={th} />
              </tr>
            </thead>
            <tbody>
              {list.map((q) => (
                <tr key={q.id} className="border-b border-line/60 hover:bg-surface-2/60">
                  <td className={`${td} max-w-xl`}>
                    <div className="line-clamp-2" title={plainQuestion(q)}>
                      {plainQuestion(q)}
                    </div>
                    {q.reference_answer && <div className="mt-0.5 truncate text-[11.5px] text-faint" title={q.reference_answer}>Reference: {q.reference_answer}</div>}
                  </td>
                  <td className={`${td} font-mono text-[11.5px]`}>{q.language}</td>
                  <td className={`${td} tabular text-right font-mono`}>{q.answer_count.toLocaleString()}</td>
                  <td className={`${td} tabular text-right font-mono`}>
                    {q.annotated_count.toLocaleString()}
                    <span className="text-faint"> / {q.answer_count.toLocaleString()}</span>
                  </td>
                  <td className={td}>
                    <div className="flex flex-wrap gap-1">
                      {q.languages.map((l) => (
                        <Badge key={l}>{l}</Badge>
                      ))}
                    </div>
                  </td>
                  <td className={`${td} whitespace-nowrap text-right`}>
                    {canWrite && (
                      <>
                        <IconButton label="Add answers" onClick={() => setAnswersFor(q.id)}>
                          <Plus className="size-3.5" />
                        </IconButton>
                        <IconButton label="Edit question" onClick={() => setEditing(q)}>
                          <Pencil className="size-3.5" />
                        </IconButton>
                      </>
                    )}
                    {isOwner && (
                      <IconButton label="Delete question" onClick={() => setDeleting(q)}>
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

      {adding && <QuestionDialog pid={pid} onClose={() => setAdding(false)} />}
      {editing && <QuestionDialog pid={pid} question={editing} onClose={() => setEditing(null)} />}
      {deleting && <DeleteQuestionDialog pid={pid} question={deleting} onClose={() => setDeleting(null)} />}
      {answersFor !== null && <AddAnswersDialog pid={pid} questions={list} initialId={answersFor} onClose={() => setAnswersFor(null)} />}
    </Section>
  );
}

function QuestionDialog({ pid, question, onClose }: { pid: string; question?: Question; onClose: () => void }) {
  const qc = useQueryClient();
  const toast = useToast();
  const [text, setText] = useState(question?.text ?? "");
  const [language, setLanguage] = useState(question?.language ?? "en");
  const [externalId, setExternalId] = useState(question?.external_id ?? "");
  const [reference, setReference] = useState(question?.reference_answer ?? "");

  const lang = language.trim().toLowerCase();
  const langOk = LANG_RE.test(lang);

  const save = useMutation({
    mutationFn: () =>
      question
        ? api.patch(`/projects/${pid}/questions/${question.id}`, { text: text.trim(), language: lang, reference_answer: reference.trim() || null })
        : api.post(`/projects/${pid}/questions`, { text: text.trim(), language: lang, external_id: externalId.trim() || null, reference_answer: reference.trim() || null }),
    onSuccess: () => {
      invalidateData(qc, pid);
      toast({ tone: "ok", message: question ? "Question updated" : "Question added" });
      onClose();
    },
    onError: (e) => toast({ tone: "error", message: errorMessage(e) }),
  });

  return (
    <Dialog
      open
      onOpenChange={(o) => !o && onClose()}
      title={question ? "Edit question" : "Add question"}
      footer={
        <>
          <Button onClick={onClose}>Cancel</Button>
          <Button variant="primary" loading={save.isPending} disabled={!text.trim() || !langOk} onClick={() => save.mutate()}>
            Save
          </Button>
        </>
      }
    >
      <div className="flex flex-col gap-3">
        <Field label="Question text">
          <Textarea value={text} onChange={(e) => setText(e.target.value)} rows={3} autoFocus />
        </Field>
        <div className="grid grid-cols-2 gap-2">
          <Field label="Language" hint="ISO code, e.g. en, cs, pt-BR" error={langOk ? null : "Use a code like en or pt-BR"}>
            <Input value={language} onChange={(e) => setLanguage(e.target.value)} />
          </Field>
          {!question && (
            <Field label="External ID" hint="Optional">
              <Input value={externalId} onChange={(e) => setExternalId(e.target.value)} />
            </Field>
          )}
        </div>
        <Field label="Reference answer" hint="Optional">
          <Textarea value={reference} onChange={(e) => setReference(e.target.value)} rows={3} />
        </Field>
      </div>
    </Dialog>
  );
}

function DeleteQuestionDialog({ pid, question, onClose }: { pid: string; question: Question; onClose: () => void }) {
  const qc = useQueryClient();
  const toast = useToast();
  const del = useMutation({
    mutationFn: () => api.delete(`/projects/${pid}/questions/${question.id}`),
    onSuccess: () => {
      invalidateData(qc, pid);
      toast({ tone: "ok", message: "Question deleted" });
      onClose();
    },
    onError: (e) => toast({ tone: "error", message: errorMessage(e) }),
  });
  return (
    <Dialog
      open
      onOpenChange={(o) => !o && onClose()}
      title="Delete question"
      footer={
        <>
          <Button onClick={onClose}>Cancel</Button>
          <Button variant="danger" loading={del.isPending} onClick={() => del.mutate()}>
            Delete
          </Button>
        </>
      }
    >
      <p className="text-[12.5px]">
        This permanently deletes the question, its <b className="tabular">{question.answer_count}</b> answers, their annotations and embeddings. It cannot be undone.
      </p>
      <p className="mt-2 line-clamp-3 rounded-md border border-line bg-surface-2 px-2 py-1.5 text-[12px] text-muted">{question.text}</p>
    </Dialog>
  );
}

function AddAnswersDialog({ pid, questions, initialId, onClose }: { pid: string; questions: Question[]; initialId: string; onClose: () => void }) {
  const qc = useQueryClient();
  const toast = useToast();
  const [qid, setQid] = useState(initialId || questions[0]?.id || "");
  const [text, setText] = useState("");
  // "reference" = known-correct answers, "anti" = known-wrong ones: labelled seeds for predictions
  const [source, setSource] = useState<"human" | "llm" | "unknown" | "reference" | "anti">("human");
  const [model, setModel] = useState("");
  const [language, setLanguage] = useState("");

  const lines = text.split("\n").map((l) => l.trim()).filter(Boolean);
  const lang = language.trim().toLowerCase();
  const langOk = !lang || LANG_RE.test(lang);

  const save = useMutation({
    mutationFn: () =>
      api.post(`/projects/${pid}/questions/${qid}/answers`, {
        answers: lines.map((t) => ({
          text: t,
          language: lang || undefined,
          source_type: source === "anti" ? "reference" : source,
          source_model: source === "llm" && model.trim() ? model.trim() : undefined,
          label: source === "reference" ? "OK" : source === "anti" ? "BAD" : undefined,
        })),
      }),
    onSuccess: () => {
      invalidateData(qc, pid);
      toast({ tone: "ok", message: `${lines.length} answer${lines.length === 1 ? "" : "s"} added` });
      onClose();
    },
    onError: (e) => toast({ tone: "error", message: errorMessage(e) }),
  });

  return (
    <Dialog
      open
      onOpenChange={(o) => !o && onClose()}
      title="Add answers"
      description="One answer per line. Embeddings for new answers need to be generated afterwards."
      width="max-w-xl"
      footer={
        <>
          <Button onClick={onClose}>Cancel</Button>
          <Button variant="primary" loading={save.isPending} disabled={!qid || !lines.length || !langOk} onClick={() => save.mutate()}>
            Add {lines.length || ""} answer{lines.length === 1 ? "" : "s"}
          </Button>
        </>
      }
    >
      <div className="flex flex-col gap-3">
        <Field label="Question">
          <Select value={qid} onChange={(e) => setQid(e.target.value)}>
            {questions.map((q) => (
              <option key={q.id} value={q.id}>
                {plainQuestion(q).slice(0, 90)}
              </option>
            ))}
          </Select>
        </Field>
        <Field label="Answers">
          <Textarea value={text} onChange={(e) => setText(e.target.value)} rows={7} autoFocus placeholder="One answer per line" />
        </Field>
        <div className="grid grid-cols-3 gap-2">
          <Field label="Source">
            <Select value={source} onChange={(e) => setSource(e.target.value as typeof source)}>
              <option value="human">Human</option>
              <option value="llm">LLM</option>
              <option value="unknown">Unknown</option>
              <option value="reference">Reference answers (labelled OK)</option>
              <option value="anti">Anti-answers (labelled BAD)</option>
            </Select>
          </Field>
          <Field label="Model" hint={source === "llm" ? undefined : "LLM sources only"}>
            <Input value={model} onChange={(e) => setModel(e.target.value)} disabled={source !== "llm"} placeholder="e.g. gpt-4o" />
          </Field>
          <Field label="Language" hint="Optional" error={langOk ? null : "Invalid code"}>
            <Input value={language} onChange={(e) => setLanguage(e.target.value)} placeholder="question's" />
          </Field>
        </div>
      </div>
    </Dialog>
  );
}
