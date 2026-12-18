// Left sidebar: scope (question / translation group), projection version, colouring, filters, clusters.
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Eye, EyeOff, Languages, Layers, Plus, RotateCw } from "lucide-react";
import { useState } from "react";

import { Badge, Button, Checkbox, Dialog, Field, Input, ProgressBar, Select, Tooltip, cx } from "@/components/ui";
import { useToast } from "@/components/ui/toast";
import { keys, useEmbeddingModels } from "@/hooks/queries";
import { api, errorMessage } from "@/services/api";
import { plainQuestion } from "@/components/QuestionText";
import type { Clustering, Member, ProjectionPoints, ProjectionSet, Question, QuestionGroup } from "@/types/api";

import { categories, categoryColor, COLOR_BY_LABEL, type ColorBy, type Filters, type Palette, type PointStatus } from "./model";

interface Props {
  pid: string;
  questions: Question[];
  groups: QuestionGroup[];
  scope: string[];
  onScope: (ids: string[]) => void;
  projections: ProjectionSet[];
  active?: ProjectionSet;
  onProjection: (id: string) => void;
  points?: ProjectionPoints;
  colorBy: ColorBy;
  onColorBy: (c: ColorBy) => void;
  filters: Filters;
  onFilters: (f: Filters) => void;
  clusters?: Clustering;
  onSelectCluster: (id: number, additive: boolean) => void;
  onSelectDataset: (index: number, additive: boolean) => void;
  pal: Palette;
  canEdit: boolean;
  members: Member[];
  viewUser: string;
  onViewUser: (v: string) => void;
  myId?: string;
}

const STATUS_FILTERS: { value: PointStatus; label: string }[] = [
  { value: "none", label: "Unannotated" },
  { value: "ok", label: "OK (human)" },
  { value: "bad", label: "BAD (human)" },
  { value: "unsure", label: "Unsure (human)" },
  { value: "conflict", label: "Annotator conflict" },
  { value: "pred_ok", label: "Predicted OK" },
  { value: "pred_bad", label: "Predicted BAD" },
  { value: "uncertain", label: "Prediction uncertain" },
];

