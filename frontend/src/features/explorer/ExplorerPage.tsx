import { useQueries, useQueryClient } from "@tanstack/react-query";
import { Expand, Hand, Lasso, Maximize, Minus, Plus, Scan, Search, Sparkles, SquareDashed, X } from "lucide-react";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Group, Panel, Separator } from "react-resizable-panels";
import { Link, useOutletContext, useSearchParams } from "react-router";

import { Badge, Button, Dialog, EmptyState, ErrorState, IconButton, Input, Kbd, LabelChip, LoadingBlock, ProgressBar, Tooltip, cx } from "@/components/ui";
import { useToast } from "@/components/ui/toast";
import { invalidateLabels, keys, useAnnotate, useAnnotationState, useClusters, useJobs, useMembers, usePoints, useProjections, useQuestionGroups, useQuestions, useUndo } from "@/hooks/queries";
import { useAuth } from "@/hooks/useAuth";
import { useThemeVersion } from "@/hooks/useTheme";
import { api, errorMessage } from "@/services/api";
import type { AnnotationResult, Label, Neighbour, Predictions, Project } from "@/types/api";

import { Inspector } from "./Inspector";
import {
  applySelection,
  buildRecords,
  categories,
  categoryColor,
  confidenceColor,
  emptyFilters,
  readPalette,
  statusStyle,
  textMatches,
  visibleMask,
  type ColorBy,
  type Filters,
  type PointStyle,
  type SelectOp,
} from "./model";
import { ScatterCanvas, type ScatterHandle, type Tool } from "./ScatterCanvas";
import { algorithmLabel, sameSet, Sidebar } from "./Sidebar";

