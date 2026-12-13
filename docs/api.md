# REST API

Base path: `/api/v1`. Interactive documentation: `/api/docs` (Swagger UI) and `/api/redoc`; machine-readable schema: `/api/openapi.json`.

**Authentication.** `POST /auth/login` (or `/auth/register`) returns `access_token`. Send it as `Authorization: Bearer <token>`.

**Authorization.** Every `/projects/{project_id}/…` route checks your project role (owner > annotator > viewer). Non-members get `404`, so project ids do not leak.

**Errors** always have the same shape, with conventional status codes (401, 403, 404, 409 conflict, 422 validation):

```json
{ "error": { "code": "validation_error", "message": "Request validation failed", "details": [...] } }
```

**Pagination.** List endpoints take `page` and `page_size` (max 500) and return `{items, total, page, page_size}`.

**Background work.** Routes that start background work return `202` with a job or resource. Poll `GET /projects/{pid}/jobs/{job_id}` (`status`, `progress` 0–1, `message`, `error_message`).

## Auth and users
| Method | Path | |
|---|---|---|
| POST | `/auth/register` | email, username, password (≥8). The first user becomes admin |
| POST | `/auth/login` | `{login: email-or-username, password}` |
| GET / PATCH | `/auth/me` | profile; update display name or email |
| POST | `/auth/me/password` | change password |
| GET | `/users/search?q=` | find users to add to a project |

## Projects and members
| Method | Path | Role |
|---|---|---|
| GET / POST | `/projects` | list with counts / create (creator becomes owner) |
| POST | `/projects/demo` | create a project from the synthetic demo and run the pipeline |
| GET / PATCH / DELETE | `/projects/{pid}` | viewer / owner / owner |
| GET / POST | `/projects/{pid}/members` | viewer / owner |
| PATCH / DELETE | `/projects/{pid}/members/{user_id}` | owner (the last owner cannot be removed) |

## Dataset
| Method | Path | |
|---|---|---|
| POST | `/projects/{pid}/imports/preview` | multipart `file` (+ `mapping`): detected format, columns, suggested mapping, sample, errors |
| POST | `/projects/{pid}/imports` | multipart `file`, `mapping` JSON, `options` JSON: `duplicate_strategy` mark/skip/keep, `default_language`, `auto_pipeline`, `embedding_model`, `system_name` |
| GET | `/projects/{pid}/imports[/{id}]` | import history with statistics and errors |
| GET / POST | `/projects/{pid}/questions` | questions with answer and annotation counts / create (`title`, `text` plain or HTML, `language`, `reference_answer`) |
| GET / PATCH / DELETE | `/projects/{pid}/questions/{qid}` | |
| GET / POST / DELETE | `/projects/{pid}/question-relations[/{id}]` | INDEPENDENT, TRANSLATION, INSPIRED |
| GET | `/projects/{pid}/question-groups` | questions connected by translation or inspiration |
| GET | `/projects/{pid}/answers` | filters: `question_id`, `language`, `source_type`, `source_model`, `search`, `duplicates`, `label` (OK, BAD, UNSURE, unannotated, conflict) |
| POST | `/projects/{pid}/questions/{qid}/answers` | manual entry; optional `label` per answer (e.g. reference answers) |
| GET / PATCH / DELETE | `/projects/{pid}/answers/{aid}` | |
| GET | `/projects/{pid}/stats/dataset` | counts by language, source and model; length statistics; duplicates |

## Embeddings, similarity, projections, clustering
| Method | Path | |
|---|---|---|
| GET | `/embedding-models` | configured models (+ multilingual flag) |
| GET / POST | `/projects/{pid}/embeddings` | coverage per model / generate (`model`, `question_ids`, `force`, `then_project`) |
| GET | `/projects/{pid}/answers/{aid}/similar?k=&model=&scope=question\|project` | cosine nearest neighbours (pgvector) |
| POST | `/projects/{pid}/search/semantic` | embed a text query and return the closest answers |
| GET / POST | `/projects/{pid}/projections` | list / create a version (`question_ids`, `algorithm` umap/pca/tsne, `parameters`, `random_seed`, `embedding_model`, `clustering`) |
| GET / DELETE | `/projects/{pid}/projections/{id}` | metadata incl. quality and cluster summaries |
| GET | `/projects/{pid}/projections/{id}/points` | column-oriented points: ids, x, y, cluster, language, source, model, text, `placed_later` |
| POST | `/projects/{pid}/projections/{id}/clustering` | re-cluster (hdbscan, kmeans, agglomerative) |
| GET | `/projects/{pid}/projections/{id}/clusters` | clusters with keywords, representatives and live label statistics |

## Annotation
| Method | Path | |
|---|---|---|
| POST | `/projects/{pid}/annotations` | `{answer_ids[], label: OK\|BAD\|UNSURE\|null, comment}`: bulk set or remove your label, one transaction |
| POST | `/projects/{pid}/annotations/undo` | revert your last operation |
| POST | `/projects/{pid}/annotations/accept-predictions` | explicitly adopt confident predictions as your labels |
| GET | `/projects/{pid}/annotations/state?question_ids=&view_user_id=` | per-answer consensus, your label, one annotator's labels |
| GET | `/projects/{pid}/annotations/history?group=event\|batch` | history, filterable by answer, user or question |
| GET | `/projects/{pid}/answers/{aid}/detail` | answer, question, every annotator's label, prediction with voting neighbours, history |

## Evaluation and scoring
| Method | Path | |
|---|---|---|
| GET | `/evaluation/defaults` | kNN parameters and defaults |
| POST | `/projects/{pid}/evaluations` | run predictions + holdout metrics for a question |
| GET | `/projects/{pid}/evaluations[/{id}[/results]]` | runs, metrics, per-answer results |
| GET | `/projects/{pid}/questions/{qid}/predictions` | latest predictions, column-oriented |
| GET | `/projects/{pid}/review-queue?question_id=` | active-learning ranking with reasons |
| POST | `/projects/{pid}/questions/{qid}/audit-samples` | draw a random audit sample of unlabelled answers (`size`, optional `seed`) |
| GET | `/projects/{pid}/questions/{qid}/audit-samples/latest` | sample items with labels + its unbiased accuracy estimate (95% Wilson CI) |
| GET | `/projects/{pid}/stats/overview` | totals, breakdowns, confidence histogram, holdout, agreement (Cohen, Fleiss), activity |
| GET | `/projects/{pid}/systems?question_ids=&language=` | score and validation level per answer-generating system |

## Jobs, audit, exports
| Method | Path | |
|---|---|---|
| GET | `/projects/{pid}/jobs[/{id}]` | `?active=true` for running jobs only |
| POST | `/projects/{pid}/jobs/{id}/cancel` · `/retry` | |
| GET | `/projects/{pid}/audit` | audit log, `?action=` prefix filter |
| GET | `/projects/{pid}/exports/dataset?format=json\|csv` | dataset with consensus labels |
| GET | `/projects/{pid}/exports/annotations?format=` | one row per annotator and answer |
| GET | `/projects/{pid}/exports/evaluation?run_id=\|question_id=&format=` | predictions + parameters + metrics |
| GET | `/api/health` | liveness + DB pool status |
