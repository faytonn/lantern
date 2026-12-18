# Lantern

**Interactive visualization and annotation of answers to open questions.**

Lantern helps researchers and evaluators judge thousands of free-text answers at once, whether people or language models wrote them. Every answer is embedded with a sentence-transformer and placed on a 2D semantic map, so answers that mean the same thing sit together. You lasso a group of similar answers and mark it OK or BAD in one step. A similarity-based model then estimates labels for the remaining answers, says how confident it is, and asks you to review the cases it is unsure about.

![Semantic explorer](docs/screenshots/explorer-light.png)

## What it does

- **Import** JSON, CSV or HTML datasets with field mapping, validation, duplicate detection and an import history. Existing labels (`label` / `mark`), HTML questions (images, video), reference answers and known-wrong "anti-answers" come in with the data. A synthetic demo dataset is included.
- **Embed** every answer locally with `all-MiniLM-L6-v2` (384 dimensions), a multilingual model, any Hugging Face sentence-transformers model you name, or an OpenAI-compatible endpoint for LLM embeddings. No paid API is required. Vectors are stored in PostgreSQL with pgvector, kept separate per model, and regenerated only when text changes.
- **Project** embeddings to 2D with UMAP (default), PCA or t-SNE. Projections are versioned and reproducible (seed + parameters stored), and they carry quality scores (trustworthiness, kNN preservation). The map is a stable world: labels never move it, and answers imported later are placed next to their nearest neighbours without shifting a single existing point.
- **Cluster** with HDBSCAN on a 10-dimensional UMAP of the embeddings, or with k-means / agglomerative. Clusters come with keywords, representative answers, outliers and live label statistics.
- **Explore** on a canvas scatterplot that stays smooth with 10,000+ points. It has zoom and pan, lasso, rectangle and click selection, search by text or by meaning, colouring by status / cluster / source / language / LLM model / confidence / annotators, filters, fullscreen and keyboard shortcuts.
- **Annotate** individually or in bulk (OK / BAD / UNSURE), with comments, undo, and full history. Several annotators each keep their own labels. Disagreements are flagged, never overwritten.
- **Predict** labels for unannotated answers with a weighted k-nearest-neighbour vote over human-labelled answers. The vote runs on the original embeddings and reports a smoothed confidence. Low-confidence and conflicting cases are reported as uncertain. Predictions are never stored as human labels.
- **Measure** with leave-one-out holdout accuracy, precision, recall, F1, coverage and calibration. Agreement uses Cohen's and Fleiss' kappa. There are per-language, per-model and per-question breakdowns. Every number is computed from your data and states its denominator.
- **Score systems.** Each answer-generating system (an LLM, a RAG pipeline, …) gets a score plus a *validation level*: how much of that score rests on human-confirmed labels rather than similarity estimates. Scores recalculate as annotators label more.
- **Audit honestly.** Draw a random sample of unlabelled answers and label it. Lantern scores the predictions on it with the whole sample hidden from the model and reports a 95% confidence interval. Leave-one-out on labels you picked yourself is optimistic; on the demo it said 100% while the random audit said 75% (60–86%).
- **Review queue** (active learning): it ranks the answers whose label would teach the model the most (uncertain, conflicting, outliers, dense unlabelled regions).
- **Multilingual**: questions can be linked as TRANSLATION or INSPIRED. With a multilingual model, related questions in several languages share one map. Lantern refuses to mix languages in an English-only embedding space.
- **Export** the dataset, annotations and evaluation results as CSV or JSON. An audit log records every change.

| Review queue | Evaluation dashboard |
|---|---|
| ![Review queue](docs/screenshots/review-queue-light.png) | ![Evaluation](docs/screenshots/evaluation-light.png) |
| **System scores** | **Clusters (dark theme)** |
| ![Systems](docs/screenshots/systems-light.png) | ![Clusters](docs/screenshots/explorer-dark-clusters.png) |

## Quick start (Docker)

Requirements: Docker with Compose v2, about 4 GB free disk (the backend image contains CPU PyTorch).

```bash
git clone https://github.com/faytonn/lantern.git && cd lantern
cp .env.example .env
# set LANTERN_JWT_SECRET to a long random string:
python -c "import secrets; print(secrets.token_urlsafe(48))"
docker compose up --build
```

Open **http://localhost:8080**, create an account (the first account becomes the admin), and click **Load demo dataset**. Lantern then imports 5,500 synthetic answers, embeds them, projects and clusters each question; you watch progress in the explorer. The first run downloads the embedding model (~90 MB) into the `models` volume. On a laptop CPU the whole pipeline takes about a minute.

Then:

1. Pick a question in the left sidebar. Click a cluster, or press `L` and lasso a group of points.
2. Read the answers in the right panel and press `1` (OK), `2` (BAD) or `3` (UNSURE).
3. Predictions recalculate in the background. Predicted points appear as hollow, lighter dots.
4. Open **Review queue** to label the answers the model is least sure about, then **Evaluation** to see holdout accuracy and agreement.

| Service | URL |
|---|---|
| Web app | http://localhost:8080 |
| API | http://localhost:8000/api/v1 |
| OpenAPI docs | http://localhost:8000/api/docs (Swagger) · /api/redoc |
| PostgreSQL | localhost:5434 (user/password from `.env`) |

Optional: pre-download the models with `docker compose run --rm worker python scripts/download_models.py`.

## Local development

Backend (Python 3.11–3.13):