export default function ExplorerPage() {
  const project = useOutletContext<Project>();
  const pid = project.id;
  const canAnnotate = project.my_role !== "viewer";
  const qc = useQueryClient();
  const toast = useToast();
  const [params, setParams] = useSearchParams();

  const questions = useQuestions(pid);
  const groups = useQuestionGroups(pid);
  const projections = useProjections(pid);

  // ------------------------------------------------------------------------------------ scope + projection
  const scope = useMemo(() => {
    const fromUrl = params.get("q")?.split(",").filter(Boolean) ?? [];
    if (fromUrl.length) return fromUrl;
    return questions.data?.[0] ? [questions.data[0].id] : [];
  }, [params, questions.data]);

  const scopeProjections = useMemo(
    () => (projections.data ?? []).filter((p) => sameSet(p.question_ids, scope)).sort((a, b) => b.version - a.version),
    [projections.data, scope],
  );
  const active = useMemo(() => {
    const wanted = params.get("ps");
    return scopeProjections.find((p) => p.id === wanted) ?? scopeProjections.find((p) => p.status === "completed");
  }, [scopeProjections, params]);
  const pending = scopeProjections.find((p) => p.status === "pending" || p.status === "running");

  const setScope = (ids: string[]) => setParams({ q: ids.join(",") });
  const setProjection = (id: string) => setParams({ q: scope.join(","), ps: id });

  const points = usePoints(pid, active?.status === "completed" ? active.id : undefined);
  const clusters = useClusters(pid, active?.status === "completed" ? active.id : undefined);
  const [viewUser, setViewUser] = useState("all");
  const members = useMembers(pid);
  const { user } = useAuth();
  const annState = useAnnotationState(pid, scope, viewUser === "all" ? undefined : viewUser);
  const predictionQueries = useQueries({
    queries: scope.map((qid) => ({
      queryKey: [...keys.predictions(pid, qid), active?.embedding_model ?? ""],
      queryFn: () => api.get<Predictions>(`/projects/${pid}/questions/${qid}/predictions`, { embedding_model: active?.embedding_model }),
      enabled: !!active,
    })),
  });
  const predictions = predictionQueries.map((q) => q.data).filter(Boolean) as Predictions[];
  const predictionsKey = predictions.map((p) => p.evaluation_run_id).join();
  const jobs = useJobs(pid);
  const evaluating = (jobs.data ?? []).some((j) => j.job_type === "evaluation" && (j.status === "pending" || j.status === "running"));

  // ---------------------------------------------------------------------------------------- view state
  const [tool, setTool] = useState<Tool>("lasso");
  const [colorBy, setColorBy] = useState<ColorBy>("status");
  const [filters, setFilters] = useState<Filters>(emptyFilters);
  const [search, setSearch] = useState("");
  const [semanticHits, setSemanticHits] = useState<{ query: string; ids: Set<string> } | null>(null);
  const [selected, setSelected] = useState<Set<number>>(new Set());
  const [focused, setFocused] = useState<number | null>(null);
  const [helpOpen, setHelpOpen] = useState(false);
  const scatter = useRef<ScatterHandle>(null);
  const workspace = useRef<HTMLDivElement>(null);
  const searchRef = useRef<HTMLInputElement>(null);
  const themeVersion = useThemeVersion();
  // eslint-disable-next-line react-hooks/exhaustive-deps
  const pal = useMemo(() => readPalette(), [themeVersion]);

  useEffect(() => {
    setSelected(new Set());
    setFocused(null);
    setFilters(emptyFilters());
    setSemanticHits(null);
  }, [active?.id]);

  const pts = points.data;
  const records = useMemo(() => (pts ? buildRecords(pts, annState.data, predictions) : []), [pts, annState.data, predictionsKey]); // eslint-disable-line react-hooks/exhaustive-deps
  const visible = useMemo(() => (pts ? visibleMask(pts, records, filters) : new Uint8Array()), [pts, records, filters]);
  const highlight = useMemo(() => {
    if (!pts) return null;
    if (semanticHits) return Uint8Array.from(pts.answer_ids, (id) => (semanticHits.ids.has(id) ? 1 : 0));
    return textMatches(pts, search);
  }, [pts, search, semanticHits]);
  const matchCount = useMemo(() => (highlight ? highlight.reduce((a, b) => a + b, 0) : 0), [highlight]);

  const styles = useMemo<PointStyle[]>(() => {
    if (!pts) return [];
    const flat = (c: string): PointStyle => ({ fill: c, ring: null, predicted: false });
    switch (colorBy) {
      case "status":
        return records.map((r) => statusStyle(r.status, pal));
      case "cluster":
        return pts.cluster.map((c) => flat(c === null || c < 0 ? pal.unlabelled : categoryColor(c)));
      case "dataset":
        return (pts.dataset_index ?? []).map((d) => flat(categoryColor(d)));
      case "source": {
        const cats = categories(pts.source_type);
        return pts.source_type.map((v) => flat(categoryColor(cats.indexOf(v))));
      }
      case "language": {
        const cats = categories(pts.language);
        return pts.language.map((v) => flat(categoryColor(cats.indexOf(v))));
      }
      case "model": {
        const cats = categories(pts.source_model);
        return pts.source_model.map((v) => flat(v ? categoryColor(cats.indexOf(v)) : pal.unlabelled));
      }
      case "question":
        return pts.question_index.map((i) => flat(categoryColor(i)));
      case "confidence":
        return records.map((r) => (r.consensus ? { fill: pal.unlabelled, ring: pal.text, predicted: false } : flat(confidenceColor(r.confidence, pal))));
      case "annotators":
        // one annotator: light fill; two or more: solid; red ring: they disagree
        return records.map((r) => ({
          fill: r.annotators === 0 ? pal.unlabelled : pal.selected,
          ring: r.status === "conflict" ? pal.bad : r.annotators === 1 ? pal.selected : null,
          predicted: r.annotators === 1,
        }));
    }
  }, [pts, records, colorBy, pal]);

  const clusterLabels = useMemo(() => {
    if (!pts || colorBy !== "cluster" || !clusters.data?.clusters) return undefined;
    return clusters.data.clusters.map((c) => {
      let sx = 0, sy = 0, n = 0;
      pts.cluster.forEach((cid, i) => {
        if (cid === c.cluster_id) {
          sx += pts.x[i]; sy += pts.y[i]; n++;
        }
      });
      return { x: sx / (n || 1), y: sy / (n || 1), label: `#${c.cluster_id} ${c.keywords[0] ?? ""}`, size: c.size };
    }).sort((a, b) => b.size - a.size); // big clusters claim label space first
  }, [pts, colorBy, clusters.data]);

  // ------------------------------------------------------------------------------------------ actions
  const annotate = useAnnotate(pid);
  const undo = useUndo(pid);
  const targetIds = useCallback((): string[] => {
    if (!pts) return [];
    if (focused !== null) return [pts.answer_ids[focused]];
    return [...selected].map((i) => pts.answer_ids[i]);
  }, [pts, focused, selected]);

  const doUndo = useCallback(() => {
    undo.mutate(undefined, {
      onSuccess: (r) => toast({ message: `Undid your last change (${r.changed} answer${r.changed === 1 ? "" : "s"})`, tone: "info" }),
      onError: (e) => toast({ message: errorMessage(e), tone: "error" }),
    });
  }, [undo, toast]);

  const doAnnotate = useCallback(
    (label: Label | null, comment: string | null = null) => {
      const ids = targetIds();
      if (!ids.length || !canAnnotate) return;
      annotate.mutate(
        { answer_ids: ids, label, comment },
        {
          onSuccess: (r) =>
            toast({
              message: r.changed === 0 ? "No change: these answers already had that label from you" : `${label ? `Marked ${label}` : "Removed your label from"} ${r.changed} answer${r.changed === 1 ? "" : "s"}${r.evaluation_job_ids.length ? " · updating predictions" : ""}`,
              tone: "ok",
              action: r.changed ? { label: "Undo", run: doUndo } : undefined,
            }),
          onError: (e) => toast({ message: errorMessage(e), tone: "error" }),
        },
      );
    },
    [targetIds, canAnnotate, annotate, toast, doUndo],
  );

  const acceptPredictions = useCallback(async () => {
    if (!pts) return;
    const byRun = new Map<string, string[]>();
    for (const i of selected) {
      const r = records[i];
      if (!r?.predicted) continue;
      const qid = pts.question_ids[pts.question_index[i]];
      const runId = predictions.find((p) => p.answer_ids.includes(pts.answer_ids[i]))?.evaluation_run_id ?? predictionQueries[scope.indexOf(qid)]?.data?.evaluation_run_id;
      if (!runId) continue;
      byRun.set(runId, [...(byRun.get(runId) ?? []), pts.answer_ids[i]]);
    }
    try {
      let changed = 0;
      for (const [runId, ids] of byRun) changed += (await api.post<AnnotationResult>(`/projects/${pid}/annotations/accept-predictions`, { answer_ids: ids, evaluation_run_id: runId })).changed;
      invalidateLabels(qc, pid);
      toast({ message: `Accepted ${changed} predictions as your annotations`, tone: "ok", action: { label: "Undo", run: doUndo } });
    } catch (e) {
      toast({ message: errorMessage(e), tone: "error" });
    }
  }, [pts, selected, records, predictions, predictionQueries, scope, pid, qc, toast, doUndo]);

  const onSelect = useCallback((indices: number[], op: SelectOp) => {
    setSelected((cur) => applySelection(cur, indices, op));
    setFocused(null);
  }, []);

  const selectCluster = (id: number, additive: boolean) => {
    if (!pts) return;
    const idx = pts.cluster.map((c, i) => ((c ?? -1) === id && visible[i] ? i : -1)).filter((i) => i >= 0);
    onSelect(idx, additive ? "add" : "replace");
  };

  const selectDataset = (index: number, additive: boolean) => {
    if (!pts) return;
    const idx = pts.dataset_index.map((d, i) => (d === index && visible[i] ? i : -1)).filter((i) => i >= 0);
    onSelect(idx, additive ? "add" : "replace");
  };

  const selectAnswerIds = (ids: string[]) => {
    if (!pts) return;
    const wanted = new Set(ids);
    onSelect(pts.answer_ids.map((id, i) => (wanted.has(id) ? i : -1)).filter((i) => i >= 0), "replace");
  };

  const runSemanticSearch = async () => {
    if (!search.trim() || !active) return;
    try {
      const hits = await api.post<Neighbour[]>(`/projects/${pid}/search/semantic`, { query: search, model: active.embedding_model, question_ids: scope, k: 50 });
      setSemanticHits({ query: search, ids: new Set(hits.map((h) => h.answer_id)) });
      toast({ message: `${hits.length} answers closest in meaning to “${search}” are highlighted`, tone: "info" });
    } catch (e) {
      toast({ message: errorMessage(e), tone: "error" });
    }
  };

  const toggleFullscreen = () => {
    if (document.fullscreenElement) document.exitFullscreen();
    else workspace.current?.requestFullscreen();
  };

  // ------------------------------------------------------------------------------------- shortcuts
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const target = e.target as HTMLElement;
      if (target.closest("input, textarea, select, [contenteditable]")) {
        if (e.key === "Escape") (target as HTMLInputElement).blur();
        return;
      }
      const mod = e.ctrlKey || e.metaKey;
      if (mod && e.key.toLowerCase() === "z") {
        e.preventDefault();
        doUndo();
        return;
      }
      if (mod && e.key.toLowerCase() === "a") {
        e.preventDefault();
        onSelect(Array.from(visible.keys()).filter((i) => visible[i] && (!highlight || highlight[i])), "replace");
        return;
      }
      if (mod) return;
      const k = e.key.toLowerCase();
      if (k === "l") setTool("lasso");
      else if (k === "r") setTool("rect");
      else if (k === "v" || k === "h") setTool("pan");
      else if (k === "f") scatter.current?.fitVisible();
      else if (k === "z") scatter.current?.fitSelection();
      else if (k === "0" && e.shiftKey) scatter.current?.resetZoom();
      else if (k === "1" || k === "o") doAnnotate("OK");
      else if (k === "2" || k === "b") doAnnotate("BAD");
      else if (k === "3" || k === "u") doAnnotate("UNSURE");
      else if (k === "0" || k === "backspace" || k === "delete") doAnnotate(null);
      else if (k === "/") {
        e.preventDefault();
        searchRef.current?.focus();
      } else if (k === "escape") {
        if (focused !== null) setFocused(null);
        else setSelected(new Set());
      } else if (k === "?") setHelpOpen(true);
      else if (k === "+" || k === "=") scatter.current?.zoomBy(1.4);
      else if (k === "-") scatter.current?.zoomBy(1 / 1.4);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [doAnnotate, doUndo, focused, visible, highlight, onSelect]);

  // ------------------------------------------------------------------------------------------ render
  if (questions.isLoading || projections.isLoading) return <LoadingBlock label="Loading workspace" className="h-full" />;
  if (questions.error) return <ErrorState error={questions.error} retry={questions.refetch} />;
  if (!questions.data?.length)
    return (
      <EmptyState title="No questions yet" className="h-full" action={<Link to="../data"><Button variant="primary">Import a dataset</Button></Link>}>
        Import answers to open questions (JSON, CSV or HTML). Lantern embeds them, projects them to 2D and clusters them automatically.
      </EmptyState>
    );

  const visibleCount = visible.reduce((a, b) => a + b, 0);
  const total = pts?.answer_ids.length ?? 0;
  const human = records.filter((r) => r.consensus || r.status === "conflict").length;
  const predicted = records.filter((r) => r.status === "pred_ok" || r.status === "pred_bad").length;

  return (
    <div ref={workspace} className="flex h-full flex-col bg-bg">
      <Group orientation="horizontal" className="min-h-0 flex-1">
        <Panel id="left" defaultSize="264px" minSize="200px" maxSize="420px" collapsible collapsedSize="0px" className="app-sidebar bg-surface">
          <Sidebar
            pid={pid}
            questions={questions.data}
            groups={groups.data ?? []}
            scope={scope}
            onScope={setScope}
            projections={scopeProjections}
            active={active}
            onProjection={setProjection}
            points={pts}
            colorBy={colorBy}
            onColorBy={setColorBy}
            filters={filters}
            onFilters={setFilters}
            clusters={clusters.data}
            onSelectCluster={selectCluster}
            onSelectDataset={selectDataset}
            pal={pal}
            canEdit={canAnnotate}
            members={members.data ?? []}
            viewUser={viewUser}
            onViewUser={setViewUser}
            myId={user?.id}
          />
        </Panel>
        <Separator />
        <Panel id="center" minSize="320px">
          <div className="flex h-full flex-col">
            {/* toolbar */}
            <div className="flex h-12 shrink-0 items-center gap-2 border-b border-line bg-surface px-3">
              <div className="flex border-[1.5px] border-ink" role="radiogroup" aria-label="Selection tool">
                <ToolButton active={tool === "lasso"} onClick={() => setTool("lasso")} label="Lasso" hotkey="L" icon={<Lasso className="size-3.5" />} />
                <ToolButton active={tool === "rect"} onClick={() => setTool("rect")} label="Rect" hotkey="R" icon={<SquareDashed className="size-3.5" />} />
                <ToolButton active={tool === "pan"} onClick={() => setTool("pan")} label="Pan" hotkey="V" icon={<Hand className="size-3.5" />} />
              </div>
              <div className="relative ml-1 w-[min(340px,40%)]">
                <Search className="pointer-events-none absolute top-1/2 left-2 size-3.5 -translate-y-1/2 text-faint" />
                <Input
                  ref={searchRef}
                  value={search}
                  onChange={(e) => {
                    setSearch(e.target.value);
                    setSemanticHits(null);
                  }}
                  onKeyDown={(e) => {
                    if (e.key === "Enter" && e.shiftKey) runSemanticSearch();
                    else if (e.key === "Enter" && highlight) onSelect(Array.from(highlight.keys()).filter((i) => highlight[i] && visible[i]), "replace");
                  }}
                  placeholder="Search text  ·  Enter selects  ·  Shift+Enter by meaning"
                  className="h-7 pr-16 pl-7 text-[12.5px]"
                  aria-label="Search answers"
                />
                {(search || semanticHits) && (
                  <div className="absolute top-1/2 right-1.5 flex -translate-y-1/2 items-center gap-1">
                    <span className="tabular text-[11px] text-faint">{matchCount}</span>
                    <button aria-label="Clear search" onClick={() => { setSearch(""); setSemanticHits(null); }} className="text-faint hover:text-fg">
                      <X className="size-3.5" />
                    </button>
                  </div>
                )}
              </div>
              <Tooltip content="Highlight the 50 answers closest in meaning (embedding search), not just matching words">
                <Button size="xs" variant={semanticHits ? "primary" : "ghost"} icon={<Sparkles className="size-3" />} onClick={runSemanticSearch} disabled={!search.trim()}>
                  Semantic
                </Button>
              </Tooltip>
              <div className="ml-auto flex items-center gap-0.5">
                <IconButton label="Zoom in (+)" icon={<Plus className="size-3.5" />} onClick={() => scatter.current?.zoomBy(1.4)} />
                <IconButton label="Zoom out (−)" icon={<Minus className="size-3.5" />} onClick={() => scatter.current?.zoomBy(1 / 1.4)} />
                <IconButton label="Fit visible points (F)" icon={<Scan className="size-3.5" />} onClick={() => scatter.current?.fitVisible()} />
                <IconButton label="Reset zoom (Shift+0)" icon={<Maximize className="size-3.5" />} onClick={() => scatter.current?.resetZoom()} />
                <IconButton label="Fullscreen" icon={<Expand className="size-3.5" />} onClick={toggleFullscreen} />
                <Button size="xs" variant="ghost" onClick={() => setHelpOpen(true)}>
                  <Kbd>?</Kbd>
                </Button>
              </div>
            </div>

            {/* canvas */}
            <div className="ticks relative m-4 min-h-0 flex-1 border border-line">
              {pts && active ? (
                <ScatterCanvas
                  ref={scatter}
                  points={pts}
                  styles={styles}
                  visible={visible}
                  highlight={highlight}
                  selected={selected}
                  focused={focused}
                  tool={tool}
                  pal={pal}
                  clusterLabels={clusterLabels}
                  onSelect={onSelect}
                  onPointClick={(i, additive) => {
                    if (i === null) {
                      if (!additive) setSelected(new Set());
                      return;
                    }
                    if (additive) onSelect([i], selected.has(i) ? "subtract" : "add");
                    else {
                      setSelected(new Set([i]));
                      setFocused(i);
                    }
                  }}
                  renderTooltip={(i) => {
                    const r = records[i];
                    return (
                      <>
                        <div className="line-clamp-4 leading-snug">{pts.text[i]}</div>
                        <div className="mt-1.5 flex flex-wrap items-center gap-1 text-[11px] text-faint">
                          {r?.consensus ? <LabelChip label={r.consensus} /> : r?.predicted ? <LabelChip label={r.predicted} predicted /> : null}
                          {r?.confidence != null && !r.consensus && <span className="tabular">conf {r.confidence.toFixed(2)}</span>}
                          <span>{pts.language[i]}</span>·<span>{pts.source_type[i]}</span>
                          {pts.source_model[i] && <span>· {pts.source_model[i]}</span>}
                          {pts.cluster[i] !== null && <span>· {pts.cluster[i] === -1 ? "outlier" : `cluster ${pts.cluster[i]}`}</span>}
                          {pts.placed_later?.[i] && <span>· added after this map was computed</span>}
                        </div>
                      </>
                    );
                  }}
                />
              ) : points.isLoading ? (
                <LoadingBlock label="Loading points" className="h-full" />
              ) : pending ? (
                <PipelineProgress />
              ) : (
                <EmptyState title="No projection for this selection" className="h-full">
                  {scope.length > 1 ? "Create a projection for this question group with a multilingual embedding model (sidebar, Projection → New)." : "Generate embeddings and a projection from the Dataset page."}
                </EmptyState>
              )}
              {selected.size > 0 && (
                <div className="pointer-events-none absolute bottom-3 left-1/2 -translate-x-1/2">
                  <div className="pointer-events-auto flex items-center gap-3 bg-ink px-3 py-1.5 font-mono text-[11px] text-on-ink">
                    <span className="tabular font-semibold">{selected.size.toLocaleString()} SELECTED</span>
                    <span className="opacity-70">1 OK · 2 BAD · 3 UNSURE · ESC CLEAR</span>
                  </div>
                </div>
              )}
            </div>
          </div>
        </Panel>
        <Separator />
        <Panel id="right" defaultSize="340px" minSize="260px" maxSize="560px" className="app-inspector bg-surface">
          {pts && active ? (
            <Inspector
              pid={pid}
              points={pts}
              records={records}
              questions={questions.data}
              selected={selected}
              focused={focused}
              canAnnotate={canAnnotate}
              busy={annotate.isPending}
              embeddingModel={active.embedding_model}
              onFocus={setFocused}
              onDeselect={(i) => setSelected((s) => applySelection(s, [i], "subtract"))}
              onAnnotate={doAnnotate}
              onAcceptPredictions={acceptPredictions}
              onUndo={doUndo}
              onSelectAnswerIds={selectAnswerIds}
            />
          ) : (
            <EmptyState title="Inspector" className="h-full">
              Selected answers and annotation controls appear here.
            </EmptyState>
          )}
        </Panel>
      </Group>

      {/* status bar */}
      <footer className="app-statusbar flex h-[30px] shrink-0 items-center gap-6 border-t-2 border-ink bg-surface px-4 font-mono text-[10.5px] tracking-[0.06em] uppercase">
        <span className="tabular">{total.toLocaleString()} answers</span>
        {visibleCount !== total && <span className="tabular">{visibleCount.toLocaleString()} visible</span>}
        <span className="tabular">{selected.size.toLocaleString()} selected</span>
        <span className="tabular">human {total ? ((human / total) * 100).toFixed(1) : "0.0"}%</span>
        <span className="tabular">predicted {total ? ((predicted / total) * 100).toFixed(1) : "0.0"}%</span>
        <span className="flex items-center gap-1.5 text-muted">
          {evaluating ? (
            <>
              <span className="size-1.5 animate-pulse bg-ink" /> updating predictions
            </>
          ) : predictions[0]?.created_at ? (
            <>predictions from {new Date(predictions[0].created_at).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })}</>
          ) : (
            <span>no predictions yet</span>
          )}
        </span>
        <span className="ml-auto truncate text-muted">{active ? `${active.embedding_model.split("/").pop()} · ${algorithmLabel(active)} v${active.version}` : ""}</span>
        <span className={cx("flex items-center gap-1.5", active ? "text-ok" : "text-muted")}>
          <span className={cx("size-1.5", active ? "bg-ok" : "bg-faint")} /> {active ? "model ready" : "no model"}
        </span>
      </footer>
      <div className="app-keybar flex h-[26px] shrink-0 items-center gap-x-4 overflow-hidden border-t border-line bg-surface-2 px-4 font-mono text-[10.5px]" aria-label="Keyboard shortcuts">
        {KEYS.map(([k, v]) => (
          <span key={k} className="flex shrink-0 items-center gap-1.5">
            <Kbd>{k}</Kbd>
            <span className="text-muted">{v}</span>
          </span>
        ))}
      </div>

      <ShortcutsDialog open={helpOpen} onOpenChange={setHelpOpen} />
    </div>
  );
}

