"""Place answers added after a projection was computed, without moving any existing point.

Re-running UMAP on the enlarged set would produce a different layout and break the "stable world" annotators
rely on. Instead each new answer is put at the similarity-weighted average position of its k most similar
already-placed answers (cosine similarity on the full embeddings), and takes their majority cluster. This works
for every algorithm (t-SNE has no transform()). New points are flagged `placed_later` so the map can say so.
Recompute a new projection version when many answers were added.
"""

from __future__ import annotations

import uuid
from collections import Counter

import numpy as np
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import ProjectionPoint, ProjectionSet
from app.services.embeddings.service import load_matrix

K = 5
SHARPEN = 4  # weights = similarity ** 4: the closest neighbours dominate
OUTLIER_SIMILARITY = 0.5  # below this, nothing similar exists: mark as outlier (-1)


def interpolate(new_vectors: np.ndarray, old_vectors: np.ndarray, old_xy: np.ndarray, old_clusters: list[int | None]) -> tuple[np.ndarray, list[int | None], np.ndarray]:
    """Pure function: positions, clusters and best similarity for new vectors."""
    sims = new_vectors @ old_vectors.T
    k = min(K, old_vectors.shape[0])
    top = np.argpartition(-sims, k - 1, axis=1)[:, :k]
    xy = np.zeros((len(new_vectors), 2))
    clusters: list[int | None] = []
    best = np.zeros(len(new_vectors))
    for i in range(len(new_vectors)):
        idx = top[i]
        w = np.clip(sims[i, idx], 1e-6, 1) ** SHARPEN
        xy[i] = (old_xy[idx] * w[:, None]).sum(axis=0) / w.sum()
        best[i] = float(sims[i, idx].max())
        if all(c is None for c in old_clusters):
            clusters.append(None)  # projection was never clustered
        elif best[i] < OUTLIER_SIMILARITY:
            clusters.append(-1)
        else:
            votes: Counter = Counter()
            for j, weight in zip(idx, w, strict=True):
                votes[old_clusters[j]] += weight
            clusters.append(votes.most_common(1)[0][0])
    return xy, clusters, best


def place_new_answers(session: Session, ps: ProjectionSet) -> int:
    question_ids = [uuid.UUID(q) for q in ps.question_ids]
    data = load_matrix(session, question_ids, ps.embedding_model)
    rows = session.execute(
        select(ProjectionPoint.answer_id, ProjectionPoint.x, ProjectionPoint.y, ProjectionPoint.cluster_id).where(
            ProjectionPoint.projection_set_id == ps.id
        )
    ).all()
    placed = {r[0]: r for r in rows}
    index = data.index_of()
    new = [i for i, a in enumerate(data.answer_ids) if a not in placed]
    old = [index[a] for a in placed if a in index]
    if not new or not old:
        return 0
    old_answers = [data.answer_ids[i] for i in old]
    old_xy = np.array([[placed[a][1], placed[a][2]] for a in old_answers])
    old_clusters = [placed[a][3] for a in old_answers]
    xy, clusters, _ = interpolate(data.matrix[new], data.matrix[old], old_xy, old_clusters)
    session.execute(
        ProjectionPoint.__table__.insert(),
        [
            {
                "id": uuid.uuid4(),
                "projection_set_id": ps.id,
                "embedding_id": data.embedding_ids[i],
                "answer_id": data.answer_ids[i],
                "x": float(xy[j, 0]),
                "y": float(xy[j, 1]),
                "cluster_id": clusters[j],
                "placed_later": True,
            }
            for j, i in enumerate(new)
        ],
    )
    ps.point_count = len(rows) + len(new)
    session.flush()
    return len(new)
