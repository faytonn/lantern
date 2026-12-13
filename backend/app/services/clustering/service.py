"""Clustering of a projection set's answers, stored on its points (cluster_id) plus summaries."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import TYPE_CHECKING

import numpy as np
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.models import Answer, ProjectionPoint
from app.services.clustering.algorithms import cluster, cluster_keywords, representatives, resolve_parameters
from app.services.embeddings.service import EmbeddingMatrix, load_matrix

if TYPE_CHECKING:
    from app.models import ProjectionSet


def apply_clustering(
    session: Session,
    ps: ProjectionSet,
    algorithm: str = "hdbscan",
    parameters: dict | None = None,
    data: EmbeddingMatrix | None = None,
) -> dict:
    params = resolve_parameters(algorithm, parameters)
    question_ids = [uuid.UUID(q) for q in ps.question_ids]
    if data is None:
        data = load_matrix(session, question_ids, ps.embedding_model)
    point_answers = set(
        session.scalars(select(ProjectionPoint.answer_id).where(ProjectionPoint.projection_set_id == ps.id))
    )
    keep = [i for i, a in enumerate(data.answer_ids) if a in point_answers]
    matrix = data.matrix[keep]
    answer_ids = [data.answer_ids[i] for i in keep]

    result = cluster(matrix, algorithm, params, ps.random_seed)
    labels = result.labels
    texts_by_id = dict(session.execute(select(Answer.id, Answer.text).where(Answer.id.in_(answer_ids))).all()) if answer_ids else {}
    texts = [texts_by_id.get(a, "") for a in answer_ids]
    keywords = cluster_keywords(texts, labels)
    reps = representatives(matrix, labels)

    mapping = [
        {"aid": a, "cid": int(c), "prob": float(p)}
        for a, c, p in zip(answer_ids, labels, result.probabilities, strict=True)
    ]
    from sqlalchemy import bindparam

    stmt = (
        update(ProjectionPoint.__table__)
        .where(ProjectionPoint.__table__.c.projection_set_id == ps.id)
        .where(ProjectionPoint.__table__.c.answer_id == bindparam("aid"))
        .values(cluster_id=bindparam("cid"), cluster_probability=bindparam("prob"))
    )
    if mapping:
        session.connection().execute(stmt, mapping)

    clusters = []
    for c in sorted({int(c) for c in labels if c >= 0}):
        clusters.append(
            {
                "cluster_id": c,
                "size": int((labels == c).sum()),
                "keywords": keywords.get(c, []),
                "representative_answer_ids": [str(answer_ids[i]) for i in reps.get(c, [])],
            }
        )
    summary = {
        "algorithm": algorithm,
        "parameters": result.parameters,
        "n_clusters": len(clusters),
        "n_outliers": int((labels == -1).sum()),
        "clusters": clusters,
        "computed_at": datetime.now(UTC).isoformat(),
    }
    ps.clustering = summary
    session.flush()
    return {"n_clusters": len(clusters), "n_outliers": summary["n_outliers"]}


def cluster_sizes(labels: np.ndarray) -> dict[int, int]:
    values, counts = np.unique(labels, return_counts=True)
    return {int(v): int(c) for v, c in zip(values, counts, strict=True)}