export function Sidebar(props: Props) {
  const { points, filters } = props;
  const [newOpen, setNewOpen] = useState(false);
  const toggle = <T,>(set: Set<T>, v: T) => {
    const next = new Set(set);
    if (next.has(v)) next.delete(v);
    else next.add(v);
    return next;
  };
  const languages = points ? categories(points.language) : [];
  const sources = points ? categories(points.source_type) : [];

  return (
    <div className="scroll-thin flex h-full flex-col gap-4 overflow-y-auto px-3 py-3">
      <Block n={1} title="Question">
        <ul className="-mx-1 space-y-0.5">
          {props.questions.map((q) => {
            const active = props.scope.length === 1 && props.scope[0] === q.id;
            return (
              <li key={q.id}>
                <button
                  onClick={() => props.onScope([q.id])}
                  className={cx("w-full px-2 py-1.5 text-left transition-colors", active ? "bg-ink text-on-ink [&_*]:text-on-ink" : "hover:bg-surface-2")}
                >
                  <div className="flex items-start gap-1.5">
                    <span data-lang={q.language} className="lang-tag mt-px font-mono text-[10.5px] font-semibold text-faint uppercase">{q.language}</span>
                    <span className={cx("line-clamp-2 flex-1 text-[12.5px] leading-snug", active && "font-medium")}>{plainQuestion(q)}</span>
                  </div>
                  <div className="mt-1 flex items-center gap-2 pl-5">
                    <ProgressBar value={q.answer_count ? q.annotated_count / q.answer_count : 0} tone="ok" className="h-1" />
                    <span className="tabular shrink-0 text-[10.5px] text-faint">
                      {q.annotated_count}/{q.answer_count}
                    </span>
                  </div>
                </button>
              </li>
            );
          })}
        </ul>
        {props.groups.length > 0 && (
          <div className="mt-2 space-y-1">
            <div className="label flex items-center gap-1.5 pt-1">
              <Languages className="size-3" /> Translation groups
            </div>
            {props.groups.map((g) => {
              const active = sameSet(g.question_ids, props.scope);
              return (
                <button
                  key={g.question_ids.join()}
                  onClick={() => props.onScope(g.question_ids)}
                  className={cx("flex w-full items-baseline gap-2 px-2 py-1.5 text-left text-[12.5px]", active ? "bg-ink text-on-ink [&_*]:text-on-ink" : "hover:bg-surface-2")}
                >
                  <span className="shrink-0 font-semibold">{g.question_ids.length} questions</span>
                  <span className="font-mono text-[10.5px] text-muted uppercase">{g.languages.join(" ")}</span>
                  <span className="ml-auto truncate font-mono text-[10px] text-muted uppercase">{g.relation_types.map((t) => t.toLowerCase()).join(" + ")}</span>
                </button>
              );
            })}
          </div>
        )}
      </Block>

      <Block
        n={2}
        title="Projection"
        action={
          props.canEdit && (
            <Button size="xs" variant="ghost" icon={<Plus className="size-3" />} onClick={() => setNewOpen(true)}>
              New
            </Button>
          )
        }
      >
        {props.projections.length === 0 ? (
          <div className="text-[12px] text-faint">No projection for this scope yet.</div>
        ) : (
          <Select value={props.active?.id ?? ""} onChange={(e) => props.onProjection(e.target.value)} aria-label="Projection version">
            {props.projections.map((p) => (
              <option key={p.id} value={p.id} disabled={p.status !== "completed"}>
                v{p.version} · {algorithmLabel(p)} · seed {p.random_seed}
                {p.status !== "completed" ? ` (${p.status})` : ""}
              </option>
            ))}
          </Select>
        )}
        {props.active && <ProjectionFacts p={props.active} />}
      </Block>

      <Block n={3} title="Colour by">
        <Select value={props.colorBy} onChange={(e) => props.onColorBy(e.target.value as ColorBy)} aria-label="Colour points by">
          {(Object.keys(COLOR_BY_LABEL) as ColorBy[])
            .filter((c) => c !== "question" || props.scope.length > 1)
            .map((c) => (
              <option key={c} value={c}>
                {COLOR_BY_LABEL[c]}
              </option>
            ))}
        </Select>
        {points && <Legend colorBy={props.colorBy} points={points} pal={props.pal} />}
      </Block>

      <Block n={4} title="Labels shown">
        <Select value={props.viewUser} onChange={(e) => props.onViewUser(e.target.value)} aria-label="Whose labels to show">
          <option value="all">All annotators (consensus)</option>
          {props.myId && <option value={props.myId}>Only mine</option>}
          {props.members
            .filter((m) => m.user.id !== props.myId)
            .map((m) => (
              <option key={m.user.id} value={m.user.id}>
                Only {m.user.display_name || m.user.username}
              </option>
            ))}
        </Select>
        {props.viewUser !== "all" && <p className="mt-1 text-[11px] text-faint">Colours show one person's labels; predictions still use everyone's consensus.</p>}
      </Block>

      {points && (points.datasets?.length ?? 0) > 0 && (
        <Block n={5} title="Datasets">
          <ul className="-mx-1 space-y-0.5">
            {points.datasets.map((d, i) => {
              const count = points.dataset_index.filter((x) => x === i).length;
              return (
                <li key={d.id ?? "manual"} className="group flex items-center gap-1.5 rounded-md px-1 py-1 hover:bg-surface-2">
                  <button className="min-w-0 flex-1 text-left" onClick={(e) => props.onSelectDataset(i, e.shiftKey)} title="Select all answers from this dataset (shift adds)">
                    <span className="block truncate text-[12px]">{d.name}</span>
                  </button>
                  <span className="tabular text-[10.5px] text-faint">{count}</span>
                  <button className="text-faint opacity-0 group-hover:opacity-100 hover:text-fg" onClick={() => props.onFilters({ ...filters, datasets: toggle(filters.datasets, i) })} aria-label="Show only this dataset">
                    {filters.datasets.has(i) ? <Eye className="size-3.5 text-accent opacity-100" /> : <EyeOff className="size-3.5" />}
                  </button>
                </li>
              );
            })}
          </ul>
        </Block>
      )}

      <Block
        n={6}
        title="Filters"
        action={
          (filters.languages.size || filters.sources.size || filters.statuses.size || filters.clusters.size || filters.datasets.size || filters.hideDuplicates) ? (
            <Button size="xs" variant="ghost" onClick={() => props.onFilters({ languages: new Set(), sources: new Set(), statuses: new Set(), clusters: new Set(), datasets: new Set(), hideDuplicates: false })}>
              Clear
            </Button>
          ) : null
        }
      >
        <div className="space-y-2.5">
          {languages.length > 1 && (
            <ChipGroup label="Language" values={languages} active={filters.languages} onToggle={(v) => props.onFilters({ ...filters, languages: toggle(filters.languages, v) })} />
          )}
          {sources.length > 1 && <ChipGroup label="Source" values={sources} active={filters.sources} onToggle={(v) => props.onFilters({ ...filters, sources: toggle(filters.sources, v) })} />}
          <div>
            <div className="mb-1 text-[11px] text-faint">Status</div>
            <div className="grid grid-cols-1 gap-0.5">
              {STATUS_FILTERS.map((s) => (
                <Checkbox key={s.value} checked={filters.statuses.has(s.value)} onChange={() => props.onFilters({ ...filters, statuses: toggle(filters.statuses, s.value) })} label={s.label} />
              ))}
            </div>
          </div>
          <Checkbox checked={filters.hideDuplicates} onChange={(v) => props.onFilters({ ...filters, hideDuplicates: v })} label="Hide exact duplicates" />
        </div>
      </Block>

      <Block n={7} title="Clusters" action={props.clusters?.algorithm && <span className="text-[10.5px] text-faint">{props.clusters.algorithm}</span>}>
        <ClusterList {...props} toggleFilter={(id) => props.onFilters({ ...filters, clusters: toggle(filters.clusters, id) })} />
      </Block>

      {props.active && <NewProjectionDialog open={newOpen} onOpenChange={setNewOpen} pid={props.pid} scope={props.scope} onCreated={props.onProjection} current={props.active} />}
    </div>
  );
}

