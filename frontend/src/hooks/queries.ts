// TanStack Query hooks: one place for query keys and fetchers.
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { api } from "@/services/api";
import type {
  AnnotationResult,
  AnnotationState,
  DatasetImport,
  DatasetStats,
  EmbeddingCoverage,
  EmbeddingModel,
  EvaluationRun,
  Job,
  Label,
  Member,
  Overview,
  Predictions,
  Project,
  ProjectionPoints,
  ProjectionSet,
  Question,
  QuestionGroup,
  Relation,
  ReviewQueue,
} from "@/types/api";

export const keys = {
  projects: ["projects"] as const,
  project: (pid: string) => ["project", pid] as const,
  questions: (pid: string) => ["project", pid, "questions"] as const,
  relations: (pid: string) => ["project", pid, "relations"] as const,
  groups: (pid: string) => ["project", pid, "groups"] as const,
  projections: (pid: string) => ["project", pid, "projections"] as const,
  points: (pid: string, psid: string) => ["project", pid, "points", psid] as const,
  clusters: (pid: string, psid: string) => ["project", pid, "clusters", psid] as const,
  state: (pid: string, qids: string[]) => ["project", pid, "annotation-state", ...qids] as const,
  predictions: (pid: string, qid: string) => ["project", pid, "predictions", qid] as const,
  jobs: (pid: string) => ["project", pid, "jobs"] as const,
  imports: (pid: string) => ["project", pid, "imports"] as const,
  stats: (pid: string) => ["project", pid, "dataset-stats"] as const,
  overview: (pid: string, qids: string[]) => ["project", pid, "overview", ...qids] as const,
  runs: (pid: string, qid?: string) => ["project", pid, "runs", qid ?? "all"] as const,
  members: (pid: string) => ["project", pid, "members"] as const,
  embeddings: (pid: string) => ["project", pid, "embeddings"] as const,
  review: (pid: string, qid: string) => ["project", pid, "review", qid] as const,
};

export const useProjects = () => useQuery({ queryKey: keys.projects, queryFn: () => api.get<Project[]>("/projects") });
export const useProject = (pid: string) => useQuery({ queryKey: keys.project(pid), queryFn: () => api.get<Project>(`/projects/${pid}`) });
export const useQuestions = (pid: string) => useQuery({ queryKey: keys.questions(pid), queryFn: () => api.get<Question[]>(`/projects/${pid}/questions`) });
export const useRelations = (pid: string) => useQuery({ queryKey: keys.relations(pid), queryFn: () => api.get<Relation[]>(`/projects/${pid}/question-relations`) });
export const useQuestionGroups = (pid: string) => useQuery({ queryKey: keys.groups(pid), queryFn: () => api.get<QuestionGroup[]>(`/projects/${pid}/question-groups`) });
export const useEmbeddingModels = () => useQuery({ queryKey: ["embedding-models"], queryFn: () => api.get<EmbeddingModel[]>("/embedding-models"), staleTime: Infinity });
export const useEmbeddingCoverage = (pid: string) => useQuery({ queryKey: keys.embeddings(pid), queryFn: () => api.get<EmbeddingCoverage[]>(`/projects/${pid}/embeddings`) });
export const useMembers = (pid: string) => useQuery({ queryKey: keys.members(pid), queryFn: () => api.get<Member[]>(`/projects/${pid}/members`) });
export const useImports = (pid: string) => useQuery({ queryKey: keys.imports(pid), queryFn: () => api.get<DatasetImport[]>(`/projects/${pid}/imports`) });
export const useDatasetStats = (pid: string) => useQuery({ queryKey: keys.stats(pid), queryFn: () => api.get<DatasetStats>(`/projects/${pid}/stats/dataset`) });

export const useProjections = (pid: string) =>
  useQuery({
    queryKey: keys.projections(pid),
    queryFn: () => api.get<ProjectionSet[]>(`/projects/${pid}/projections`),
    refetchInterval: (q) => (q.state.data?.some((p) => p.status === "pending" || p.status === "running") ? 2000 : false),
  });

export const usePoints = (pid: string, psid: string | undefined) =>
  useQuery({
    queryKey: keys.points(pid, psid ?? ""),
    queryFn: () => api.get<ProjectionPoints>(`/projects/${pid}/projections/${psid}/points`),
    enabled: !!psid,
    staleTime: Infinity, // a projection never changes once computed
  });

export const useClusters = (pid: string, psid: string | undefined) =>
  useQuery({
    queryKey: keys.clusters(pid, psid ?? ""),
    queryFn: () => api.get<ProjectionSet["clustering"]>(`/projects/${pid}/projections/${psid}/clusters`),
    enabled: !!psid,
  });

export const useAnnotationState = (pid: string, qids: string[], viewUserId?: string) =>
  useQuery({
    queryKey: [...keys.state(pid, qids), viewUserId ?? "all"],
    queryFn: () => api.get<AnnotationState>(`/projects/${pid}/annotations/state`, { question_ids: qids, view_user_id: viewUserId }),
    enabled: qids.length > 0,
  });

export const usePredictions = (pid: string, qid: string | undefined, model?: string) =>
  useQuery({
    queryKey: [...keys.predictions(pid, qid ?? ""), model ?? ""],
    queryFn: () => api.get<Predictions>(`/projects/${pid}/questions/${qid}/predictions`, { embedding_model: model }),
    enabled: !!qid,
  });

export const useJobs = (pid: string) =>
  useQuery({
    queryKey: keys.jobs(pid),
    queryFn: () => api.get<Job[]>(`/projects/${pid}/jobs`, { limit: 30 }),
    refetchInterval: (q) => (q.state.data?.some((j) => j.status === "pending" || j.status === "running") ? 1200 : 10_000),
  });

export const useOverview = (pid: string, qids: string[]) =>
  useQuery({ queryKey: keys.overview(pid, qids), queryFn: () => api.get<Overview>(`/projects/${pid}/stats/overview`, { question_ids: qids }) });

export const useEvaluationRuns = (pid: string, qid?: string) =>
  useQuery({ queryKey: keys.runs(pid, qid), queryFn: () => api.get<EvaluationRun[]>(`/projects/${pid}/evaluations`, { question_id: qid, limit: 100 }) });

export const useReviewQueue = (pid: string, qid: string | undefined) =>
  useQuery({
    queryKey: keys.review(pid, qid ?? ""),
    queryFn: () => api.get<ReviewQueue>(`/projects/${pid}/review-queue`, { question_id: qid, limit: 60 }),
    enabled: !!qid,
  });

/** Annotate (or remove with label null). Invalidates everything that depends on labels, never the projection points. */
export function useAnnotate(pid: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: { answer_ids: string[]; label: Label | null; comment?: string | null }) => api.post<AnnotationResult>(`/projects/${pid}/annotations`, body),
    onSuccess: () => invalidateLabels(qc, pid),
  });
}

export function useUndo(pid: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: () => api.post<AnnotationResult>(`/projects/${pid}/annotations/undo`),
    onSuccess: () => invalidateLabels(qc, pid),
  });
}

export function invalidateLabels(qc: ReturnType<typeof useQueryClient>, pid: string) {
  for (const k of ["annotation-state", "clusters", "overview", "review", "jobs", "runs", "answers", "answer-detail", "history"]) {
    qc.invalidateQueries({ queryKey: ["project", pid, k] });
  }
  qc.invalidateQueries({ queryKey: keys.project(pid) });
  qc.invalidateQueries({ queryKey: keys.projects });
}
