"""Active-learning review queue: which unlabelled answers would a human label most usefully next?

Each candidate gets a priority from four signals, each in [0, 1]:
- uncertainty: 1 - confidence of the latest prediction (1.0 when there is no prediction at all);
- conflict: 1 if the labelled neighbourhood disagrees (OK and BAD both carry real weight);
- outlier: 1 if density clustering marked the answer as noise (cluster -1): nothing similar is labelled;
- density: share of other unlabelled answers within the similarity threshold (normalised to the densest
  answer). A label on a dense-region answer informs many predictions at once.
priority = 0.45*uncertainty + 0.25*conflict + 0.10*outlier + 0.20*density.
"""

from __future__ import annotations

import uuid

import numpy as np
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Answer, EvaluationResult, ProjectionPoint
from app.services.annotations.service import annotations_by_answer
from app.services.embeddings.service import load_matrix
from app.services.evaluation.service import latest_run

WEIGHTS = {"uncertainty": 0.45, "conflict": 0.25, "outlier": 0.10, "density": 0.20}


def review_queue(
    session: Session,
    question_id: uuid.UUID,
    embedding_model: str,
    projection_set_id: uuid.UUID | None = None,
    limit: int = 50,
    similarity_threshold: float = 0.6,
) -> dict:
    data = load_matrix(session, [question_id], embedding_model)
    if not data.answer_ids:
        return {"items": [], "evaluation_run_id": None, "weights": WEIGHTS, "candidates": 0}
    labelled = set(annotations_by_answer(session, [question_id]))
    candidate_rows = np.array([i for i, a in enumerate(data.answer_ids) if a not in labelled], dtype=int)
    if len(candidate_rows) == 0:
        return {"items": [], "evaluation_run_id": None, "weights": WEIGHTS, "candidates": 0}

    run = latest_run(session, question_id, embedding_model)
    results = {}
    if run:
        results = {
            r.answer_id: r
            for r in session.scalars(select(EvaluationResult).where(EvaluationResult.evaluation_run_id == run.id))
        }
    clusters: dict[uuid.UUID, int | None] = {}
    if projection_set_id:
        clusters = dict(
            session.execute(
                select(ProjectionPoint.answer_id, ProjectionPoint.cluster_id).where(
                    ProjectionPoint.projection_set_id == projection_set_id
                )
            ).all()
        )

    cand = data.matrix[candidate_rows]
    density = np.zeros(len(candidate_rows))
    for start in range(0, len(candidate_rows), 1024):
        sims = cand[start : start + 1024] @ cand.T
        density[start : start + 1024] = (sims >= similarity_threshold).sum(axis=1) - 1
    density_norm = density / density.max() if density.max() > 0 else density

    items = []
    for j, row in enumerate(candidate_rows):
        answer_id = data.answer_ids[row]
        res = results.get(answer_id)
        has_pred = res is not None and (res.support_ok + res.support_bad) > 0
        signals = {
            "uncertainty": 1.0 - res.confidence if has_pred else 1.0,
            "conflict": 1.0 if res is not None and res.is_conflicting else 0.0,
            "outlier": 1.0 if clusters.get(answer_id) == -1 else 0.0,
            "density": float(density_norm[j]),
        }
        priority = sum(WEIGHTS[k] * v for k, v in signals.items())
        reasons = []
        if res is None or not has_pred:
            reasons.append("no prediction yet")
        elif res.is_conflicting:
            reasons.append("labelled neighbours disagree")
        elif res.predicted_label is None:
            reasons.append(f"low confidence ({res.confidence:.2f})")
        if signals["outlier"]:
            reasons.append("semantic outlier")
        if signals["density"] >= 0.5:
            reasons.append(f"dense region: {int(density[j])} similar unlabelled answers")
        items.append(
            {
                "answer_id": answer_id,
                "priority": round(priority, 4),
                "signals": {k: round(v, 4) for k, v in signals.items()},
                "reasons": reasons,
                "predicted_label": res.predicted_label.value if res and res.predicted_label else None,
                "confidence": res.confidence if res else None,
                "cluster_id": clusters.get(answer_id),
                "similar_unlabelled": int(density[j]),
            }
        )
    items.sort(key=lambda x: -x["priority"])
    top = items[:limit]
    texts = dict(session.execute(select(Answer.id, Answer.text).where(Answer.id.in_([i["answer_id"] for i in top]))).all())
    for item in top:
        item["text"] = texts.get(item["answer_id"], "")
    return {
        "items": top,
        "evaluation_run_id": run.id if run else None,
        "weights": WEIGHTS,
        "candidates": len(candidate_rows),
    }
