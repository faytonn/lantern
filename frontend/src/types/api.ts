// Types mirroring backend/app/schemas. Keep in sync with the OpenAPI document at /api/openapi.json.

export type UUID = string;
export type Label = "OK" | "BAD" | "UNSURE";
export type ProjectRole = "owner" | "annotator" | "viewer";
export type JobStatus = "pending" | "running" | "completed" | "failed" | "cancelled";
export type JobType = "import" | "embedding" | "projection" | "clustering" | "evaluation";
export type ConsensusStatus = "none" | "single" | "agreement" | "conflict";
export type ValidationStatus = "human_verified" | "human_conflict" | "predicted" | "uncertain" | "unannotated";
export type RelationType = "INDEPENDENT" | "TRANSLATION" | "INSPIRED";

export interface ApiErrorBody {
  error: { code: string; message: string; details?: unknown };
}

export interface User {
  id: UUID;
  email: string;
  username: string;
  display_name: string | null;
  role: "admin" | "user";
  created_at: string;
}
export interface UserBrief {
  id: UUID;
  username: string;
  display_name: string | null;
}
export interface TokenResponse {
  access_token: string;
  token_type: string;
  expires_in: number;
  user: User;
}

export interface Project {
  id: UUID;
  name: string;
  description: string | null;
  owner_id: UUID;
  settings: Record<string, unknown>;
  created_at: string;
  updated_at: string;
  my_role: ProjectRole;
  question_count: number;
  answer_count: number;
  annotated_count: number;
  member_count: number;
  last_activity_at: string | null;
}
export interface Member {
  user: UserBrief;
  role: ProjectRole;
  created_at: string;
}

export interface Question {
  id: UUID;
  project_id: UUID;
  title: string | null;
  text: string;
  text_format: "text" | "html";
  language: string;
  external_id: string | null;
  reference_answer: string | null;
  created_at: string;
  answer_count: number;
  annotated_count: number;
  languages: string[];
}
export interface Relation {
  id: UUID;
  source_question_id: UUID;
  target_question_id: UUID;
  relation_type: RelationType;
  created_at: string;
}
export interface QuestionGroup {
  question_ids: UUID[];
  languages: string[];
  relation_types: RelationType[];
}

export interface Answer {
  id: UUID;
  question_id: UUID;
  text: string;
  language: string;
  source_type: "human" | "llm" | "unknown" | "reference";
  source_model: string | null;
  external_id: string | null;
  is_duplicate: boolean;
  import_id: UUID | null;
  metadata: Record<string, unknown>;
  created_at: string;
  consensus_label: Label | null;
  consensus_status: ConsensusStatus;
  my_label: Label | null;
  predicted_label: Label | null;
  confidence: number | null;
  validation_status: ValidationStatus | null;
}
export interface Page<T> {
  items: T[];
  total: number;
  page: number;
  page_size: number;
}

export interface DatasetImport {
  id: UUID;
  project_id: UUID;
  filename: string;
  file_format: string;
  mapping: Record<string, string>;
  options: Record<string, unknown>;
  status: JobStatus;
  stats: Record<string, number>;
  errors: { message: string; row?: number | string; question?: string; relation?: string }[];
  job_id: UUID | null;
  created_at: string;
  completed_at: string | null;
}
export interface ImportPreview {
  file_format: string;
  columns: string[];
  suggested_mapping: Record<string, string>;
  question_count: number;
  answer_count: number;
  relation_count: number;
  sample: Record<string, string | null>[];
  errors: { message: string; row?: number | string }[];
  fields: string[];
}
export interface DatasetStats {
  questions: number;
  answers: number;
  duplicates: number;
  by_language: Record<string, number>;
  by_source: Record<string, number>;
  by_model: Record<string, number>;
  answer_length: { mean: number | null; min: number | null; max: number | null };
  per_question: { question_id: UUID; text: string; language: string; answers: number; duplicates: number }[];
}

export interface Job {
  id: UUID;
  project_id: UUID;
  job_type: JobType;
  status: JobStatus;
  progress: number;
  message: string | null;
  payload: Record<string, unknown>;
  result: Record<string, unknown>;
  error_message: string | null;
  attempts: number;
  created_at: string;
  started_at: string | null;
  completed_at: string | null;
}

