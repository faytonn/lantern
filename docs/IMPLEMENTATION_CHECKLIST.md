# Implementation checklist

✅ implemented and verified (automated test or end-to-end run) · 🟡 implemented, verified manually only · ⬜ not done

## Phase 1: Foundation
- ✅ FastAPI app, versioned routes under `/api/v1`, OpenAPI docs, consistent error body
- ✅ SQLAlchemy 2.0 models (UUID keys, FKs, indexes, unique constraints), Alembic migrations 0001–0003 (tested down/up in every test session; `alembic check` clean)
- ✅ JWT auth with bcrypt, registration, login, profile, password change
- ✅ Projects, membership roles (owner / annotator / viewer), backend authorization, 404 for non-members
- ✅ Docker Compose (db, migrate, api, worker, web/nginx); stack built and the demo pipeline run end to end in containers
- ✅ Structured logging (structlog; JSON in production), request ids

## Phase 2: AI pipeline
- ✅ Import JSON (nested, flat), CSV/TSV, HTML (sections or table); field mapping with suggestions; preview
- ✅ Validation errors, duplicate detection (mark / skip / keep), import history and statistics
- ✅ Labels shipped with the data (`label` / `mark`), question `title`, HTML questions, `dataset_name`
- ✅ Reference answers and anti-answers as labelled seeds (import and manual entry)
- ✅ Sentence-transformer embeddings (all-MiniLM-L6-v2, 384-d), multilingual model, batch generation
- ✅ pgvector storage per (answer, model), content hashes (unchanged answers skipped), model version = Hub commit
- ✅ Partial HNSW indexes (384, 768); cosine nearest-neighbour search; semantic text search
- ✅ Custom Hugging Face models by id; OpenAI-compatible embedding endpoint (`api:<model>`) for LLM embeddings 🟡 (no endpoint available to test against)
- ✅ UMAP (default), PCA, t-SNE; seed + parameters stored; reproducibility tested; quality metrics (trustworthiness, kNN preservation)
- ✅ Database-backed job queue with progress, failure recording, retry, stale-job recovery

## Phase 3: Semantic visualization
- ✅ Canvas scatterplot (batched drawing), d3-zoom pan/zoom, pinch-zoom on touch 🟡
- ✅ Lasso, rectangle, click, shift-add / alt-subtract, select all / search matches
- ✅ Hover tooltips (quadtree), text search highlight, semantic search highlight
- ✅ Colour by status, cluster, source, language, model, confidence, annotators, question
- ✅ Predicted labels drawn hollow/light; selection ring; cluster labels
- ✅ Filters (language, source, status, cluster, duplicates); fit, reset, zoom to selection, fullscreen
- ✅ Resizable sidebars, keyboard shortcuts, light and dark theme, status bar
- ✅ Projection versions selectable; layouts never change after computation
- ✅ Answers added later are placed into existing maps without moving any point

## Phase 4: Human annotation
- ✅ Individual and bulk OK / BAD / UNSURE, remove, comments, undo (batch, LIFO)
- ✅ Event log with previous label, user, timestamp; history views (per answer, per operation)
- ✅ Multiple annotators with separate labels; consensus status and conflicts
- ✅ View only my labels, or one annotator's labels
- ✅ Explicit "accept predictions" (stored as origin=accepted_prediction, excluded from holdout)

## Phase 5: Intelligent evaluation
- ✅ HDBSCAN on a 10-d UMAP of the embeddings; k-means and agglomerative alternatives; outliers
- ✅ Cluster keywords (c-TF-IDF), representative answers, live label statistics, select or filter a cluster
- ✅ Weighted kNN on the high-dimensional embeddings; smoothed confidence; uncertain and conflict rules; configurable parameters
- ✅ Automatic re-evaluation after annotation, de-duplicated per question
- ✅ Leave-one-out or seeded split holdout: accuracy, precision, recall, F1, coverage, calibration
- ✅ Active-learning review queue (uncertainty, conflict, outlier, density) with reasons
- ✅ Random audit samples: unbiased accuracy on unlabelled answers with 95% Wilson intervals (sample hidden from the references)

## Phase 6: Research and production readiness
- ✅ Multilingual questions; TRANSLATION / INSPIRED / INDEPENDENT relations; groups; cross-language maps only with multilingual models
- ✅ Evaluation dashboard: totals, per question / language / source / model, confidence distribution, holdout, agreement (Cohen's, Fleiss' kappa), annotation effort
- ✅ System scores with validation level and bounds (score per answer-generating system)
- ✅ CSV / JSON exports (dataset, annotations, evaluation); audit log
- ✅ Backend tests (56, real Postgres + pgvector) and frontend tests; GitHub Actions CI (lint, tests, real-model test, build, Docker build)
- ✅ README, architecture, API docs, screenshots

## Not done / ideas
- ⬜ Saving the fitted UMAP model to place new answers with `transform()` (neighbour interpolation is used instead; it works for every algorithm)
- ⬜ WebGL rendering for datasets far above 50k answers
- ✅ Simulation comparing sequential, random, active and cluster-based annotation (`backend/scripts/simulate_annotation.py`, results in `docs/experiments/`)
- ⬜ Real-time collaboration (several annotators see each other's labels live; today they refresh within seconds via polling)