```bash
docker run -d --name lantern-db -e POSTGRES_USER=lantern -e POSTGRES_PASSWORD=lantern -e POSTGRES_DB=lantern -p 5434:5432 pgvector/pgvector:pg17
cd backend
python -m venv .venv && . .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install torch --index-url https://download.pytorch.org/whl/cpu
pip install -e ".[dev]"
echo "LANTERN_DATABASE_URL=postgresql+psycopg://lantern:lantern@127.0.0.1:5434/lantern" > .env
alembic upgrade head
uvicorn app.main:app --reload            # API on :8000
python -m app.workers.runner             # in a second terminal: the job worker
```

Frontend (Node 22+):

```bash
cd frontend
npm install
npm run dev                              # http://localhost:5173, proxies /api to :8000
```

### Tests

```bash
cd backend
pytest -m "not model"     # unit + integration tests on a real Postgres (creates database lantern_test)
pytest -m model           # downloads all-MiniLM-L6-v2 and checks real 384-d semantic vectors
cd ../frontend
npm test                  # selection geometry, filters, status logic
npx tsc -b && npm run build
```

Backend tests use the deterministic hashing encoder (`lantern/hashing-384`), so the whole pipeline runs quickly without a model download. That covers import, embeddings, projection reproducibility, clustering, annotation and undo, multiple annotators, predictions, the review queue, exports and authorization. CI (`.github/workflows/ci.yml`) runs all of it against a pgvector service container, plus the real-model test, the frontend checks and a Docker build.

## Dataset format

Nested JSON (recommended):

```json
{
  "questions": [
    {
      "id": "q1",
      "text": "What causes climate change?",
      "language": "en",
      "title": "optional short title",
      "reference_answer": "optional",
      "reference_answers": ["optional known-correct answers, imported as OK seeds"],
      "anti_answers": ["optional known-wrong answers, imported as BAD seeds"],
      "answers": [
        { "id": "a1", "text": "Greenhouse gas emissions contribute to global warming.", "source": "human", "language": "en", "label": "OK" },
        { "id": "a2", "text": "Increasing carbon dioxide levels trap heat in the atmosphere.", "source": "llm", "model": "example-model" }
      ]
    }
  ],
  "relations": [{ "source": "q1", "target": "q1-cs", "type": "TRANSLATION" }]
}
```

Question `text` may be HTML: it is sanitised and rendered with its images or video. An answer's `label` (or `mark`: OK / BAD / UNSURE, also correct / incorrect) is imported as a human annotation by the importing user. To score a system, use **Systems → Submit system output**: every answer in the file is attributed to the system name you enter.

CSV/TSV (one answer per row) and flat JSON arrays are read through a field mapping. Lantern suggests one from the column names, and you can change it in the import preview. HTML can be a `<table>`, or sections marked `class="question"` / `data-question-id` containing answers as `<li>` or `.answer` elements. Other answer fields are kept as metadata.

The demo data comes from `datasets/demo/generate_demo.py`. It is **synthetic**: answers are assembled from hand-written templates (correct, incorrect, ambiguous, irrelevant) in English, Czech, German and Spanish, and the "LLM" model names are fictional. `python generate_demo.py --scale 1.6` produces about 8,800 answers, the size of the original Lantern study.

## Configuration

All backend settings are environment variables prefixed `LANTERN_`; see [.env.example](.env.example) and `backend/app/core/config.py`. Common ones:

| Variable | Default | Meaning |
|---|---|---|
| `LANTERN_JWT_SECRET` | (required, ≥32 chars) | Signs access tokens |
| `LANTERN_DEFAULT_EMBEDDING_MODEL` | `sentence-transformers/all-MiniLM-L6-v2` | Model for new embeddings |
| `LANTERN_ALLOWED_EMBEDDING_MODELS` | MiniLM, multilingual MiniLM, mpnet, multilingual mpnet | Models users may pick |
| `LANTERN_EMBEDDING_DEVICE` | auto | `cpu`, `cuda` or `mps` |
| `LANTERN_AUTO_EVALUATE_AFTER_ANNOTATION` | `true` | Recalculate predictions after each label change |
| `LANTERN_EMBEDDED_WORKER` | `false` | Run the job worker inside the API process |
| `LANTERN_ALLOW_REGISTRATION` | `true` | Open sign-up |
| `LANTERN_ALLOW_CUSTOM_MODELS` | `true` | Let users embed with any Hugging Face model id |
| `LANTERN_EMBEDDING_API_URL` / `_KEY` / `_MODELS` | unset | OpenAI-compatible embeddings endpoint (Ollama, vLLM, hosted); models appear as `api:<name>` |

## Documentation

- [docs/architecture.md](docs/architecture.md): components, job queue, data model, label semantics, prediction and review-queue formulas
- [docs/api.md](docs/api.md): REST API overview; the full schema is served at `/api/openapi.json`
- [docs/IMPLEMENTATION_CHECKLIST.md](docs/IMPLEMENTATION_CHECKLIST.md): what is implemented and verified
- [docs/experiments/annotation-strategies.md](docs/experiments/annotation-strategies.md): simulated comparison of sequential, random, active and cluster-based annotation on the demo (`backend/scripts/simulate_annotation.py`)

## Limitations

- Semantic similarity is a heuristic for correctness, not proof. Two answers can be worded alike and differ in one crucial fact ("is" / "is not"). Check the holdout metrics for your data before you rely on predictions.
- Clusters group similar wording; they are not labels. Bulk-labelling a cluster without reading it will spread mistakes.
- Embedding on CPU takes roughly 10 ms per answer with MiniLM. For datasets well above 100k answers, set `LANTERN_EMBEDDING_DEVICE=cuda` and expect the scatterplot to need WebGL rather than canvas.

## License

MIT
