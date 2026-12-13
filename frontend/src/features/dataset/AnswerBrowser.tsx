import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Trash2 } from "lucide-react";
import { useEffect, useState } from "react";

import { Badge, Button, Checkbox, Dialog, EmptyState, ErrorState, IconButton, Input, LabelChip, LoadingBlock, Section, Select } from "@/components/ui";
import { useToast } from "@/components/ui/toast";
import { plainQuestion } from "@/components/QuestionText";
import { useDatasetStats, useImports, useQuestions } from "@/hooks/queries";
import { api, errorMessage } from "@/services/api";
import type { Answer, Page, Project } from "@/types/api";

import { invalidateData, td, th } from "./shared";

const PAGE_SIZE = 50;

export function AnswerBrowser({ project }: { project: Project }) {
  const pid = project.id;
  const isOwner = project.my_role === "owner";
  const qc = useQueryClient();
  const toast = useToast();
  const questions = useQuestions(pid);
  const stats = useDatasetStats(pid);
  const imports = useImports(pid);
  const [importId, setImportId] = useState("");
  const datasetName = (id: string | null) => {
    if (!id) return "entered manually";
    const r = imports.data?.find((i) => i.id === id);
    return r ? String(r.stats?.dataset_name || r.options?.system_name || r.filename) : "";
  };

  const [questionId, setQuestionId] = useState("");
  const [language, setLanguage] = useState("");
  const [source, setSource] = useState("");
  const [model, setModel] = useState("");
  const [label, setLabel] = useState("");
  const [dupOnly, setDupOnly] = useState(false);
  const [searchInput, setSearchInput] = useState("");
  const [search, setSearch] = useState("");
  const [page, setPage] = useState(1);
  const [deleting, setDeleting] = useState<Answer | null>(null);

  useEffect(() => {
    const t = setTimeout(() => setSearch(searchInput.trim()), 300);
    return () => clearTimeout(t);
  }, [searchInput]);

  const filters = { import_id: importId, question_id: questionId, language, source_type: source, source_model: model, label, duplicates: dupOnly || undefined, search };
  const answers = useQuery({
    queryKey: ["project", pid, "answers", "browse", filters, page],
    queryFn: () => api.get<Page<Answer>>(`/projects/${pid}/answers`, { ...filters, page, page_size: PAGE_SIZE }),
    placeholderData: keepPreviousData,
  });

  const change = <T,>(set: (v: T) => void) => (v: T) => {
    set(v);
    setPage(1);
  };

  const del = useMutation({
    mutationFn: (id: string) => api.delete(`/projects/${pid}/answers/${id}`),
    onSuccess: () => {
      invalidateData(qc, pid);
      toast({ tone: "ok", message: "Answer deleted" });
      setDeleting(null);
    },
    onError: (e) => toast({ tone: "error", message: errorMessage(e) }),
  });

  const data = answers.data;
  const total = data?.total ?? 0;
  const from = total === 0 ? 0 : (page - 1) * PAGE_SIZE + 1;
  const to = Math.min(page * PAGE_SIZE, total);
  const lastPage = Math.max(1, Math.ceil(total / PAGE_SIZE));
  const qText = (id: string) => {
    const q = questions.data?.find((x) => x.id === id);
    return q ? plainQuestion(q) : "";
  };
  const filtered = !!(importId || questionId || language || source || model || label || dupOnly || search);

  return (
    <Section title="Answers" bodyClassName="p-0">
      <div className="flex flex-wrap items-center gap-2 border-b border-line px-3 py-2">
        <Select value={importId} onChange={(e) => change(setImportId)(e.target.value)} className="w-56" aria-label="Dataset">
          <option value="">All datasets</option>
          {(imports.data ?? []).filter((i) => i.status === "completed").map((i) => (
            <option key={i.id} value={i.id}>
              {datasetName(i.id)} · {new Date(i.created_at).toLocaleDateString()}
            </option>
          ))}
          <option value="manual">Entered manually</option>
        </Select>
        <Select value={questionId} onChange={(e) => change(setQuestionId)(e.target.value)} className="w-56" aria-label="Question">
          <option value="">All questions</option>
          {(questions.data ?? []).map((q) => (
            <option key={q.id} value={q.id}>
              {plainQuestion(q).slice(0, 60)}
            </option>
          ))}
        </Select>
        <Select value={language} onChange={(e) => change(setLanguage)(e.target.value)} className="w-28" aria-label="Language">
          <option value="">Any language</option>
          {Object.keys(stats.data?.by_language ?? {}).map((l) => (
            <option key={l} value={l}>
              {l}
            </option>
          ))}
        </Select>
        <Select value={source} onChange={(e) => change(setSource)(e.target.value)} className="w-28" aria-label="Source">
          <option value="">Any source</option>
          <option value="human">Human</option>
          <option value="llm">LLM</option>
          <option value="unknown">Unknown</option>
        </Select>
        <Select value={model} onChange={(e) => change(setModel)(e.target.value)} className="w-36" aria-label="Model">
          <option value="">Any model</option>
          {Object.keys(stats.data?.by_model ?? {}).map((m) => (
            <option key={m} value={m}>
              {m}
            </option>
          ))}
        </Select>
        <Select value={label} onChange={(e) => change(setLabel)(e.target.value)} className="w-32" aria-label="Label">
          <option value="">Any label</option>
          <option value="OK">OK</option>
          <option value="BAD">BAD</option>
          <option value="UNSURE">UNSURE</option>
          <option value="unannotated">Unannotated</option>
          <option value="conflict">Conflict</option>
        </Select>
        <Checkbox checked={dupOnly} onChange={change(setDupOnly)} label="Duplicates only" />
        <Input
          value={searchInput}
          onChange={(e) => {
            setSearchInput(e.target.value);
            setPage(1);
          }}
          placeholder="Search answer text"
          className="ml-auto w-56"
          aria-label="Search"
        />
      </div>

      {answers.isLoading ? (
        <LoadingBlock label="Loading answers" />
      ) : answers.isError ? (
        <ErrorState error={answers.error} retry={() => answers.refetch()} />
      ) : !data?.items.length ? (
        <EmptyState title={filtered ? "No answers match these filters" : "No answers yet"}>
          {filtered ? "Loosen a filter or clear the search." : "Import a file or add answers to a question."}
        </EmptyState>
      ) : (
        <div className={`scroll-thin overflow-x-auto ${answers.isPlaceholderData ? "opacity-60" : ""}`}>
          <table className="w-full text-[12.5px]">
            <thead>
              <tr className="border-b border-line">
                <th className={th}>Answer</th>
                <th className={th}>Lang</th>
                <th className={th}>Source</th>
                <th className={th}>Human</th>
                <th className={th}>Mine</th>
                <th className={th}>Predicted</th>
                {isOwner && <th className={th} />}
              </tr>
            </thead>
            <tbody>
              {data.items.map((a) => (
                <tr key={a.id} className="border-b border-line/60 hover:bg-surface-2/60">
                  <td className={`${td} max-w-xl`}>
                    <div className="line-clamp-3" title={a.text}>
                      {a.text}
                    </div>
                    {!questionId && qText(a.question_id) && <div className="mt-0.5 truncate text-[11px] text-faint">Q: {qText(a.question_id)}</div>}
                    {!importId && <div className="truncate text-[11px] text-faint">Dataset: {datasetName(a.import_id)}</div>}
                  </td>
                  <td className={`${td} font-mono text-[11.5px]`}>{a.language}</td>
                  <td className={`${td} whitespace-nowrap`}>
                    {a.source_type}
                    {a.source_model && <span className="text-faint"> / {a.source_model}</span>}
                    {a.is_duplicate && (
                      <Badge tone="unsure" className="ml-1.5">
                        duplicate
                      </Badge>
                    )}
                  </td>
                  <td className={td}>
                    <div className="flex items-center gap-1">
                      <LabelChip label={a.consensus_label} />
                      {a.consensus_status === "conflict" && <Badge tone="bad">conflict</Badge>}
                    </div>
                  </td>
                  <td className={td}>
                    <LabelChip label={a.my_label} />
                  </td>
                  <td className={td}>
                    <div className="flex items-center gap-1.5">
                      <LabelChip label={a.predicted_label} predicted />
                      {a.predicted_label && a.confidence !== null && <span className="tabular font-mono text-[11px] text-muted">{Math.round(a.confidence * 100)}%</span>}
                    </div>
                  </td>
                  {isOwner && (
                    <td className={`${td} text-right`}>
                      <IconButton label="Delete answer" onClick={() => setDeleting(a)}>
                        <Trash2 className="size-3.5" />
                      </IconButton>
                    </td>
                  )}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      <div className="flex items-center justify-between border-t border-line px-3 py-1.5 text-[12px] text-muted">
        <span className="tabular">
          {from.toLocaleString()}–{to.toLocaleString()} of {total.toLocaleString()}
        </span>
        <div className="flex items-center gap-1.5">
          <span className="tabular">
            Page {page} / {lastPage}
          </span>
          <Button size="xs" disabled={page <= 1} onClick={() => setPage(page - 1)}>
            Previous
          </Button>
          <Button size="xs" disabled={page >= lastPage} onClick={() => setPage(page + 1)}>
            Next
          </Button>
        </div>
      </div>

      {deleting && (
        <Dialog
          open
          onOpenChange={(o) => !o && setDeleting(null)}
          title="Delete answer"
          footer={
            <>
              <Button onClick={() => setDeleting(null)}>Cancel</Button>
              <Button variant="danger" loading={del.isPending} onClick={() => del.mutate(deleting.id)}>
                Delete
              </Button>
            </>
          }
        >
          <p className="text-[12.5px]">This deletes the answer together with its annotations and embedding.</p>
          <p className="mt-2 line-clamp-4 rounded-md border border-line bg-surface-2 px-2 py-1.5 text-[12px] text-muted">{deleting.text}</p>
        </Dialog>
      )}
    </Section>
  );
}