function Block({ n, title, action, children }: { n: number; title: string; action?: React.ReactNode; children: React.ReactNode }) {
  return (
    <section>
      <div className="mb-2 flex h-6 items-center justify-between border-b border-line">
        <h2 className="label">
          {String(n).padStart(2, "0")} / {title}
        </h2>
        {action}
      </div>
      {children}
    </section>
  );
}

function ChipGroup({ label, values, active, onToggle }: { label: string; values: string[]; active: Set<string>; onToggle: (v: string) => void }) {
  return (
    <div>
      <div className="mb-1 text-[11px] text-faint">{label}</div>
      <div className="flex flex-wrap gap-1">
        {values.map((v) => (
          <button
            key={v}
            onClick={() => onToggle(v)}
            aria-pressed={active.has(v)}
            className={cx("h-6 rounded border px-2 font-mono text-[11px]", active.has(v) ? "border-accent bg-accent-soft text-accent" : "border-line text-muted hover:text-fg")}
          >
            {v}
          </button>
        ))}
      </div>
    </div>
  );
}

function ProjectionFacts({ p }: { p: ProjectionSet }) {
  const params = Object.entries(p.parameters).filter(([k]) => k !== "note");
  return (
    <dl className="mt-2 grid grid-cols-[auto_1fr] gap-x-2 gap-y-0.5 text-[11.5px]">
      <dt className="text-faint">Model</dt>
      <dd className="truncate font-mono text-[10.5px]" title={p.embedding_model}>
        {p.embedding_model.split("/").pop()}
      </dd>
      {params.map(([k, v]) => (
        <div key={k} className="contents">
          <dt className="text-faint">{k}</dt>
          <dd className="font-mono text-[10.5px]">{String(v)}</dd>
        </div>
      ))}
      <dt className="text-faint">Points</dt>
      <dd className="tabular font-mono text-[10.5px]">{p.point_count.toLocaleString()}</dd>
      {p.quality.trustworthiness != null && (
        <>
          <dt className="text-faint">
            <Tooltip content={`How well the 2D map keeps neighbourhoods from the ${p.embedding_model.includes("mpnet") ? 768 : 384}-dimensional space (1.0 = no false neighbours). Measured on ${p.quality.sample_size} points, k=${p.quality.k}.`}>
              <span className="cursor-help underline decoration-dotted">Trustworthiness</span>
            </Tooltip>
          </dt>
          <dd className="tabular font-mono text-[10.5px]">{p.quality.trustworthiness.toFixed(3)}</dd>
          <dt className="text-faint">
            <Tooltip content={`Share of each answer's ${p.quality.k} nearest neighbours (cosine, full embedding) that are also among its ${p.quality.k} nearest points on the map.`}>
              <span className="cursor-help underline decoration-dotted">kNN kept</span>
            </Tooltip>
          </dt>
          <dd className="tabular font-mono text-[10.5px]">{((p.quality.knn_preservation ?? 0) * 100).toFixed(0)}%</dd>
        </>
      )}
    </dl>
  );
}