export interface EmbeddingModel {
  name: string;
  multilingual: boolean;
  is_default: boolean;
}
export interface EmbeddingCoverage {
  model_name: string;
  model_version: string;
  dimensions: number;
  embedded: number;
  total_answers: number;
  last_generated_at: string | null;
}

export interface ClusterSummary {
  cluster_id: number;
  size: number;
  keywords: string[];
  representative_answer_ids: UUID[];
  annotation_stats?: Record<string, number>;
  representatives?: { answer_id: UUID; text: string }[];
}
export interface Clustering {
  algorithm?: string;
  parameters?: Record<string, unknown>;
  n_clusters?: number;
  n_outliers?: number;
  clusters?: ClusterSummary[];
  computed_at?: string;
  outlier_stats?: Record<string, number>;
  requested?: unknown;
}
export interface ProjectionSet {
  id: UUID;
  project_id: UUID;
  question_id: UUID | null;
  question_ids: UUID[];
  name: string | null;
  algorithm: "umap" | "pca" | "tsne";
  parameters: Record<string, unknown>;
  random_seed: number;
  embedding_model: string;
  version: number;
  status: JobStatus;
  point_count: number;
  quality: { trustworthiness?: number | null; knn_preservation?: number | null; k?: number; sample_size?: number };
  clustering: Clustering;
  created_at: string;
}
export interface ProjectionPoints {
  projection_set_id: UUID;
  answer_ids: UUID[];
  x: number[];
  y: number[];
  cluster: (number | null)[];
  question_index: number[];
  question_ids: UUID[];
  language: string[];
  source_type: string[];
  source_model: (string | null)[];
  text: string[];
  is_duplicate: boolean[];
  placed_later: boolean[];
  dataset_index: number[];
  datasets: { id: UUID | null; name: string }[];
}
export interface AnnotationState {
  answer_ids: UUID[];
  consensus_label: (Label | null)[];
  consensus_status: ConsensusStatus[];
  my_label: (Label | null)[];
  annotator_count: number[];
  annotators: UUID[][];
  user_label?: (Label | null)[] | null;
}
export interface Predictions {
  evaluation_run_id: UUID | null;
  created_at: string | null;
  answer_ids: UUID[];
  predicted_label: (Label | null)[];
  confidence: number[];
  validation_status: ValidationStatus[];
  is_conflicting: boolean[];
}
export interface AnnotationResult {
  batch_id: UUID | null;
  changed: number;
  unchanged: number;
  evaluation_job_ids: UUID[];
}
export interface AnnotationEvent {
  id: UUID;
  answer_id: UUID;
  user_id: UUID;
  username: string | null;
  batch_id: UUID;
  action: "set" | "remove" | "undo";
  previous_label: Label | null;
  new_label: Label | null;
  comment: string | null;
  origin: string | null;
  undone: boolean;
  timestamp: string;
  batch_size: number | null;
  answer_text: string | null;
}
export interface Neighbour {
  answer_id: UUID;
  similarity: number;
  text: string;
  question_id: UUID;
  language: string;
  consensus_label: Label | null;
}
export interface AnswerDetail {
  answer: {
    id: UUID;
    text: string;
    language: string;
    source_type: string;
    source_model: string | null;
    external_id: string | null;
    is_duplicate: boolean;
    metadata: Record<string, unknown>;
  };
  question: { id: UUID; title: string | null; text: string; text_format: "text" | "html"; language: string; reference_answer: string | null };
  annotations: { annotator_id: UUID; username: string; label: Label; origin: string; comment: string | null; updated_at: string }[];
  consensus: { status: ConsensusStatus; label: Label | null; counts: Record<string, number>; annotators: number };
  prediction: null | {
    evaluation_run_id: UUID;
    run_created_at: string;
    embedding_model: string;
    predicted_label: Label | null;
    confidence: number;
    support_ok: number;
    support_bad: number;
    is_conflicting: boolean;
    reason: string;
    validation_status: ValidationStatus;
    neighbours: { answer_id: UUID; similarity: number; label: Label; text: string }[];
  };
  history: AnnotationEvent[];
}