function ToolButton({ active, onClick, label, hotkey, icon }: { active: boolean; onClick: () => void; label: string; hotkey: string; icon: React.ReactNode }) {
  return (
    <button
      role="radio"
      aria-checked={active}
      aria-label={`${label} (${hotkey})`}
      onClick={onClick}
      className={cx(
        "flex h-8 items-center gap-1.5 border-l-[1.5px] border-ink px-2.5 font-mono text-[11px] font-semibold tracking-[0.05em] whitespace-nowrap uppercase first:border-l-0",
        active ? "bg-ink text-on-ink" : "text-fg hover:bg-surface-2",
      )}
    >
      {icon}
      <span>
        {hotkey} · {label}
      </span>
    </button>
  );
}

const KEYS: [string, string][] = [
  ["1", "OK"],
  ["2", "BAD"],
  ["3", "Unsure"],
  ["0", "Remove"],
  ["L", "Lasso"],
  ["R", "Rect"],
  ["V", "Pan"],
  ["/", "Search"],
  ["Shift ↵", "By meaning"],
  ["^A", "Select all"],
  ["^Z", "Undo"],
  ["F", "Fit"],
  ["Z", "Zoom to selection"],
  ["Esc", "Clear"],
  ["?", "Help"],
];

function PipelineProgress() {
  const project = useOutletContext<Project>();
  const jobs = useJobs(project.id);
  const active = (jobs.data ?? []).filter((j) => j.status === "pending" || j.status === "running");
  const running = active.find((j) => j.status === "running");
  return (
    <div className="flex h-full flex-col items-center justify-center gap-3 px-6 text-center">
      <div className="text-[14px] font-medium">Preparing the semantic map</div>
      <div className="w-72 space-y-1.5">
        {["import", "embedding", "projection"].map((type) => {
          const j = (jobs.data ?? []).find((x) => x.job_type === type);
          return (
            <div key={type} className="flex items-center gap-2 text-[12px]">
              <span className="w-20 text-left text-muted capitalize">{type}</span>
              <ProgressBar value={j?.status === "completed" ? 1 : j?.progress ?? 0} />
              <span className="w-16 text-right text-[11px] text-faint">{j?.status ?? "waiting"}</span>
            </div>
          );
        })}
      </div>
      <div className="max-w-sm text-[12px] text-faint">{running?.message ?? `${active.length} job(s) queued`}. The first run downloads the embedding model (~90 MB).</div>
      <Badge>{active.length} active</Badge>
    </div>
  );
}