function Legend({ colorBy, points, pal }: { colorBy: ColorBy; points: ProjectionPoints; pal: Palette }) {
  if (colorBy === "status") {
    const items = [
      { c: pal.unlabelled, l: "Unannotated" },
      { c: pal.ok, l: "OK" },
      { c: pal.bad, l: "BAD" },
      { c: pal.unsure, l: "Unsure" },
    ];
    return (
      <div className="mt-2 grid grid-cols-2 gap-x-2 gap-y-1 text-[11.5px]">
        {items.map((i) => (
          <span key={i.l} className="flex items-center gap-1.5">
            <span className="size-2.5" style={{ background: i.c }} />
            {i.l}
          </span>
        ))}
        <span className="flex items-center gap-1.5">
          <span className="size-2.5 border-[1.5px]" style={{ borderColor: pal.ok, background: `color-mix(in srgb, ${pal.ok} 30%, transparent)` }} />
          Predicted
        </span>
        <span className="flex items-center gap-1.5">
          <span className="size-2.5 border-[1.5px]" style={{ borderColor: pal.selected }} />
          Selected
        </span>
      </div>
    );
  }
  if (colorBy === "confidence") {
    return (
      <div className="mt-2 text-[11px] text-faint">
        <div className="h-2 rounded" style={{ background: "linear-gradient(90deg, rgb(240,160,32), rgb(76,82,224))" }} />
        <div className="mt-0.5 flex justify-between">
          <span>0.5 coin flip</span>
          <span>1.0</span>
        </div>
        Grey: no prediction
      </div>
    );
  }
  if (colorBy === "annotators") {
    return <div className="mt-2 text-[11px] text-faint">Grey: nobody · light: one annotator · dark: two or more · red ring: disagreement</div>;
  }
  const values =
    colorBy === "cluster"
      ? null
      : colorBy === "dataset"
        ? (points.datasets ?? []).map((d) => d.name)
      : colorBy === "source"
        ? categories(points.source_type)
        : colorBy === "language"
          ? categories(points.language)
          : colorBy === "model"
            ? categories(points.source_model)
            : points.question_ids.map((_, i) => `Question ${i + 1}`);
  if (!values) return <div className="mt-2 text-[11px] text-faint">Colours follow the cluster list below; grey = outliers.</div>;
  return (
    <div className="mt-2 flex flex-wrap gap-x-3 gap-y-1 text-[11.5px]">
      {values.map((v, i) => (
        <span key={v} className="flex items-center gap-1.5">
          <span className="size-2.5" style={{ background: v === "—" ? pal.unlabelled : categoryColor(i) }} />
          {v}
        </span>
      ))}
    </div>
  );
}

