import { useQueryClient } from "@tanstack/react-query";
import { useRef, useState } from "react";

import { Badge, Button, Checkbox, Dialog, Field, Input, Select } from "@/components/ui";
import { useToast } from "@/components/ui/toast";
import { keys, useEmbeddingModels } from "@/hooks/queries";
import { api, errorMessage } from "@/services/api";
import type { DatasetImport, ImportPreview } from "@/types/api";

import { td, th } from "./shared";

const FIELD_LABEL: Record<string, string> = {
  question_id: "Question ID",
  question_text: "Question text",
  question_language: "Question language",
  reference_answer: "Reference answer",
  answer_id: "Answer ID",
  answer_text: "Answer text",
  answer_language: "Answer language",
  source: "Source (human / llm)",
  model: "Model name",
};

function clean(m: Record<string, string>): Record<string, string> {
  return Object.fromEntries(Object.entries(m).filter(([, v]) => v));
}

export function ImportDialog({ pid, open, onOpenChange }: { pid: string; open: boolean; onOpenChange: (o: boolean) => void }) {
  const qc = useQueryClient();
  const toast = useToast();
  const models = useEmbeddingModels();
  const seq = useRef(0);
  const [file, setFile] = useState<File | null>(null);
  const [preview, setPreview] = useState<ImportPreview | null>(null);
  const [mapping, setMapping] = useState<Record<string, string>>({});
  const [busy, setBusy] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [dup, setDup] = useState("mark");
  const [lang, setLang] = useState("en");
  const [auto, setAuto] = useState(true);
  const [model, setModel] = useState("");

  const reset = () => {
    seq.current++;
    setFile(null);
    setPreview(null);
    setMapping({});
    setError(null);
    setBusy(false);
  };

  const runPreview = async (f: File, m: Record<string, string> | null) => {
    const id = ++seq.current;
    setBusy(true);
    setError(null);
    try {
      const form = new FormData();
      form.append("file", f);
      if (m) form.append("mapping", JSON.stringify(clean(m)));
      const p = await api.upload<ImportPreview>(`/projects/${pid}/imports/preview`, form);
      if (id !== seq.current) return;
      setPreview(p);
      if (!m) setMapping(p.suggested_mapping ?? {});
    } catch (e) {
      if (id !== seq.current) return;
      setPreview(null);
      setError(errorMessage(e));
    } finally {
      if (id === seq.current) setBusy(false);
    }
  };

  const onFile = (f: File | null) => {
    if (!f) return reset();
    setFile(f);
    setPreview(null);
    void runPreview(f, null);
  };

  const onMap = (field: string, column: string) => {
    if (!file) return;
    const next = { ...mapping, [field]: column };
    setMapping(next);
    void runPreview(file, next);
  };

  const hasColumns = (preview?.columns.length ?? 0) > 0;

  const submit = async () => {
    if (!file || !preview) return;
    setSubmitting(true);
    try {
      const form = new FormData();
      form.append("file", file);
      form.append("file_format", preview.file_format);
      form.append("mapping", JSON.stringify(hasColumns ? clean(mapping) : {}));
      form.append("options", JSON.stringify({ duplicate_strategy: dup, default_language: lang.trim().toLowerCase() || "en", auto_pipeline: auto, ...(auto && model ? { embedding_model: model } : {}) }));
      await api.upload<DatasetImport>(`/projects/${pid}/imports`, form);
      toast({ tone: "ok", message: `Import of ${file.name} queued` });
      qc.invalidateQueries({ queryKey: keys.imports(pid) });
      qc.invalidateQueries({ queryKey: keys.jobs(pid) });
      reset();
      onOpenChange(false);
    } catch (e) {
      toast({ tone: "error", message: errorMessage(e) });
    } finally {
      setSubmitting(false);
    }
  };

  const canSubmit = !!preview && !busy && preview.answer_count + preview.question_count > 0;
  const sampleCols = preview?.sample[0] ? Object.keys(preview.sample[0]) : [];

  return (
    <Dialog
      open={open}
      onOpenChange={(o) => {
        if (!o) reset();
        onOpenChange(o);
      }}
      title="Import data"
      description="Questions with their answers, from JSON, CSV, TSV or HTML."
      width="max-w-3xl"
      footer={
        <>
          <Button onClick={() => onOpenChange(false)}>Cancel</Button>
          <Button variant="primary" disabled={!canSubmit} loading={submitting} onClick={submit}>
            Import
          </Button>
        </>
      }
    >
      <div className="flex flex-col gap-3">
        <Field label="File" hint=".json, .csv, .tsv or .html">
          <input
            type="file"
            accept=".json,.csv,.tsv,.html,.htm"
            onChange={(e) => onFile(e.target.files?.[0] ?? null)}
            className="text-[12.5px] file:mr-2 file:h-7 file:rounded-md file:border file:border-line file:bg-surface file:px-2.5 file:text-[12.5px] file:text-fg"
          />
        </Field>

        {busy && <div className="text-[12px] text-muted">Reading file…</div>}
        {error && (
          <div className="rounded-md border border-bad/40 bg-bad/10 px-2.5 py-1.5 text-[12px] text-bad" role="alert">
            {error}
          </div>
        )}

        {preview && (
          <>
            <div className="flex flex-wrap items-center gap-x-4 gap-y-1 text-[12.5px]">
              <span>
                Format <Badge tone="accent">{preview.file_format}</Badge>
              </span>
              <span className="tabular">{preview.question_count.toLocaleString()} questions</span>
              <span className="tabular">{preview.answer_count.toLocaleString()} answers</span>
              <span className="tabular">{preview.relation_count.toLocaleString()} relations</span>
              {preview.errors.length > 0 && <Badge tone="bad">{preview.errors.length} parse errors</Badge>}
            </div>

            {preview.errors.length > 0 && (
              <ul className="max-h-28 overflow-y-auto rounded-md border border-line bg-surface-2 px-2.5 py-1.5 text-[12px] text-bad">
                {preview.errors.map((er, i) => (
                  <li key={i}>
                    {er.row !== undefined && <span className="mr-1 font-mono text-faint">row {er.row}</span>}
                    {er.message}
                  </li>
                ))}
              </ul>
            )}

            {hasColumns && (
              <div>
                <div className="mb-1 text-[12px] font-medium text-muted">Field mapping</div>
                <div className="grid grid-cols-1 gap-2 sm:grid-cols-3">
                  {preview.fields.map((f) => (
                    <Field key={f} label={FIELD_LABEL[f] ?? f}>
                      <Select value={mapping[f] ?? ""} onChange={(e) => onMap(f, e.target.value)}>
                        <option value="">(not mapped)</option>
                        {preview.columns.map((c) => (
                          <option key={c} value={c}>
                            {c}
                          </option>
                        ))}
                      </Select>
                    </Field>
                  ))}
                </div>
              </div>
            )}

            <div>
              <div className="mb-1 text-[12px] font-medium text-muted">Sample ({preview.sample.length} rows)</div>
              {preview.sample.length === 0 ? (
                <div className="text-[12px] text-faint">Nothing parsed yet. Check the mapping above.</div>
              ) : (
                <div className="scroll-thin overflow-x-auto rounded-md border border-line">
                  <table className="w-full text-[12px]">
                    <thead className="bg-surface-2">
                      <tr>
                        {sampleCols.map((c) => (
                          <th key={c} className={th}>
                            {c}
                          </th>
                        ))}
                      </tr>
                    </thead>
                    <tbody>
                      {preview.sample.map((row, i) => (
                        <tr key={i} className="border-t border-line">
                          {sampleCols.map((c) => (
                            <td key={c} className={`${td} max-w-64 truncate`} title={row[c] ?? ""}>
                              {row[c] ?? <span className="text-faint">—</span>}
                            </td>
                          ))}
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </div>

            <div className="grid grid-cols-1 gap-2 sm:grid-cols-3">
              <Field label="Duplicate answers" hint="Same text within a question">
                <Select value={dup} onChange={(e) => setDup(e.target.value)}>
                  <option value="mark">Keep and mark as duplicate</option>
                  <option value="skip">Skip</option>
                  <option value="keep">Keep without marking</option>
                </Select>
              </Field>
              <Field label="Default language" hint="Used when the file has none">
                <Input value={lang} onChange={(e) => setLang(e.target.value)} maxLength={8} />
              </Field>
              <Field label="Embedding model">
                <Select value={model} onChange={(e) => setModel(e.target.value)} disabled={!auto}>
                  <option value="">Default</option>
                  {(models.data ?? []).map((m) => (
                    <option key={m.name} value={m.name}>
                      {m.name}
                      {m.multilingual ? " (multilingual)" : ""}
                    </option>
                  ))}
                </Select>
              </Field>
            </div>
            <Checkbox checked={auto} onChange={setAuto} label="Run the AI pipeline after import (embeddings, UMAP projection, clustering)" />
          </>
        )}

        <details className="rounded-md border border-line bg-surface-2 px-2.5 py-1.5 text-[12px]">
          <summary className="cursor-pointer font-medium text-muted">Supported formats</summary>
          <div className="mt-1.5 flex flex-col gap-1.5 text-muted">
            <div>
              <b className="text-fg">JSON (nested).</b> No mapping needed.
              <pre className="mt-1 overflow-x-auto rounded border border-line bg-surface p-2 font-mono text-[11px] text-fg">{`{"questions": [
  {"id": "q1", "text": "…", "language": "en",
   "answers": [
     {"id": "a1", "text": "…", "source": "llm", "model": "gpt-4o", "language": "en"}
   ]}
]}`}</pre>
            </div>
            <div>
              <b className="text-fg">CSV / TSV / flat JSON.</b> One answer per row; question columns repeat on each row. Map columns to fields above.
            </div>
            <div>
              <b className="text-fg">HTML.</b> Either one section per question with a list of answers, or a table treated like a CSV.
            </div>
          </div>
        </details>
      </div>
    </Dialog>
  );
}
