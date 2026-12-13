# Architecture

Lantern is a modular monolith: one backend codebase run as two processes, an **API** and a **worker**, both talking to one PostgreSQL database with the pgvector extension. The React frontend talks only to the API.

```mermaid
flowchart LR
  subgraph Browser
    UI[React + D3 canvas]
  end
  subgraph Backend image
    API[FastAPI API<br/>/api/v1]
    W[Worker<br/>python -m app.workers.runner]
  end
  DB[(PostgreSQL 17<br/>+ pgvector)]
  HF[(Hugging Face cache<br/>model weights)]

  UI -- JSON over HTTP --> API
  API -- reads / writes, enqueues jobs --> DB
  W -- claims jobs: FOR UPDATE SKIP LOCKED --> DB
  W -- loads sentence-transformers --> HF
```

## Request path vs. job path

| Work | Where it runs | Why |
|---|---|---|
| Auth, CRUD, annotation, similarity search, exports | API, synchronous | Milliseconds; transactional |
| Import, embedding, projection, clustering, evaluation | Worker, as a `processing_jobs` row | Seconds to minutes; CPU-heavy |

The API inserts a job and returns `202 Accepted`. The worker claims the oldest pending job with `SELECT … FOR UPDATE SKIP LOCKED`, so several workers can run in parallel without taking the same job. It writes `progress` and `message` to the row as it goes, and the UI polls `/projects/{id}/jobs`. A failed job keeps its error message. On restart, jobs left `running` by a crashed worker are re-queued once and then marked failed (`app/services/jobs.py`).

Jobs chain: **import → embedding → projection (UMAP + HDBSCAN) per question**. After every annotation, an **evaluation** job recalculates predictions for the affected questions, reusing the parameters of the previous run. Pending evaluation jobs for the same question are de-duplicated.

## Backend layout

```
backend/app/
  api/            HTTP only: routing, request/response schemas, authorization dependencies
    deps.py       current user, project role checks (404 for non-members)
    v1/           auth, projects, datasets, ml, annotations, evaluation, reports
  core/           settings, DB session, security (bcrypt, JWT), errors, logging, text hashing
  models/         SQLAlchemy 2.0 entities + enums
  schemas/        Pydantic request/response models
  services/       domain logic, no HTTP
    datasets/     parsers (JSON/CSV/HTML + field mapping), importer (validation, duplicates)
    embeddings/   encoders (sentence-transformers, hashing), generation, pgvector search
    projections/  UMAP / PCA / t-SNE, quality metrics, versioned projection sets
    clustering/   HDBSCAN / k-means / agglomerative, c-TF-IDF keywords, representatives
    annotations/  per-annotator labels, bulk ops, undo, consensus
    evaluation/   weighted kNN, metrics, holdout, dashboard stats, review queue
    jobs.py       queue, execution, failure hooks, stale-job recovery
  workers/        job handlers and the worker loop
```

The ML code in `services/*/` is written as pure functions over NumPy arrays (`reducers.py`, `algorithms.py`, `knn.py`, `metrics.py`). The DB-facing service modules load data, call them and store the results, so tests exercise the algorithms without a database.

## Data model

```mermaid
erDiagram
  User ||--o{ ProjectMember : ""
  Project ||--o{ ProjectMember : ""
  Project ||--o{ Question : ""
  Question ||--o{ QuestionRelation : "source/target"
  Question ||--o{ Answer : ""
  Answer ||--o{ Embedding : "one per model"
  Project ||--o{ ProjectionSet : "versioned"
  ProjectionSet ||--o{ ProjectionPoint : "x, y, cluster_id"
  Answer ||--o{ Annotation : "one per annotator"
  Annotation ||--o{ AnnotationEvent : "append-only history"
  Question ||--o{ EvaluationRun : ""
  EvaluationRun ||--o{ EvaluationResult : "one per answer"
  Project ||--o{ ProcessingJob : ""
  Project ||--o{ DatasetImport : ""
  Project ||--o{ AuditLog : ""
```

Key constraints:

- `embeddings (answer_id, model_name)` unique. Vectors from different models never mix. Every similarity query filters on one model.
- `embeddings.vector` is a dimension-less `vector` column, so 384-d and 768-d models can coexist. Partial HNSW indexes cover the common sizes: `USING hnsw ((vector::vector(384)) vector_cosine_ops) WHERE dimensions = 384`.
- `annotations (answer_id, annotator_id)` unique. Each person has their own label; consensus is computed, never stored.
- `annotation_events.batch_id` groups one bulk operation. Undo reverts a whole batch (last-in, first-out per user).
- `projection_sets (project_id, scope_key, version)` unique. A projection stores algorithm, parameters, seed, embedding model and quality. It is immutable after computation; labels never change it.

## Label semantics

| Term | Meaning |
|---|---|
| Human label | An `Annotation` row: OK, BAD or UNSURE, by one annotator |
| Consensus | `none`, `single`, `agreement` or `conflict` (someone said OK and someone said BAD). UNSURE votes do not break agreement |
| Reference | An answer whose consensus is OK or BAD: these vote in the kNN |
| Prediction | An `EvaluationResult` with `validation_status = predicted`, never written as an annotation |
| Accepted prediction | A human explicitly accepted a prediction: an annotation with `origin = accepted_prediction`, excluded from holdout metrics |

## Prediction (weighted kNN)

For every answer of a question, on the stored high-dimensional embeddings (never on the 2D coordinates):

1. Find the `k` most cosine-similar references with similarity ≥ `similarity_threshold`. An answer never votes for itself.
2. Weight each neighbour's vote by `similarity ^ weight_power`.
3. `confidence = (w_winner + prior/2) / (w_OK + w_BAD + prior)`: a Laplace-smoothed vote share, so one neighbour cannot give near-certainty.
4. Report the answer as uncertain when confidence is below `confidence_threshold`, or when the minority label holds ≥ `conflict_share` of the weight.

Holdout quality defaults to leave-one-out over manually labelled answers, or a seeded random split (`holdout: 0.2`). Coverage = covered / evaluated. Accuracy, precision, recall and F1 are computed over covered answers; `accuracy_all` counts uncertain answers as wrong.

## Review queue

The queue ranks unlabelled answers by `0.45·uncertainty + 0.25·conflict + 0.10·outlier + 0.20·density`. Density is the share of other unlabelled answers within the similarity threshold, so a label there informs many predictions.

## Frontend

```
frontend/src/
  components/ui      the component library (buttons, fields, dialogs, chips, metrics)
  features/explorer  semantic workspace: ScatterCanvas (canvas + d3-zoom), Sidebar, Inspector, model.ts
  features/*         dataset, evaluation, review, history, project settings
  hooks/queries.ts   TanStack Query keys and fetchers; label mutations invalidate label-dependent data only
  services/api.ts    fetch wrapper, JWT, error shape
```

The scatterplot draws points on a `<canvas>`, batched by style, so 10,000 points re-render in a few milliseconds per frame. Hover uses a quadtree; lasso and rectangle selection test screen-space positions. Projection points are cached forever: annotation responses only invalidate label state, predictions and statistics, so the map never moves while you annotate.