function ClusterList(props: Props & { toggleFilter: (id: number) => void }) {
  const { clusters, filters } = props;
  if (!clusters?.clusters) return <div className="text-[12px] text-faint">No clustering for this projection.</div>;
  const all = [...clusters.clusters].sort((a, b) => b.size - a.size);
  return (
    <div className="space-y-1">
      <div className="text-[11px] text-faint">
        {clusters.n_clusters} clusters · {clusters.n_outliers} outliers · click to select, shift-click to add
      </div>
      <ul className="-mx-1 space-y-0.5">
        {all.map((c) => {
          const s = c.annotation_stats ?? {};
          const total = s.total || c.size;
          return (
            <li key={c.cluster_id} className="group flex items-center gap-1.5 rounded-md px-1 py-1 hover:bg-surface-2">
              <span className="size-2 shrink-0" style={{ background: categoryColor(c.cluster_id) }} />
              <button className="min-w-0 flex-1 text-left" onClick={(e) => props.onSelectCluster(c.cluster_id, e.shiftKey)}>
                <div className="flex items-baseline gap-1.5">
                  <span className="font-mono text-[10.5px] text-faint">#{c.cluster_id}</span>
                  <span className="truncate text-[12px]">{c.keywords.slice(0, 3).join(", ") || "—"}</span>
                  <span className="tabular ml-auto shrink-0 text-[10.5px] text-faint">{c.size}</span>
                </div>
                <div className="mt-0.5 flex h-1 overflow-hidden bg-surface-3" title={`${s.OK ?? 0} OK · ${s.BAD ?? 0} BAD · ${s.UNSURE ?? 0} unsure · ${s.unannotated ?? 0} unannotated`}>
                  <div className="bg-ok" style={{ width: `${((s.OK ?? 0) / total) * 100}%` }} />
                  <div className="bg-bad" style={{ width: `${((s.BAD ?? 0) / total) * 100}%` }} />
                  <div className="bg-unsure" style={{ width: `${(((s.UNSURE ?? 0) + (s.conflict ?? 0)) / total) * 100}%` }} />
                </div>
              </button>
              <button className="text-faint opacity-0 group-hover:opacity-100 hover:text-fg" onClick={() => props.toggleFilter(c.cluster_id)} aria-label="Show only this cluster">
                {filters.clusters.has(c.cluster_id) ? <Eye className="size-3.5 text-accent opacity-100" /> : <EyeOff className="size-3.5" />}
              </button>
            </li>
          );
        })}
        <li className="flex items-center gap-1.5 rounded-md px-1 py-1 hover:bg-surface-2">
          <span className="size-2 shrink-0 bg-unlabelled" />
          <button className="flex-1 text-left text-[12px] text-muted" onClick={(e) => props.onSelectCluster(-1, e.shiftKey)}>
            Outliers <span className="tabular float-right text-[10.5px] text-faint">{clusters.n_outliers}</span>
          </button>
        </li>
      </ul>
      <p className="pt-1 text-[11px] leading-snug text-faint">Clusters group similar wording. They are not labels: check a cluster before marking it all at once.</p>
    </div>
  );
}