export interface HoldoutReport {
  evaluated: number;
  covered: number;
  uncertain: number;
  coverage: number | null;
  accuracy: number | null;
  accuracy_all: number | null;
  confusion: { tp: number; tn: number; fp: number; fn: number; positive: string };
  per_class?: Record<string, { precision: number | null; recall: number | null; f1: number | null; support: number }>;
  macro_f1: number | null;
  calibration?: { bin: [number, number]; count: number; mean_confidence: number | null; accuracy: number | null }[];
  holdout_method?: string;
}
export interface EvaluationRun {
  id: UUID;
  project_id: UUID;
  question_id: UUID;
  algorithm: string;
  embedding_model: string;
  parameters: Record<string, number | string>;
  status: JobStatus;
  metrics: {
    answers_total?: number;
    answers_embedded?: number;
    references?: number;
    references_ok?: number;
    references_bad?: number;
    status_counts?: Record<string, number>;
    predicted_ok?: number;
    predicted_bad?: number;
    confidence_histogram?: { bins: number[]; counts: number[] };
    holdout?: HoldoutReport;
    excluded_from_holdout?: number;
  };
  trigger: string;
  initiated_by: UUID | null;
  created_at: string;
  completed_at: string | null;
}

export interface ReviewItem {
  answer_id: UUID;
  priority: number;
  signals: { uncertainty: number; conflict: number; outlier: number; density: number };
  reasons: string[];
  predicted_label: Label | null;
  confidence: number | null;
  cluster_id: number | null;
  similar_unlabelled: number;
  text: string;
}
export interface ReviewQueue {
  items: ReviewItem[];
  evaluation_run_id: UUID | null;
  weights: Record<string, number>;
  candidates: number;
}

export interface StatusBucket {
  total: number;
  human_ok: number;
  human_bad: number;
  human_unsure: number;
  human_conflict: number;
  predicted_ok: number;
  predicted_bad: number;
  uncertain: number;
  unannotated: number;
}
export interface Overview {
  denominators: Record<string, string>;
  totals: StatusBucket & { human_annotated: number; predicted: number; human_coverage: number; coverage: number };
  confidence_histogram: { bins: number[]; counts: number[]; denominator: string };
  by_language: Record<string, StatusBucket>;
  by_source: Record<string, StatusBucket>;
  by_model: Record<string, StatusBucket>;
  by_question: (StatusBucket & { question_id: UUID; question: string })[];
  holdout: {
    pooled: HoldoutReport | null;
    by_question: {
      question_id: UUID;
      question: string;
      evaluation_run_id: UUID;
      evaluated: number;
      covered: number;
      coverage: number | null;
      accuracy: number | null;
      macro_f1: number | null;
      audit: null | { sample_size: number; labelled: number | null; accuracy_all: number | null; accuracy_all_ci95: [number, number] | null };
    }[];
  };
  agreement: {
    annotators: { user_id: UUID; username: string; labels: number }[];
    multi_annotated_items: number;
    conflicts: number;
    fleiss: { kappa: number | null; items: number; ratings: number; observed_agreement?: number; expected_agreement?: number };
    pairs: { annotators: [string, string]; shared_items: number; raw_agreement: number; cohens_kappa: number | null }[];
    note: string;
  };
  activity: {
    operations: number;
    labels_set: number;
    bulk_operations: number;
    labels_from_bulk: number;
    mean_answers_per_operation: number | null;
    per_day: { date: string; labels: number }[];
  };
}
export interface AuditEntry {
  id: UUID;
  timestamp: string;
  user: string | null;
  action: string;
  entity_type: string;
  entity_id: string | null;
  metadata: Record<string, unknown>;
}

export interface SystemScore extends StatusBucket {
  system: string;
  validated: number;
  estimated: number;
  unscored: number;
  score: number | null;
  validation_level: number | null;
  scored_share: number | null;
  score_lower: number | null;
  score_upper: number | null;
}
export interface SystemScores {
  systems: SystemScore[];
  language: string | null;
  definitions: Record<string, string>;
}