function ShortcutsDialog({ open, onOpenChange }: { open: boolean; onOpenChange: (o: boolean) => void }) {
  const rows: [string, string][] = [
    ["L / R / V", "Lasso · rectangle · pan tool"],
    ["Space (hold)", "Pan temporarily"],
    ["Shift + drag / click", "Add to selection"],
    ["Alt + drag", "Remove from selection"],
    ["Ctrl + A", "Select all visible (or all search matches)"],
    ["Esc", "Close detail · clear selection"],
    ["1 or O", "Mark selection OK"],
    ["2 or B", "Mark selection BAD"],
    ["3 or U", "Mark selection UNSURE"],
    ["0 / Delete", "Remove your label"],
    ["Ctrl + Z", "Undo your last operation"],
    ["/", "Search"],
    ["Enter (in search)", "Select all text matches"],
    ["Shift + Enter", "Semantic search (by meaning)"],
    ["F", "Fit visible points"],
    ["Z", "Zoom to selection"],
    ["+ / −", "Zoom"],
    ["Shift + 0", "Reset zoom"],
  ];
  return (
    <Dialog open={open} onOpenChange={onOpenChange} title="Keyboard shortcuts" width="max-w-md">
      <dl className="grid grid-cols-[auto_1fr] gap-x-4 gap-y-1.5 text-[12.5px]">
        {rows.map(([k, v]) => (
          <div key={k} className="contents">
            <dt>
              <Kbd>{k}</Kbd>
            </dt>
            <dd className="text-muted">{v}</dd>
          </div>
        ))}
      </dl>
    </Dialog>
  );
}