function NewProjectionDialog({ open, onOpenChange, pid, scope, current, onCreated }: { open: boolean; onOpenChange: (o: boolean) => void; pid: string; scope: string[]; current: ProjectionSet; onCreated: (id: string) => void }) {
  const qc = useQueryClient();
  const toast = useToast();
  const models = useEmbeddingModels();
  const [algorithm, setAlgorithm] = useState<"umap" | "pca" | "tsne">(current.algorithm);
  const [seed, setSeed] = useState(String(current.random_seed));
  const [model, setModel] = useState(current.embedding_model);
  const [customModel, setCustomModel] = useState("");
  const [nNeighbors, setNNeighbors] = useState("15");
  const [minDist, setMinDist] = useState("0.1");
  const [perplexity, setPerplexity] = useState("30");
  const [clusterAlgo, setClusterAlgo] = useState("hdbscan");
  const [minCluster, setMinCluster] = useState("auto");
  const [nClusters, setNClusters] = useState("8");

  const create = useMutation({
    mutationFn: async () => {
      // A different model needs embeddings first; generating is idempotent (unchanged answers are skipped).
      const chosen = model === "__custom__" ? customModel.trim() : model;
      if (chosen !== current.embedding_model) await api.post(`/projects/${pid}/embeddings`, { model: chosen, question_ids: scope, then_project: false });
      const parameters = algorithm === "umap" ? { n_neighbors: Number(nNeighbors), min_dist: Number(minDist) } : algorithm === "tsne" ? { perplexity: Number(perplexity) } : {};
      const clustering = clusterAlgo === "none" ? null : { algorithm: clusterAlgo, parameters: clusterAlgo === "hdbscan" ? { min_cluster_size: minCluster === "auto" ? "auto" : Number(minCluster) } : { n_clusters: Number(nClusters) } };
      return api.post<ProjectionSet>(`/projects/${pid}/projections`, { question_ids: scope, algorithm, parameters, random_seed: Number(seed), embedding_model: chosen, clustering });
    },
    onSuccess: (ps) => {
      qc.invalidateQueries({ queryKey: keys.projections(pid) });
      qc.invalidateQueries({ queryKey: keys.jobs(pid) });
      toast({ message: `Projection v${ps.version} queued`, tone: "info" });
      onCreated(ps.id);
      onOpenChange(false);
    },
    onError: (e) => toast({ message: errorMessage(e), tone: "error" }),
  });

  return (
    <Dialog
      open={open}
      onOpenChange={onOpenChange}
      title="New projection"
      description="A new version is added; existing projections and their layouts stay unchanged."
      footer={
        <>
          <Button onClick={() => onOpenChange(false)}>Cancel</Button>
          <Button variant="primary" loading={create.isPending} onClick={() => create.mutate()} icon={<RotateCw className="size-3.5" />}>
            Compute
          </Button>
        </>
      }
    >
      <div className="grid grid-cols-2 gap-3">
        <Field label="Algorithm" hint={{ umap: "Keeps local and some global structure. Default.", pca: "Linear, fast, deterministic. Blurs clusters.", tsne: "Sharp local clusters; distances between clusters mean little." }[algorithm]}>
          <Select value={algorithm} onChange={(e) => setAlgorithm(e.target.value as "umap")}>
            <option value="umap">UMAP</option>
            <option value="pca">PCA</option>
            <option value="tsne">t-SNE</option>
          </Select>
        </Field>
        <Field label="Random seed" hint="Same seed + parameters = same layout">
          <Input type="number" value={seed} onChange={(e) => setSeed(e.target.value)} min={0} />
        </Field>
        <Field label="Embedding model" className="col-span-2" hint={scope.length > 1 ? "Several questions: use a multilingual model if languages differ." : undefined}>
          <Select value={model} onChange={(e) => setModel(e.target.value)}>
            {(models.data ?? []).map((m) => (
              <option key={m.name} value={m.name}>
                {m.name}
                {m.multilingual ? " (multilingual)" : ""}
              </option>
            ))}
            <option value="__custom__">Other Hugging Face model…</option>
          </Select>
        </Field>
        {model === "__custom__" && (
          <Field label="Hugging Face model id" className="col-span-2" hint="Any sentence-transformers model, e.g. BAAI/bge-small-en-v1.5 or intfloat/multilingual-e5-small. Downloaded on first use.">
            <Input value={customModel} onChange={(e) => setCustomModel(e.target.value)} placeholder="organisation/model-name" />
          </Field>
        )}
        {algorithm === "umap" && (
          <>
            <Field label="n_neighbors" hint="Small: local detail. Large: global shape.">
              <Input type="number" value={nNeighbors} min={2} max={200} onChange={(e) => setNNeighbors(e.target.value)} />
            </Field>
            <Field label="min_dist" hint="How tightly points pack (0–1)">
              <Input type="number" step="0.05" value={minDist} min={0} max={1} onChange={(e) => setMinDist(e.target.value)} />
            </Field>
          </>
        )}
        {algorithm === "tsne" && (
          <Field label="Perplexity" hint="Roughly the number of neighbours considered">
            <Input type="number" value={perplexity} min={2} max={100} onChange={(e) => setPerplexity(e.target.value)} />
          </Field>
        )}
        <Field label="Clustering" className="col-span-2" hint="Runs on a 10-dimensional UMAP of the embeddings, not on the 2D map.">
          <Select value={clusterAlgo} onChange={(e) => setClusterAlgo(e.target.value)}>
            <option value="hdbscan">HDBSCAN (density, finds outliers)</option>
            <option value="kmeans">k-means</option>
            <option value="agglomerative">Agglomerative (average linkage)</option>
            <option value="none">None</option>
          </Select>
        </Field>
        {clusterAlgo === "hdbscan" && (
          <Field label="min_cluster_size" hint='"auto" = 2.5% of answers, at least 10'>
            <Input value={minCluster} onChange={(e) => setMinCluster(e.target.value)} />
          </Field>
        )}
        {(clusterAlgo === "kmeans" || clusterAlgo === "agglomerative") && (
          <Field label="Number of clusters">
            <Input type="number" value={nClusters} min={2} max={100} onChange={(e) => setNClusters(e.target.value)} />
          </Field>
        )}
      </div>
      <div className="mt-3 flex items-center gap-1.5 text-[11.5px] text-faint">
        <Layers className="size-3.5" /> Scope: {scope.length} question{scope.length > 1 ? "s" : ""} <Badge className="ml-1">{current.point_count.toLocaleString()} answers</Badge>
      </div>
    </Dialog>
  );
}

export function sameSet(a: string[], b: string[]): boolean {
  return a.length === b.length && a.every((x) => b.includes(x));
}

/** The algorithm that actually ran: a UMAP request on very few distinct answers falls back to PCA. */
export function algorithmLabel(p: { algorithm: string; parameters?: Record<string, unknown> }): string {
  const used = p.parameters?.algorithm_used;
  return typeof used === "string" && used !== p.algorithm ? `${used.toUpperCase()} (${p.algorithm.toUpperCase()} requested)` : p.algorithm.toUpperCase();
}
